"""Builds `hourly_mood` from posts + classifications.

`hourly_mood` is the permanent record and the art layer's contract: raw text is
purged after 30 days, so whatever is not aggregated here is lost for good. The
job is therefore written to be re-runnable over any window and to upsert, so a
fixed rubric bug can be replayed over history that still has text.

Dimensions, with 'all' rollups on three of the four:
    hour x source{,all} x track{,all} x topic{,all}

One subtlety drives the structure: a post can carry two topics, so it appears in
two topic rows. The topic='all' rows must still count it once, which is why
topic rollups are a separate UNION branch rather than a GROUPING SETS cube.
Source and track are single-valued per post, so those roll up safely.

Only rows with is_about_ai = true are counted; the keyword false positives are
dropped here rather than in the UI.
"""

from __future__ import annotations

import datetime as dt
import json
import logging

from classifier.rubric import RUBRIC_VERSION
from common.config import EMOTIONS, STANCES, settings
from common.db import conn

log = logging.getLogger("aggregator")

TOP_N_EMOJIS = 10
TOP_N_KEYWORDS = 15


def _counts_object(column: str, values: tuple[str, ...]) -> str:
    """SQL for a jsonb object of value -> count, with every key always present.

    Built from the taxonomy in common.config so the dashboard never has to
    guess whether a missing key means zero or means "not measured".
    """
    parts = []
    for v in values:
        # Values come from our own frozen taxonomy, not from user input.
        parts.append(f"'{v}', count(*) filter (where {column} = '{v}')")
    return "jsonb_build_object(" + ", ".join(parts) + ")"


