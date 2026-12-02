"""Wikipedia pageview parsing, without network.

This is the one source whose numbers are not opinions, and the one whose
failure mode is a silent zero rather than a visible gap: a renamed article
returns 404, and a parser that treated that as "no views" would draw a
collapse in public attention that never happened.
"""

from __future__ import annotations

import datetime as dt

import pytest

from collectors.wikipedia import ARTICLES, PROJECT, parse_pageviews


def item(**over) -> dict:
    base = {
        "project": "en.wikipedia",
        "article": "ChatGPT",
        "granularity": "daily",
        "timestamp": "2026112500",
        "access": "all-access",
        "agent": "user",
        "views": 26557,
    }
    base.update(over)
    return base


def test_parses_a_day():
    rows = parse_pageviews({"items": [item()]})
    assert rows == [("en.wikipedia", "ChatGPT", dt.date(2026, 11, 25), 26557)]


def test_timestamp_hour_suffix_is_handled():
    """Wikipedia appends a zero hour to a daily timestamp: 20261125 ->
    2026112500. Parsing the whole string as a date fails."""
    rows = parse_pageviews({"items": [item(timestamp="2026113000")]})
    assert rows[0][2] == dt.date(2026, 11, 30)


@pytest.mark.parametrize("bad", [None, "", "2026-11-25", "oops", 20261125, "2026"])
def test_malformed_timestamp_is_skipped(bad):
    assert parse_pageviews({"items": [item(timestamp=bad)]}) == []


@pytest.mark.parametrize("bad", [None, "lots", -5, 1.5])
def test_non_integer_or_negative_views_are_skipped(bad):
    """A negative or non-integer count is a broken response, and storing it
    would put a nonsense point in the middle of the line."""
    assert parse_pageviews({"items": [item(views=bad)]}) == []


def test_zero_views_is_kept():
    """Zero is a real measurement, unlike a missing one."""
    rows = parse_pageviews({"items": [item(views=0)]})
    assert len(rows) == 1
    assert rows[0][3] == 0


def test_rows_missing_identity_are_skipped():
    assert parse_pageviews({"items": [item(article=None)]}) == []
    assert parse_pageviews({"items": [item(project=None)]}) == []


def test_malformed_payloads_do_not_raise():
    assert parse_pageviews({}) == []
    assert parse_pageviews({"items": None}) == []
    assert parse_pageviews({"items": []}) == []
    assert parse_pageviews({"items": [{}]}) == []
    assert parse_pageviews(None) == []
    assert parse_pageviews("not json") == []


def test_tracked_articles_are_plausible_titles():
    """Titles must match Wikipedia's exact spelling or that article alone
    404s - a failure that costs one line on the chart and nothing louder."""
    for a in ARTICLES:
        assert a == a.strip()
        assert " " not in a, f"{a}: Wikipedia titles use underscores"
        assert not a.startswith("/") and "?" not in a


def test_project_is_a_wikipedia_project():
    assert PROJECT.endswith(".wikipedia")
