"""Read-only JSON API over `hourly_mood`.

Everything the dashboard draws comes from this one table, so every endpoint is
a cheap aggregate read. Responses are cached in-process for a few minutes:
the underlying data only changes once an hour, and a public dashboard should
not put a query on the database for every visitor.

Nothing here writes. The collectors, classifier and aggregator own all writes,
which keeps the public surface incapable of corrupting the history.
"""

from __future__ import annotations

import datetime as dt
import time
from functools import wraps
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware

from classifier import cost
from classifier.rubric import RUBRIC_VERSION
from common.config import (
    EMOTION_COLORS,
    EMOTION_COLORS_DARK,
    EMOTION_STACK_ORDER,
    EMOTIONS,
    EXPECTED_UPDATE_HOURS,
    PULSE_BEHAVIOUR,
    PULSE_EMOTIONS,
    PULSE_FROM_EMOTION,
    SOURCE_LABELS,
    SOURCE_LABELS_AR,
    SOURCES,
    STANCES,
    TOPICS,
    TRACKS,
    settings,
)
from common.db import conn

CACHE_SECONDS = 300

SCOPE_STATEMENT_AR = (
    "هذا يقيس كيف يتحدث عن الذكاء الاصطناعي من ينشرون علنًا، على منصات "
    "بياناتها متاحة. ليس استطلاعًا للعالم وليس استفتاءً. الناشرون ليسوا "
    "عينة عشوائية من أحد: يميلون إلى أن يكونوا أصغر سنًا وأكثر حضورًا على "
    "الإنترنت وأكثر تقنية وأشد رأيًا من عامة الناس. اقرأ الاستطلاعات "
    "المنشورة إلى جانبه كمراجعة للواقع."
)

SCOPE_STATEMENT = (
    "This measures how people who post publicly, on platforms with accessible "
    "data, talk about AI. It is not a survey of the world, and it is not a poll. "
    "Posters are not a random sample of anyone: they skew younger, more online, "
    "more technical and more opinionated than the public. Read the published "
    "surveys alongside it as a reality check."
)

app = FastAPI(
    title="AI Mood API",
    version="0.1.0",
    description="Public, read-only mood aggregates for the AI Mood dashboard.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings().cors_origins),
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)

_cache: dict[tuple, tuple[float, Any]] = {}