def _build_sql() -> str:
    emotion_counts = _counts_object("emotion", EMOTIONS)
    stance_counts = _counts_object("stance", STANCES)
    return f"""
    with eligible as (
        select
            p.id,
            date_trunc('hour', p.created_at) as hour,
            p.source,
            p.track,
            coalesce(p.language, 'un') as language,
            c.emotion,
            c.stance,
            c.intensity,
            c.ai_written,
            c.topics,
            c.emojis,
            c.keywords
        from posts p
        join classifications c
          on c.post_id = p.id and c.rubric_version = %(rv)s
        where c.is_about_ai
          -- Which languages are reported at all. Collectors are
          -- language-agnostic, so the gate lives here: widening
          -- settings().aggregate_languages and re-running backfills the new
          -- language over existing history.
          and coalesce(p.language, 'un') = any(%(langs)s)
          and p.created_at >= %(since)s
          and p.created_at <  %(until)s
    ),
    -- Topic rows, then a single topic='all' row per post (no double counting).
    expanded as (
        select hour, source, track, language, t as topic, id, emotion, stance,
               intensity, ai_written, emojis, keywords
        from eligible, unnest(topics) as t
        union all
        select hour, source, track, language, 'all' as topic, id, emotion,
               stance, intensity, ai_written, emojis, keywords
        from eligible
    ),
    -- Source, track and language rollups. Safe to cross-union: each post has
    -- exactly one of each, so a post lands in each combination once.
    --
    -- Language is a DIMENSION rather than a filter because averaging Arabic
    -- and English into one number would make "the mood" move whenever the
    -- mix of languages moved - a fact about what we collected, not about how
    -- anyone feels. The 'all' rollup is still stored, for the panels that
    -- genuinely want everything at once.
    dims as (
        select hour, source, track, language, topic, id, emotion, stance,
               intensity, ai_written, emojis, keywords from expanded
        union all
        select hour, 'all', track, language, topic, id, emotion, stance,
               intensity, ai_written, emojis, keywords from expanded
        union all
        select hour, source, 'all', language, topic, id, emotion, stance,
               intensity, ai_written, emojis, keywords from expanded
        union all
        select hour, 'all', 'all', language, topic, id, emotion, stance,
               intensity, ai_written, emojis, keywords from expanded
        union all
        select hour, source, track, 'all', topic, id, emotion, stance,
               intensity, ai_written, emojis, keywords from expanded
        union all
        select hour, 'all', track, 'all', topic, id, emotion, stance,
               intensity, ai_written, emojis, keywords from expanded
        union all
        select hour, source, 'all', 'all', topic, id, emotion, stance,
               intensity, ai_written, emojis, keywords from expanded
        union all
        select hour, 'all', 'all', 'all', topic, id, emotion, stance,
               intensity, ai_written, emojis, keywords from expanded
    ),
    agg as (
        select
            hour, source, track, language, topic,
            count(*)::int                as post_count,
            avg(intensity)::real         as avg_intensity,
            -- avg() skips NULLs, which is what we want: v1 rows carry no
            -- estimate and must not be counted as a middling one.
            avg(ai_written)::real        as avg_ai_written,
            {emotion_counts}             as emotion_counts,
            {stance_counts}              as stance_counts
        from dims
        group by hour, source, track, language, topic
    ),
    emoji_ranked as (
        select hour, source, track, language, topic, e, n,
               row_number() over (
                   partition by hour, source, track, language, topic
                   order by n desc, e
               ) as rn
        from (
            select hour, source, track, language, topic, e, count(*)::int as n
            from dims, unnest(emojis) as e
            where e <> ''
            group by hour, source, track, language, topic, e
        ) s
    ),
    emoji_top as (
        select hour, source, track, language, topic,
               jsonb_agg(jsonb_build_object('e', e, 'n', n) order by n desc, e)
                   as top_emojis
        from emoji_ranked
        where rn <= {TOP_N_EMOJIS}
        group by hour, source, track, language, topic
    ),
    kw_ranked as (
        select hour, source, track, language, topic, k, n,
               row_number() over (
                   partition by hour, source, track, language, topic
                   order by n desc, k
               ) as rn
        from (
            select hour, source, track, language, topic, k, count(*)::int as n
            from dims, unnest(keywords) as k
            where k <> ''
            group by hour, source, track, language, topic, k
        ) s
    ),
    kw_top as (
        select hour, source, track, language, topic,
               jsonb_agg(jsonb_build_object('k', k, 'n', n) order by n desc, k)
                   as top_keywords
        from kw_ranked
        where rn <= {TOP_N_KEYWORDS}
        group by hour, source, track, language, topic
    )
    insert into hourly_mood (
        hour, source, track, topic, language, post_count, emotion_counts,
        stance_counts, avg_intensity, avg_ai_written, top_emojis,
        top_keywords, rubric_version, built_at
    )
    select
        a.hour, a.source, a.track, a.topic, a.language, a.post_count,
        a.emotion_counts, a.stance_counts, a.avg_intensity, a.avg_ai_written,
        coalesce(e.top_emojis, '[]'::jsonb),
        coalesce(k.top_keywords, '[]'::jsonb),
        %(rv)s,
        now()
    from agg a
    left join emoji_top e using (hour, source, track, language, topic)
    left join kw_top    k using (hour, source, track, language, topic)
    on conflict (hour, source, track, topic, language, rubric_version)
    do update set
        post_count     = excluded.post_count,
        emotion_counts = excluded.emotion_counts,
        stance_counts  = excluded.stance_counts,
        avg_intensity  = excluded.avg_intensity,
        avg_ai_written = excluded.avg_ai_written,
        top_emojis     = excluded.top_emojis,
        top_keywords   = excluded.top_keywords,
        built_at       = now()
    """


def build(hours_back: int = 48, until: dt.datetime | None = None) -> dict:
    """Rebuild hourly_mood for the trailing `hours_back` hours.

    The default window is wider than one hour on purpose: posts arrive with
    their own `created_at`, so a post collected now can belong to an earlier
    hour, and that hour's row must be recomputed.
    """
    until = until or dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)
    until = until.replace(minute=0, second=0, microsecond=0)
    since = until - dt.timedelta(hours=hours_back)

    langs = list(settings().aggregate_languages)
    with conn() as c, c.cursor() as cur:
        cur.execute(
            _build_sql(),
            {"rv": RUBRIC_VERSION, "since": since, "until": until, "langs": langs},
        )
        rows = cur.rowcount

    return {
        "rows_upserted": max(rows, 0),
        "since": since.isoformat(),
        "until": until.isoformat(),
        "languages": langs,
        "rubric_version": RUBRIC_VERSION,
    }


def purge_old_text(retention_days: int | None = None) -> int:
    """Null out post text past the retention window, keeping aggregates.

    Required by the brief's data model: text is for debugging and
    re-classification only, and must not accumulate indefinitely.
    """
    days = retention_days if retention_days is not None else settings().text_retention_days
    with conn() as c, c.cursor() as cur:
        cur.execute(
            """
            update posts
               set text = null, text_purged = true
             where text is not null
               and created_at < now() - make_interval(days => %s)
            """,
            (days,),
        )
        return max(cur.rowcount, 0)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    print(json.dumps(build(), indent=2))
