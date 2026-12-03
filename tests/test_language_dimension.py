"""Language as a dimension of the aggregate, not a filter on it.

Arabic and English are two populations, and averaging them into one number
would make "the mood" move whenever the MIX of languages moved - which is a
fact about what the collectors reached that hour, not about how anyone
feels. Adding a few Arabic sources on a quiet English day would read as a
genuine shift in sentiment, and nothing in the chart would say otherwise.

So each language is stored separately and 'all' is stored as a real rollup
alongside them. These tests pin the two properties that makes true: the
per-language rows are genuinely separate, and the rollup is the sum rather
than a duplicate of one of them.
"""

from __future__ import annotations

import datetime as dt

import pytest

from classifier.rubric import RUBRIC_VERSION
from common.config import EMOTIONS, PULSE_EMOTIONS, PULSE_FROM_EMOTION

pytest.importorskip("psycopg")

from common.db import conn  # noqa: E402

# A sentinel hour far from any real data, so hand-counted numbers cannot be
# contaminated by collection running alongside the tests.
HOUR = dt.datetime(2001, 7, 4, 9, 0, tzinfo=dt.UTC)
MARKER = "pytest-lang"


def _db_available() -> bool:
    try:
        with conn() as c:
            c.execute("select 1")
        return True
    except Exception:  # noqa: BLE001
        return False


if not _db_available():
    pytest.skip("no database reachable", allow_module_level=True)

from aggregator import build as aggregator  # noqa: E402


@pytest.fixture(scope="module")
def seeded():
    """Three English posts and two Arabic ones, in one hour.

    The emotions differ by language on purpose: if the two were identical,
    every assertion below would pass even if the aggregator ignored language
    entirely.
    """
    rows = [
        ("en", "fear", 1),
        ("en", "fear", 2),
        ("en", "excitement", 3),
        ("ar", "disgust", 4),
        ("ar", "existential_threat", 5),
    ]
    with conn() as c, c.cursor() as cur:
        for i, (lang, emotion, n) in enumerate(rows):
            cur.execute(
                """
                insert into posts (source, source_id, created_at, track, text, language)
                values ('bluesky', %s, %s, 'ai', %s, %s)
                on conflict (source, source_id) do update set language = excluded.language
                returning id
                """,
                (f"{MARKER}-{i}", HOUR + dt.timedelta(minutes=1), f"{MARKER} text", lang),
            )
            post_id = cur.fetchone()["id"]
            cur.execute(
                """
                insert into classifications
                    (post_id, rubric_version, is_about_ai, emotion, topics,
                     stance, intensity, emojis, keywords, ai_written)
                values (%s, %s, true, %s, %s, 'observing', 3, '{}', '{}', %s)
                on conflict (post_id, rubric_version) do update set
                    emotion = excluded.emotion, ai_written = excluded.ai_written
                """,
                (post_id, RUBRIC_VERSION, emotion, ["other"], n),
            )

    aggregator.build(
        hours_back=2, until=HOUR + dt.timedelta(hours=1)
    )
    yield
    with conn() as c:
        c.execute("delete from posts where source_id like %s", (f"{MARKER}%",))
        c.execute("delete from hourly_mood where hour = %s", (HOUR,))


def _row(language: str):
    with conn() as c:
        return c.execute(
            """
            select post_count, emotion_counts, avg_ai_written
            from hourly_mood
            where hour = %s and source = 'all' and track = 'all'
              and topic = 'all' and language = %s and rubric_version = %s
            """,
            (HOUR, language, RUBRIC_VERSION),
        ).fetchone()


def test_each_language_gets_its_own_row(seeded):
    assert _row("en")["post_count"] == 3
    assert _row("ar")["post_count"] == 2


def test_the_all_rollup_is_the_sum_not_a_copy(seeded):
    """The failure this catches is the rollup quietly becoming one language's
    numbers - which looks completely normal until the languages diverge."""
    assert _row("all")["post_count"] == 5


def test_languages_do_not_leak_into_each_other(seeded):
    """Arabic emotions must not appear in the English row, and vice versa."""
    en = _row("en")["emotion_counts"]
    ar = _row("ar")["emotion_counts"]
    assert en["fear"] == 2 and en["excitement"] == 1
    assert en["disgust"] == 0 and en["existential_threat"] == 0
    assert ar["disgust"] == 1 and ar["existential_threat"] == 1
    assert ar["fear"] == 0


def test_the_rollup_sums_each_emotion(seeded):
    all_counts = _row("all")["emotion_counts"]
    en = _row("en")["emotion_counts"]
    ar = _row("ar")["emotion_counts"]
    for emotion in EMOTIONS:
        assert all_counts[emotion] == en[emotion] + ar[emotion], emotion


def test_ai_written_is_averaged_per_language(seeded):
    """English posts scored 1, 2, 3; Arabic scored 4, 5."""
    assert _row("en")["avg_ai_written"] == pytest.approx(2.0)
    assert _row("ar")["avg_ai_written"] == pytest.approx(4.5)
    assert _row("all")["avg_ai_written"] == pytest.approx(3.0)


def test_the_new_emotions_survive_the_round_trip(seeded):
    """disgust and existential_threat are the two rubric v2 adds. If the
    taxonomy and the aggregate's jsonb keys ever disagree, they come back
    missing rather than zero, and the dashboard shows a hole."""
    counts = _row("all")["emotion_counts"]
    assert counts["disgust"] == 1
    assert counts["existential_threat"] == 1
    assert set(counts) == set(EMOTIONS)


# --- the five-emotion presentation mapping ---------------------------------


def test_every_stored_emotion_has_a_pulse_home():
    """Nine are stored, five are shown. A stored emotion with no mapping
    would vanish from the artwork without the shares failing to sum - the
    quietest possible way to lose data."""
    assert set(PULSE_FROM_EMOTION) == set(EMOTIONS)
    assert set(PULSE_FROM_EMOTION.values()) == set(PULSE_EMOTIONS)


def test_the_mapping_is_a_function_not_a_guess():
    """Exactly one home each, so the five shares always sum to the whole."""
    for emotion in EMOTIONS:
        assert isinstance(PULSE_FROM_EMOTION[emotion], str)


def test_the_two_new_emotions_map_to_themselves():
    """They exist specifically because the Pulse taxonomy needs them; folding
    them into something else would defeat the reason for the rubric bump."""
    assert PULSE_FROM_EMOTION["disgust"] == "disgust"
    assert PULSE_FROM_EMOTION["existential_threat"] == "existential_threat"
