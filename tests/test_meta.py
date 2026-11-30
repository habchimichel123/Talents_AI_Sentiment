"""`/api/meta` invariants, especially the series-comparability boundary.

`comparable_from` exists because adding a data source silently changes what
the `source='all'` series measures. Hours before a new platform arrived blend
fewer platforms, so the line steps for a reason that has nothing to do with
mood. Getting this value wrong is worse than not having it: the dashboard
would draw a boundary in the wrong place and look authoritative about it.

Written as invariants over whatever data the database holds rather than
against a fixture, so they stay true as sources are added.
"""

from __future__ import annotations

import datetime as dt

import pytest

from common.config import SOURCES
from common.db import conn

pytest.importorskip("psycopg")


def _db_available() -> bool:
    try:
        with conn() as c:
            c.execute("select 1")
        return True
    except Exception:  # noqa: BLE001
        return False


if not _db_available():
    pytest.skip(
        "no database reachable; run `docker compose up -d`", allow_module_level=True
    )

from api.main import _iso, meta  # noqa: E402 - must follow the skip guard


@pytest.fixture(scope="module")
def m():
    return meta()


def test_iso_tolerates_none():
    """A source with no rows has no first post. Without this guard the whole
    endpoint 500s over one missing timestamp."""
    assert _iso(None) is None
    assert _iso(dt.datetime(2026, 1, 2, 3, 4, tzinfo=dt.UTC)).startswith("2026-01-02")


def test_comparable_from_is_the_latest_source_start_not_the_earliest(m):
    """The blend is only comparable once the LAST source to arrive is present.
    Using min() here would claim comparability across hours where a platform
    was missing - the exact error this field exists to prevent."""
    starts = [
        s["first_seen"] for s in m["sources_status"] if s["post_count"] and s["first_seen"]
    ]
    if not starts:
        pytest.skip("no source has data yet")
    assert m["comparable_from"] == max(starts)
    # Guard against the off-by-one that would make this field a lie.
    if len(set(starts)) > 1:
        assert m["comparable_from"] != min(starts)


def test_sources_with_no_data_are_named(m):
    """A declared-but-empty source is absent from the series, not zero in it.
    A legend listing it without saying so implies coverage that is not there."""
    for source in m["sources_without_data"]:
        assert source in SOURCES
        match = [s for s in m["sources_status"] if s["source"] == source]
        assert not match or match[0]["post_count"] == 0


def test_empty_sources_do_not_move_the_boundary(m):
    """Declaring a source before it collects anything must not invalidate the
    history that already exists - otherwise adding a collector blanks the
    dashboard until that collector's first successful run."""
    empty = set(m["sources_without_data"])
    contributing = [
        s for s in m["sources_status"] if s["post_count"] and s["source"] not in empty
    ]
    if not contributing:
        pytest.skip("no source has data yet")
    assert m["comparable_from"] is not None


def test_every_source_with_data_reports_a_first_seen(m):
    for s in m["sources_status"]:
        if s["post_count"]:
            assert s["first_seen"] is not None, s["source"]


def test_first_seen_is_not_after_last_success(m):
    """first_seen comes from posts, last_success from collector_runs. If these
    two ever invert, one of the queries is reading the wrong table."""
    for s in m["sources_status"]:
        if s["first_seen"] and s["last_success"]:
            assert s["first_seen"] <= s["last_success"], s["source"]


def test_taxonomy_sources_and_labels_agree(m):
    """A source without a label renders an unlabelled platform, and the skew
    disclaimer is the honesty requirement the brief is most insistent about."""
    for source in m["taxonomy"]["sources"]:
        assert m["source_labels"].get(source), f"{source} has no SOURCE_LABELS entry"


def test_post_counts_are_non_negative_integers(m):
    for s in m["sources_status"]:
        assert isinstance(s["post_count"], int)
        assert s["post_count"] >= 0
