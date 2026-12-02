"""The hand-entered event markers.

A marker is a stronger claim than it looks. Placing a vertical line on a day
invites the reader to attribute that day's movement to that event, so a
marker on the wrong day manufactures a causal story the data does not
support. Nothing downstream can detect it.

These tests cover the properties that keep a marker checkable - a source
link, a real past date, a title short enough to read - rather than whether
the event happened, which only re-reading the source can establish.
"""

from __future__ import annotations

import datetime as dt

import pytest

from scripts.seed_events import EVENTS, HISTORY_FROM, MAX_TITLE, _validate


def test_the_event_list_passes_its_own_validation():
    assert _validate() == []


def test_there_is_something_to_mark():
    assert len(EVENTS) >= 3


@pytest.mark.parametrize("e", EVENTS, ids=lambda e: e["title"][:40])
def test_dates_are_real_past_days(e):
    when = dt.date.fromisoformat(e["happened_at"])
    assert when <= dt.date.today(), e["title"]
    assert when >= dt.date(2015, 1, 1), e["title"]


@pytest.mark.parametrize("e", EVENTS, ids=lambda e: e["title"][:40])
def test_every_event_links_to_a_source(e):
    """Without a link the marker is an assertion the reader cannot check."""
    url = e["url"]
    assert url.startswith("https://")
    path = url.split("://", 1)[1]
    assert "/" in path and len(path.split("/", 1)[1].strip("/")) > 3, url


@pytest.mark.parametrize("e", EVENTS, ids=lambda e: e["title"][:40])
def test_titles_fit_the_list_under_the_chart(e):
    assert 0 < len(e["title"]) <= MAX_TITLE


def test_no_duplicate_events():
    titles = [e["title"] for e in EVENTS]
    assert len(titles) == len(set(titles))


def test_at_least_one_event_can_actually_render():
    """Every event older than the start of collection is silently dropped by
    the chart. A list made entirely of those would look seeded and show
    nothing, which is the failure this catches."""
    renderable = [
        e for e in EVENTS if dt.date.fromisoformat(e["happened_at"]) >= HISTORY_FROM
    ]
    assert renderable, (
        f"no event falls on or after {HISTORY_FROM}, so none can be drawn; "
        f"add a recent one or correct HISTORY_FROM"
    )


def test_history_from_matches_the_database(request):
    """HISTORY_FROM is a hand-maintained constant used only to tell the
    operator which entries are dormant. If collection actually began on a
    different day, that message is misleading."""
    psycopg = pytest.importorskip("psycopg")  # noqa: F841
    from common.db import conn

    try:
        with conn() as c:
            row = c.execute("select min(created_at) as first from posts").fetchone()
    except Exception:  # noqa: BLE001
        pytest.skip("no database reachable")
    if not row or not row["first"]:
        pytest.skip("no posts collected yet")
    assert row["first"].date() == HISTORY_FROM, (
        f"collection actually begins {row['first'].date()}, "
        f"but HISTORY_FROM says {HISTORY_FROM}"
    )
