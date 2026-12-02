"""Mastodon parsing, without network.

The filters here are not cosmetic. A hashtag timeline is open to anyone who
types the tag, so it carries broadcast spam, boosts of other people's posts,
and languages the aggregator never reports. Each of those, left in, is either
money spent on a row that can never appear in a number, or someone else's
words counted as an opinion.
"""

from __future__ import annotations

import datetime as dt

import pytest

from collectors.mastodon import MAX_TAGS, SOURCE, _clean, parse_timeline

SINCE = dt.datetime(2026, 12, 1, 12, 0, tzinfo=dt.UTC)
AFTER = "2026-12-01T13:00:00.000Z"
BEFORE = "2026-12-01T11:00:00.000Z"


def status(**over) -> dict:
    base = {
        "id": "117715593738251679",
        "uri": "https://mastodon.social/users/someone/statuses/117715593738251679",
        "created_at": AFTER,
        "content": "<p>AI is going to change everything about my job</p>",
        "language": "en",
        "favourites_count": 3,
        "reblogs_count": 2,
        "tags": [{"name": "ai"}],
        "account": {"username": "someone", "display_name": "Some One"},
    }
    base.update(over)
    return base


def test_parses_a_status():
    out = parse_timeline([status()], SINCE)
    assert len(out) == 1
    assert out[0].source == SOURCE
    # engagement is favourites + boosts
    assert out[0].engagement == 5
    assert out[0].language == "en"


def test_account_is_never_stored():
    """Every status carries a full account object. Nothing may reach the
    database from it - this is one attribute access away from a breach that
    nothing else in the system would catch."""
    out = parse_timeline(
        [status(account={"username": "real_person", "display_name": "Real Person"})],
        SINCE,
    )
    assert len(out) == 1
    assert "real_person" not in repr(out[0])
    assert "Real Person" not in repr(out[0])
    assert not hasattr(out[0], "account")


def test_identity_is_the_uri_not_the_local_id():
    """The same federated post has a different `id` on every instance that
    holds it and one shared `uri`. Keying on `id` would store it once per
    instance and inflate every count."""
    shared = "https://mastodon.social/users/a/statuses/1"
    a = status(id="111", uri=shared)
    b = status(id="222", uri=shared)
    out = parse_timeline([a, b], SINCE)
    assert {p.source_id for p in out} == {shared}


def test_boosts_are_skipped():
    """A boost carries someone else's post in `reblog`. Counting it would
    count that text twice and attribute it to the booster."""
    assert parse_timeline([status(reblog=status())], SINCE) == []


def test_html_is_stripped_and_entities_decoded():
    text = _clean("<p>AI &amp; jobs</p><p>second line</p>")
    assert "<p>" not in text
    assert "&amp;" not in text
    assert "AI & jobs" in text
    assert "second line" in text


def test_paragraphs_do_not_run_together():
    """Without replacing the closing tag first, two sentences become one
    word at the join and the keyword gate can miss the term."""
    text = _clean("<p>I use AI daily</p><p>Jobs are changing</p>")
    assert "dailyJobs" not in text


def test_non_english_declared_language_is_dropped():
    """The aggregator reports English only, so a post declared as another
    language is classifier spend that cannot affect any published number."""
    assert parse_timeline([status(language="ja")], SINCE) == []
    assert parse_timeline([status(language="de")], SINCE) == []


def test_english_regional_variants_are_kept():
    out = parse_timeline([status(language="en-GB")], SINCE)
    assert len(out) == 1


def test_missing_language_is_kept_for_the_classifier():
    """Dropping these would silently lose English posts from clients that do
    not set the field."""
    out = parse_timeline([status(language=None)], SINCE)
    assert len(out) == 1
    assert out[0].language is None


def test_tag_stuffed_spam_is_dropped():
    """A dozen tags on one sentence is the signature of broadcast spam, which
    hashtag timelines are full of."""
    spam = status(tags=[{"name": f"tag{i}"} for i in range(MAX_TAGS + 1)])
    assert parse_timeline([spam], SINCE) == []


def test_a_normal_number_of_tags_is_kept():
    ok = status(tags=[{"name": f"tag{i}"} for i in range(MAX_TAGS)])
    assert len(parse_timeline([ok], SINCE)) == 1


def test_posts_before_since_are_dropped():
    assert parse_timeline([status(created_at=BEFORE)], SINCE) == []


@pytest.mark.parametrize("bad", [None, "", "not-a-date", 12345])
def test_malformed_timestamps_are_skipped_not_guessed(bad):
    assert parse_timeline([status(created_at=bad)], SINCE) == []


def test_status_without_a_uri_is_skipped():
    assert parse_timeline([status(uri=None)], SINCE) == []


def test_off_topic_tagged_post_is_gated_out():
    """Anyone can tag anything #ai. The shared keyword gate still applies."""
    out = parse_timeline([status(content="<p>My sourdough starter died</p>")], SINCE)
    assert out == []


def test_malformed_payloads_do_not_raise():
    assert parse_timeline([], SINCE) == []
    assert parse_timeline({}, SINCE) == []
    assert parse_timeline([{}], SINCE) == []
    assert parse_timeline(["not a dict"], SINCE) == []
    assert parse_timeline(None, SINCE) == []
