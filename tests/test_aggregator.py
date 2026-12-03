"""Aggregator invariants, against a real database.

These are the properties that make `hourly_mood` trustworthy. The riskiest is
the first: a post with two topics must appear in both topic rows but be counted
ONCE in the topic='all' rollup. Getting that wrong inflates every headline
number, and nothing in the UI would reveal it.

Skipped automatically when no database is reachable, so `pytest` still works
without docker running.
"""

from __future__ import annotations

import datetime as dt

import pytest

from aggregator.build import build
from classifier.rubric import RUBRIC_VERSION
from common.db import conn

pytestmark = pytest.mark.usefixtures("seeded_hour")

# A sentinel hour far in the past. Using "an hour ago" would mix these six
# posts with whatever real or dev-seeded data occupies that hour, and the
# hand-counted assertions below would be meaningless.
HOUR = dt.datetime(2001, 1, 1, 3, 0, tzinfo=dt.UTC)
# Window just wide enough to cover HOUR, so the rebuild touches nothing else.
_UNTIL = HOUR + dt.timedelta(hours=1)


def _rebuild() -> None:
    build(hours_back=1, until=_UNTIL)


def _db_available() -> bool:
    try:
        with conn() as c:
            c.execute("select 1")
        return True
    except Exception:  # noqa: BLE001
        return False


pytest.importorskip("psycopg")
if not _db_available():
    pytest.skip(
        "no database reachable; run `docker compose up -d`", allow_module_level=True
    )


@pytest.fixture(scope="module")
def seeded_hour():
    """Insert a known, hand-countable set of posts for one hour, then clean up.

    Posts are tagged 'en' because the aggregator counts only the languages in
    settings().aggregate_languages. The language dimension itself is covered
    in tests/test_language_dimension.py.

    Six posts, deliberately shaped:
      - 3 bluesky (one with TWO topics), 2 hackernews, 1 bluesky not about AI
      - mixed tracks, so the track rollup can be checked
    """
    marker = "pytest-agg"
    rows = [
        # (source, source_id, track, emotion, stance, intensity, topics, about_ai)
        ("bluesky", f"{marker}-1", "ai", "fear", "observing", 4, ["jobs", "money"], True),
        ("bluesky", f"{marker}-2", "ai", "fear", "using", 3, ["jobs"], True),
        ("bluesky", f"{marker}-3", "si", "excitement", "observing", 5, ["safety_si"], True),
        ("hackernews", f"{marker}-4", "ai", "trust", "using", 2, ["productivity"], True),
        ("hackernews", f"{marker}-5", "ai", "anger", "avoiding", 5, ["jobs"], True),
        # Not about AI: must be excluded from every count.
        ("bluesky", f"{marker}-6", "ai", "neutral", "observing", 1, ["other"], False),
    ]

    with conn() as c, c.cursor() as cur:
        for source, sid, track, emotion, stance, intensity, topics, about in rows:
            cur.execute(
                """
                insert into posts (source, source_id, created_at, track, text, language)
                values (%s, %s, %s, %s, %s, 'en')
                on conflict (source, source_id) do update set created_at = excluded.created_at
                returning id
                """,
                (source, sid, HOUR + dt.timedelta(minutes=5), track, f"{marker} text"),
            )
            post_id = cur.fetchone()["id"]
            cur.execute(
                """
                insert into classifications
                    (post_id, rubric_version, is_about_ai, emotion, topics,
                     stance, intensity, emojis, keywords)
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                on conflict (post_id, rubric_version) do update set
                    is_about_ai = excluded.is_about_ai,
                    emotion = excluded.emotion,
                    topics = excluded.topics
                """,
                (
                    post_id,
                    RUBRIC_VERSION,
                    about,
                    emotion,
                    topics,
                    stance,
                    intensity,
                    [],
                    ["testkw"],
                ),
            )

    _rebuild()
    yield

    with conn() as c:
        c.execute("delete from posts where source_id like %s", (f"{marker}%",))
        c.execute("delete from hourly_mood where hour = %s", (HOUR,))


def _row(source: str, track: str, topic: str, language: str = "all"):
    """One aggregate row.

    `language` must be pinned. Since it became a dimension there are several
    rows per (source, track, topic) - one per language plus the 'all'
    rollup - and a query without it returns whichever the planner reaches
    first. These tests seed English only, so every row holds the same
    numbers and the omission would pass by luck rather than by being right.
    """
    with conn() as c:
        return c.execute(
            """
            select post_count, emotion_counts, stance_counts, avg_intensity
            from hourly_mood
            where hour = %s and source = %s and track = %s and topic = %s
              and language = %s and rubric_version = %s
            """,
            (HOUR, source, track, topic, language, RUBRIC_VERSION),
        ).fetchone()