def cached(fn):
    """Tiny TTL memo keyed on the call's arguments."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        key = (fn.__name__, args, tuple(sorted(kwargs.items())))
        hit = _cache.get(key)
        now = time.monotonic()
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
        value = fn(*args, **kwargs)
        _cache[key] = (now, value)
        return value

    return wrapper


def _validate(track: str, source: str, topic: str) -> None:
    if track not in (*TRACKS, "all"):
        raise HTTPException(400, f"track must be one of {[*TRACKS, 'all']}")
    if source not in (*SOURCES, "all"):
        raise HTTPException(400, f"source must be one of {[*SOURCES, 'all']}")
    if topic not in (*TOPICS, "all"):
        raise HTTPException(400, f"topic must be one of {[*TOPICS, 'all']}")


def _iso(value: dt.datetime | None) -> str | None:
    """Timestamps are nullable all over this API - a source with no rows yet
    has no first post - and `None.isoformat()` at render time would 500 the
    whole endpoint over one missing value."""
    return value.isoformat() if value else None


def _share(counts: dict[str, int]) -> dict[str, float]:
    """Convert counts to shares that sum to 1. Empty input gives zeros."""
    total = sum(counts.values())
    if not total:
        return {k: 0.0 for k in counts}
    return {k: round(v / total, 4) for k, v in counts.items()}


# --------------------------------------------------------------------------
# Endpoints
# --------------------------------------------------------------------------


@app.get("/api/meta")
@cached
def meta() -> dict:
    """Everything the footer, labels and "about this data" panel need."""
    with conn() as c:
        freshness = c.execute(
            """
            select source,
                   max(started_at) filter (where ok) as last_ok,
                   max(started_at)                   as last_attempt,
                   min(started_at) filter (where ok) as first_ok
            from collector_runs
            group by source
            """
        ).fetchall()
        # When each source's data actually begins. `collector_runs` records
        # when we RAN; this records the earliest post we hold, which is what
        # a chart boundary has to be drawn from.
        first_seen = c.execute(
            """
            select source, min(created_at) as first_seen, count(*) as post_count
            from posts
            group by source
            """
        ).fetchall()
        latest_hour = c.execute(
            "select max(hour) as h from hourly_mood where rubric_version = %s",
            (RUBRIC_VERSION,),
        ).fetchone()
        totals = c.execute(
            """
            select
              count(*)                                     as posts_total,
              count(*) filter (where created_at > now() - interval '24 hours')
                                                           as posts_24h,
              min(created_at)                              as history_from
            from posts
            """
        ).fetchone()
        labelled = c.execute(
            """
            select count(*) as n,
                   count(*) filter (where is_about_ai) as about_ai
            from classifications where rubric_version = %s
            """,
            (RUBRIC_VERSION,),
        ).fetchone()

    _seen = {r["source"]: r for r in first_seen}
    # Max, not min: the blended series is only comparable once the LAST
    # source to arrive was present. Sources holding no posts are excluded, so
    # declaring a source before it collects anything does not invalidate the
    # history that already exists.
    starts = [r["first_seen"] for r in first_seen if r["post_count"] and r["first_seen"]]
    comparable_from = max(starts) if starts else None

    return {
        "scope_statement": SCOPE_STATEMENT,
        # Served in both languages rather than translated in the
        # frontend: this is the one paragraph the brief insists must
        # appear, and a UI-side translation could silently go missing
        # while the English stayed and looked fine.
        "scope_statement_ar": SCOPE_STATEMENT_AR,
        # The UI words its freshness claim from this rather than hardcoding
        # one, so the page cannot promise an update rate the pipeline does
        # not deliver.
        "expected_update_hours": EXPECTED_UPDATE_HOURS,
        # The five-emotion view the artwork paints. Served rather than
        # duplicated in the frontend so the picture and the stored taxonomy
        # cannot drift apart: if an emotion is added and left out of the
        # mapping here, the UI's own copy would silently drop it.
        "pulse_emotions": list(PULSE_EMOTIONS),
        "pulse_from_emotion": PULSE_FROM_EMOTION,
        "pulse_behaviour": PULSE_BEHAVIOUR,
        "rubric_version": RUBRIC_VERSION,
        "latest_hour": latest_hour["h"].isoformat() if latest_hour["h"] else None,
        "history_from": (
            totals["history_from"].isoformat() if totals["history_from"] else None
        ),
        "posts_total": totals["posts_total"],
        "posts_24h": totals["posts_24h"],
        "posts_labelled": labelled["n"],
        "posts_about_ai": labelled["about_ai"],
        "false_match_rate": (
            round(1 - labelled["about_ai"] / labelled["n"], 4) if labelled["n"] else None
        ),
        "min_slice_posts": settings().min_slice_posts,
        "taxonomy": {
            "emotions": list(EMOTIONS),
            "topics": list(TOPICS),
            "stances": list(STANCES),
            "tracks": list(TRACKS),
            "sources": list(SOURCES),
        },
        "emotion_colors": EMOTION_COLORS,
        "emotion_colors_dark": EMOTION_COLORS_DARK,
        # Charts must stack in this order; see common/config.py for why.
        "emotion_stack_order": list(EMOTION_STACK_ORDER),
        "source_labels": SOURCE_LABELS,
        "source_labels_ar": SOURCE_LABELS_AR,
        "sources_status": [
            {
                "source": r["source"],
                "last_success": r["last_ok"].isoformat() if r["last_ok"] else None,
                "last_attempt": (
                    r["last_attempt"].isoformat() if r["last_attempt"] else None
                ),
                "first_run": r["first_ok"].isoformat() if r["first_ok"] else None,
                "first_seen": _iso(_seen.get(r["source"], {}).get("first_seen")),
                "post_count": _seen.get(r["source"], {}).get("post_count", 0),
            }
            for r in freshness
        ],
        # The earliest hour at which EVERY source that has data was already
        # contributing. Before it, the source='all' series is a blend of
        # fewer platforms, so a step in the line there is a change in what is
        # being measured rather than a change in mood. Adding a source moves
        # this forward; the UI draws the boundary from it.
        "comparable_from": _iso(comparable_from),
        # Sources in the taxonomy that have collected nothing yet. They are
        # absent from the series entirely rather than present as zero, and a
        # legend that lists them without saying so would imply coverage that
        # does not exist.
        "sources_without_data": [s for s in SOURCES if not _seen.get(s, {}).get("post_count")],
        "classification_spend": cost.spend_summary(),
    }


@app.get("/api/mood/now")
@cached
def mood_now(
    track: str = Query("all"),
    source: str = Query("all"),
    hours: int = Query(24, ge=1, le=168),
) -> dict:
    """Panel 1: the headline emotion mix for the trailing window."""
    _validate(track, source, "all")
    with conn() as c:
        rows = c.execute(
            """
            select e.key as emotion, sum(e.value::int)::int as n
            from hourly_mood h, jsonb_each_text(h.emotion_counts) e
            where h.rubric_version = %s
              and h.source = %s and h.track = %s and h.topic = 'all'
              and h.language = 'all'
              and h.hour > now() - make_interval(hours => %s)
            group by e.key
            """,
            (RUBRIC_VERSION, source, track, hours),
        ).fetchall()
        intensity = c.execute(
            """
            select
              sum(avg_intensity * post_count) / nullif(sum(post_count), 0) as avg
            from hourly_mood
            where rubric_version = %s and source = %s and track = %s
              and topic = 'all' and hour > now() - make_interval(hours => %s)
              and language = 'all'
            """,
            (RUBRIC_VERSION, source, track, hours),
        ).fetchone()

    counts = {e: 0 for e in EMOTIONS}
    counts.update({r["emotion"]: r["n"] for r in rows if r["emotion"] in counts})
    total = sum(counts.values())
    return {
        "window_hours": hours,
        "track": track,
        "source": source,
        "post_count": total,
        "low_sample": total < settings().min_slice_posts,
        "counts": counts,
        "shares": _share(counts),
        "avg_intensity": round(float(intensity["avg"]), 2) if intensity["avg"] else None,
    }


@app.get("/api/mood/series")
@cached
def mood_series(
    track: str = Query("all"),
    source: str = Query("all"),
    topic: str = Query("all"),
    days: int = Query(30, ge=1, le=400),
    bucket: str = Query("day", pattern="^(hour|day)$"),
) -> dict:
    """Panel 2: emotion share over time."""
    _validate(track, source, topic)
    with conn() as c:
        rows = c.execute(
            """
            select date_trunc(%s, h.hour) as bucket,
                   e.key as emotion,
                   sum(e.value::int)::int as n
            from hourly_mood h, jsonb_each_text(h.emotion_counts) e
            where h.rubric_version = %s
              and h.source = %s and h.track = %s and h.topic = %s
              and h.language = 'all'
              and h.hour > now() - make_interval(days => %s)
            group by 1, 2
            order by 1
            """,
            (bucket, RUBRIC_VERSION, source, track, topic, days),
        ).fetchall()

    buckets: dict[dt.datetime, dict[str, int]] = {}
    for r in rows:
        slot = buckets.setdefault(r["bucket"], {e: 0 for e in EMOTIONS})
        if r["emotion"] in slot:
            slot[r["emotion"]] = r["n"]

    points = []
    for when in sorted(buckets):
        counts = buckets[when]
        total = sum(counts.values())
        points.append(
            {
                "t": when.isoformat(),
                "post_count": total,
                "low_sample": total < settings().min_slice_posts,
                "counts": counts,
                "shares": _share(counts),
            }
        )
    return {"bucket": bucket, "track": track, "source": source, "topic": topic,
            "points": points}


@app.get("/api/mood/by-topic")
@cached
def mood_by_topic(
    track: str = Query("all"),
    source: str = Query("all"),
    hours: int = Query(168, ge=1, le=8760),
) -> dict:
    """Panel 3: emotion mix per topic - fear about jobs vs excitement about money."""
    _validate(track, source, "all")
    with conn() as c:
        rows = c.execute(
            """
            select h.topic, e.key as emotion, sum(e.value::int)::int as n
            from hourly_mood h, jsonb_each_text(h.emotion_counts) e
            where h.rubric_version = %s
              and h.source = %s and h.track = %s and h.topic <> 'all'
              and h.language = 'all'
              and h.hour > now() - make_interval(hours => %s)
            group by 1, 2
            """,
            (RUBRIC_VERSION, source, track, hours),
        ).fetchall()

    by_topic: dict[str, dict[str, int]] = {}
    for r in rows:
        slot = by_topic.setdefault(r["topic"], {e: 0 for e in EMOTIONS})
        if r["emotion"] in slot:
            slot[r["emotion"]] = r["n"]

    out = []
    for topic, counts in by_topic.items():
        total = sum(counts.values())
        out.append(
            {
                "topic": topic,
                "post_count": total,
                "low_sample": total < settings().min_slice_posts,
                "counts": counts,
                "shares": _share(counts),
            }
        )
    out.sort(key=lambda d: d["post_count"], reverse=True)
    return {"window_hours": hours, "track": track, "source": source, "topics": out}


@app.get("/api/stance/series")
@cached
def stance_series(
    track: str = Query("all"),
    source: str = Query("all"),
    days: int = Query(30, ge=1, le=400),
    bucket: str = Query("day", pattern="^(hour|day)$"),
) -> dict:
    """Panel 4: using vs avoiding vs forced vs observing, over time."""
    _validate(track, source, "all")
    with conn() as c:
        rows = c.execute(
            """
            select date_trunc(%s, h.hour) as bucket,
                   s.key as stance,
                   sum(s.value::int)::int as n
            from hourly_mood h, jsonb_each_text(h.stance_counts) s
            where h.rubric_version = %s
              and h.source = %s and h.track = %s and h.topic = 'all'
              and h.language = 'all'
              and h.hour > now() - make_interval(days => %s)
            group by 1, 2
            order by 1
            """,
            (bucket, RUBRIC_VERSION, source, track, days),
        ).fetchall()

    buckets: dict[dt.datetime, dict[str, int]] = {}
    for r in rows:
        slot = buckets.setdefault(r["bucket"], {s: 0 for s in STANCES})
        if r["stance"] in slot:
            slot[r["stance"]] = r["n"]

    points = []
    for when in sorted(buckets):
        counts = buckets[when]
        total = sum(counts.values())
        points.append(
            {
                "t": when.isoformat(),
                "post_count": total,
                "low_sample": total < settings().min_slice_posts,
                "counts": counts,
                "shares": _share(counts),
            }
        )
    return {"bucket": bucket, "track": track, "source": source, "points": points}


@app.get("/api/tracks")
@cached
def tracks(hours: int = Query(168, ge=1, le=8760)) -> dict:
    """Panel 5: AI vs SI side by side."""
    out = []
    for track in TRACKS:
        data = mood_now(track=track, source="all", hours=hours)
        out.append({"track": track, **data})
    return {"window_hours": hours, "tracks": out}


@app.get("/api/sources")
@cached
def sources(track: str = Query("all"), hours: int = Query(168, ge=1, le=8760)) -> dict:
    """Panel 6: the same emotions per platform, each with its skew label."""
    _validate(track, "all", "all")
    out = []
    for source in SOURCES:
        data = mood_now(track=track, source=source, hours=hours)
        out.append(
            {
                "source": source,
                "label": SOURCE_LABELS.get(source, ""),
                "label_ar": SOURCE_LABELS_AR.get(source, ""),
                **data,
            }
        )
    return {"window_hours": hours, "track": track, "sources": out}


@app.get("/api/words")
@cached
def words(
    track: str = Query("all"),
    source: str = Query("all"),
    days: int = Query(7, ge=1, le=90),
) -> dict:
    """Panel 7: rising words and emojis, this period vs the one before.

    `top_keywords` / `top_emojis` are already per-hour top-N lists, so these
    are rankings of what was prominent, not exhaustive corpus frequencies.
    """
    _validate(track, source, "all")

    def _tally(column: str, key: str, start_days: int, end_days: int) -> dict[str, int]:
        with conn() as c:
            rows = c.execute(
                f"""
                select item->>%s as term, sum((item->>'n')::int)::int as n
                from hourly_mood h, jsonb_array_elements(h.{column}) item
                where h.rubric_version = %s
                  and h.source = %s and h.track = %s and h.topic = 'all'
                  and h.language = 'all'
                  and h.hour >  now() - make_interval(days => %s)
                  and h.hour <= now() - make_interval(days => %s)
                group by 1
                """,
                (key, RUBRIC_VERSION, source, track, start_days, end_days),
            ).fetchall()
        return {r["term"]: r["n"] for r in rows if r["term"]}

    def _rising(column: str, key: str, limit: int) -> list[dict]:
        current = _tally(column, key, days, 0)
        previous = _tally(column, key, days * 2, days)
        terms = set(current) | set(previous)
        out = []
        for term in terms:
            now_n = current.get(term, 0)
            prev_n = previous.get(term, 0)
            if now_n < 3:  # ignore one-off noise
                continue
            out.append(
                {
                    "term": term,
                    "now": now_n,
                    "previous": prev_n,
                    "delta": now_n - prev_n,
                    # +1 smoothing so a term new this week is a finite ratio.
                    "ratio": round((now_n + 1) / (prev_n + 1), 2),
                    "is_new": prev_n == 0,
                }
            )
        out.sort(key=lambda d: (d["ratio"], d["now"]), reverse=True)
        return out[:limit]

    return {
        "period_days": days,
        "track": track,
        "source": source,
        "keywords": _rising("top_keywords", "k", 20),
        "emojis": _rising("top_emojis", "e", 12),
    }


@app.get("/api/reality-check")
@cached
def reality_check() -> dict:
    """Panel 8: hand-entered published survey figures, with links."""
    with conn() as c:
        rows = c.execute(
            """
            select published_at, publisher, question, value, url
            from survey_points order by published_at desc
            """
        ).fetchall()
    return {
        "note_ar": (
            "أرقام الاستطلاعات مُدخلة يدويًا من تقارير منشورة، وهي تقيس "
            "مجتمعات وأسئلة مختلفة عن هذه اللوحة. وجودها هنا للمراجعة لا "
            "للمقارنة المباشرة."
        ),
        "note": (
            "Survey figures are entered by hand from published reports and measure "
            "different populations and questions than this dashboard. They are here "
            "as a check on it, not as a like-for-like comparison."
        ),
        "points": [
            {
                "published_at": r["published_at"].isoformat(),
                "publisher": r["publisher"],
                "question": r["question"],
                "value": r["value"],
                "url": r["url"],
            }
            for r in rows
        ],
    }


@app.get("/api/events")
@cached
def events(days: int = Query(90, ge=1, le=1000)) -> dict:
    """Event markers for the time series: launches, layoffs, regulation."""
    with conn() as c:
        rows = c.execute(
            """
            select happened_at, title, url from events
            where happened_at > now() - make_interval(days => %s)
            order by happened_at
            """,
            (days,),
        ).fetchall()
    return {
        "events": [
            {
                "t": r["happened_at"].isoformat(),
                "title": r["title"],
                "url": r["url"],
            }
            for r in rows
        ]
    }


@app.get("/api/attention")
@cached
def attention(days: int = Query(30, ge=1, le=400)) -> dict:
    """Wikipedia pageviews: how many people looked AI topics up.

    A different kind of measurement from every other endpoint here, and the
    response says so in `caveat` rather than leaving the UI to remember. The
    posting sources only ever show people who chose to post; this shows
    people who went looking and said nothing. It carries no emotion, because
    a pageview has none - a spike is as consistent with alarm as with
    enthusiasm.
    """
    with conn() as c:
        rows = c.execute(
            """
            select article, day, views
            from attention
            where day > current_date - make_interval(days => %s)
            order by day
            """,
            (days,),
        ).fetchall()

    by_article: dict[str, list[dict]] = {}
    totals: dict[str, int] = {}
    for r in rows:
        by_article.setdefault(r["article"], []).append(
            {"t": r["day"].isoformat(), "views": r["views"]}
        )
        totals[r["article"]] = totals.get(r["article"], 0) + r["views"]

    # Daily total across all tracked pages, which is the headline line.
    per_day: dict[str, int] = {}
    for r in rows:
        key = r["day"].isoformat()
        per_day[key] = per_day.get(key, 0) + r["views"]

    return {
        "window_days": days,
        "caveat": (
            "Pageviews measure attention, not opinion. A rise means more "
            "people looked these pages up, which is as consistent with alarm "
            "as with enthusiasm. Counts are daily, lag about a day, and are "
            "revised as Wikipedia filters out automated traffic."
        ),
        # Biggest first, so the UI does not have to decide what matters.
        "articles": [
            {
                "article": name,
                "label": name.replace("_", " "),
                "total": totals[name],
                "points": points,
            }
            for name, points in sorted(
                by_article.items(), key=lambda kv: totals[kv[0]], reverse=True
            )
        ],
        "total": [{"t": k, "views": v} for k, v in sorted(per_day.items())],
    }


@app.get("/api/health")
def health(response: Response) -> dict:
    """Liveness plus a staleness signal, for uptime checks."""
    response.headers["Cache-Control"] = "no-store"
    try:
        with conn() as c:
            row = c.execute(
                "select max(hour) as h from hourly_mood where rubric_version = %s",
                (RUBRIC_VERSION,),
            ).fetchone()
    except Exception as exc:  # noqa: BLE001 - health must report, not raise
        raise HTTPException(503, f"database unavailable: {type(exc).__name__}") from exc

    latest = row["h"]
    age_hours = (
        (dt.datetime.now(dt.UTC) - latest).total_seconds() / 3600 if latest else None
    )
    return {
        "ok": True,
        "latest_hour": latest.isoformat() if latest else None,
        "data_age_hours": round(age_hours, 2) if age_hours is not None else None,
        # Two and a half times the expected interval: long enough that a
        # single dropped run is not an alert, short enough that a genuinely
        # dead pipeline is. Hardcoding 3 hours here while the data refreshed
        # daily meant this flag was simply always true.
        "stale": age_hours is None or age_hours > EXPECTED_UPDATE_HOURS * 2.5,
    }


@app.middleware("http")
async def add_cache_headers(request, call_next):
    """Let a CDN or browser hold public aggregates briefly."""
    response = await call_next(request)
    if request.url.path.startswith("/api/") and request.url.path != "/api/health":
        response.headers.setdefault("Cache-Control", f"public, max-age={CACHE_SECONDS}")
    return response
