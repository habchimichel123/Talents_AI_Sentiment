"""GDELT parsing and throttle detection, without network.

The throttle tests matter more than they look. GDELT signals a rate-limit
breach two different ways - HTTP 429, and HTTP 200 with a plain-text sentence
where JSON should be - and the second one is the dangerous one: handled
naively it surfaces as a JSON parse error, which reads as a bug in us and
sends the next person debugging the parser instead of waiting six seconds.
"""

from __future__ import annotations

import datetime as dt

import pytest

from collectors.gdelt import SOURCE, GdeltThrottled, _decode, parse_articles

SINCE = dt.datetime(2026, 12, 2, 0, 0, tzinfo=dt.UTC)

THROTTLE_BODY = (
    "Please limit requests to one every 5 seconds or contact "
    "kalev.leetaru5@gmail.com for larger queries."
)


def article(**over) -> dict:
    base = {
        "url": "https://example.com/ai-takes-jobs",
        "title": "Artificial intelligence is reshaping the job market",
        "seendate": "20261202T021500Z",
        "domain": "example.com",
        "language": "English",
        "sourcecountry": "United States",
    }
    base.update(over)
    return base


def test_parses_an_article():
    out = parse_articles({"articles": [article()]}, SINCE)
    assert len(out) == 1
    assert out[0].source == SOURCE
    assert out[0].source_id == "https://example.com/ai-takes-jobs"
    assert out[0].language == "en"


def test_compact_seendate_becomes_utc():
    out = parse_articles({"articles": [article()]}, SINCE)
    assert out[0].created_at == dt.datetime(2026, 12, 2, 2, 15, tzinfo=dt.UTC)


def test_language_name_is_mapped_to_a_code():
    """GDELT says "English"; everything else in this system says "en". An
    unmapped value would be filtered out by the aggregator as not-English."""
    assert parse_articles({"articles": [article()]}, SINCE)[0].language == "en"
    other = parse_articles({"articles": [article(language="Spanish")]}, SINCE)
    # Still collected if it passes the keyword gate, but not claimed as English.
    assert all(p.language is None for p in other)


def test_headlines_carry_no_engagement():
    """Outlets have no engagement metric here. Inventing one from domain
    popularity would be a different measurement wearing the same column."""
    assert parse_articles({"articles": [article()]}, SINCE)[0].engagement is None


def test_articles_before_since_are_dropped():
    old = article(seendate="20261201T000000Z")
    assert parse_articles({"articles": [old]}, SINCE) == []


@pytest.mark.parametrize("bad", [None, "", "2026-12-02T02:15:00Z", "garbage"])
def test_malformed_seendate_is_skipped_not_guessed(bad):
    assert parse_articles({"articles": [article(seendate=bad)]}, SINCE) == []


def test_article_without_a_url_is_skipped():
    assert parse_articles({"articles": [article(url=None)]}, SINCE) == []


def test_off_topic_headline_is_gated_out():
    """GDELT's query is broad and catches stories where the term is
    incidental. The shared keyword gate still applies."""
    out = parse_articles(
        {"articles": [article(title="Fitch revises Malaysia outlook on semiconductors")]},
        SINCE,
    )
    assert out == []


def test_malformed_payloads_do_not_raise():
    assert parse_articles({}, SINCE) == []
    assert parse_articles({"articles": None}, SINCE) == []
    assert parse_articles({"articles": []}, SINCE) == []
    assert parse_articles({"articles": [{}]}, SINCE) == []


# --- throttle detection ----------------------------------------------------


def test_plain_text_throttle_is_recognised_not_reported_as_bad_json():
    with pytest.raises(GdeltThrottled):
        _decode(THROTTLE_BODY)


def test_throttle_message_is_preserved_for_the_log():
    try:
        _decode(THROTTLE_BODY)
    except GdeltThrottled as exc:
        assert "limit requests" in str(exc)


def test_real_json_still_parses():
    assert _decode('{"articles": []}') == {"articles": []}


def test_leading_whitespace_does_not_look_like_throttling():
    assert _decode('\n  {"articles": []}') == {"articles": []}


def test_other_non_json_is_a_plain_error_not_a_throttle():
    """An HTML error page is a real failure and must not be mistaken for
    "wait and retry", or the collector would spin on it."""
    with pytest.raises(ValueError) as caught:
        _decode("<html><body>502 Bad Gateway</body></html>")
    assert not isinstance(caught.value, GdeltThrottled)