def test_multi_topic_post_counted_once_in_all_rollup():
    """The invariant most likely to break. Post 1 has two topics."""
    row = _row("all", "all", "all")
    assert row is not None
    # 5 eligible posts; the 6th is is_about_ai = false.
    assert row["post_count"] == 5


def test_multi_topic_post_appears_in_each_topic_row():
    jobs = _row("all", "all", "jobs")
    money = _row("all", "all", "money")
    assert jobs["post_count"] == 3     # posts 1, 2, 5
    assert money["post_count"] == 1    # post 1 only


def test_not_about_ai_is_excluded_everywhere():
    """The 'other' topic row exists only for the excluded post, so it must
    be absent entirely rather than present with a zero count."""
    assert _row("all", "all", "other") is None


def test_source_rollup_sums_to_all():
    total = _row("all", "all", "all")["post_count"]
    parts = sum(
        _row(s, "all", "all")["post_count"] for s in ("bluesky", "hackernews")
    )
    assert parts == total


def test_track_rollup_sums_to_all():
    total = _row("all", "all", "all")["post_count"]
    parts = _row("all", "ai", "all")["post_count"] + _row("all", "si", "all")["post_count"]
    assert parts == total


def test_emotion_counts_sum_to_post_count():
    row = _row("all", "all", "all")
    assert sum(int(v) for v in row["emotion_counts"].values()) == row["post_count"]


def test_stance_counts_sum_to_post_count():
    row = _row("all", "all", "all")
    assert sum(int(v) for v in row["stance_counts"].values()) == row["post_count"]


def test_every_taxonomy_key_present_even_when_zero():
    """A missing key would force the dashboard to guess whether zero means
    'none' or 'not measured'."""
    from common.config import EMOTIONS, STANCES

    row = _row("all", "all", "all")
    assert set(row["emotion_counts"]) == set(EMOTIONS)
    assert set(row["stance_counts"]) == set(STANCES)


def test_emotion_counts_are_correct():
    row = _row("all", "all", "all")
    counts = {k: int(v) for k, v in row["emotion_counts"].items()}
    assert counts["fear"] == 2
    assert counts["excitement"] == 1
    assert counts["trust"] == 1
    assert counts["anger"] == 1
    assert counts["neutral"] == 0  # the excluded post's emotion


def test_avg_intensity_weighted_correctly():
    row = _row("all", "all", "all")
    # (4 + 3 + 5 + 2 + 5) / 5 = 3.8
    assert row["avg_intensity"] == pytest.approx(3.8, abs=0.01)


def test_rebuild_is_idempotent():
    before = _row("all", "all", "all")["post_count"]
    _rebuild()
    after = _row("all", "all", "all")["post_count"]
    assert before == after


def test_non_english_posts_are_excluded():
    """v1 is English-only (brief section 11). Collectors are language-agnostic,
    so if this filter regresses, Spanish and Japanese posts silently join the
    English mood numbers and nothing in the UI would show it."""
    marker = "pytest-lang"
    with conn() as c, c.cursor() as cur:
        cur.execute(
            """
            insert into posts (source, source_id, created_at, track, text, language)
            values ('bluesky', %s, %s, 'ai', 'lang test', 'es')
            on conflict (source, source_id) do update set language = 'es'
            returning id
            """,
            (marker, HOUR + dt.timedelta(minutes=6)),
        )
        post_id = cur.fetchone()["id"]
        cur.execute(
            """
            insert into classifications
                (post_id, rubric_version, is_about_ai, emotion, topics,
                 stance, intensity, emojis, keywords)
            values (%s, %s, true, 'fear', %s, 'observing', 3, '{}', '{}')
            on conflict (post_id, rubric_version) do nothing
            """,
            (post_id, RUBRIC_VERSION, ["jobs"]),
        )

    try:
        _rebuild()
        # Still 5: the Spanish post must not be counted.
        assert _row("all", "all", "all")["post_count"] == 5
    finally:
        with conn() as c:
            c.execute("delete from posts where source_id = %s", (marker,))
        _rebuild()
