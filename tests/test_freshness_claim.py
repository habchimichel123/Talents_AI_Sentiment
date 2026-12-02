"""The page must not promise an update rate the pipeline does not deliver.

This is a regression test for a real drift. Three places each carried their
own idea of how often the data refreshes, written at different times:

  - the line under the title said "Updated hourly"
  - /api/health flagged anything older than 3 hours as stale
  - the live strip called anything over 75 minutes late

and the pipeline actually refreshed about once a day, because GitHub drops
best-effort scheduled runs under load. Measured 2026-12-02: two scheduled
runs in 46 hours. So the claim was false, the health flag was permanently
true, and the freshness dot was permanently red - and because each number
was written separately, nothing reconciled them.

They all derive from EXPECTED_UPDATE_HOURS now. These tests fail if a future
edit reintroduces a second source of truth.
"""

from __future__ import annotations

import pathlib
import re

import pytest

from common.config import EXPECTED_UPDATE_HOURS

SRC = pathlib.Path(__file__).resolve().parent.parent


def test_the_cadence_is_a_plausible_number_of_hours():
    assert isinstance(EXPECTED_UPDATE_HOURS, int)
    assert 1 <= EXPECTED_UPDATE_HOURS <= 24 * 7


def test_meta_publishes_the_cadence():
    """The frontend words its claim from this, so it has to be served."""
    pytest.importorskip("psycopg")
    from common.db import conn

    try:
        with conn() as c:
            c.execute("select 1")
    except Exception:  # noqa: BLE001
        pytest.skip("no database reachable")
    from api.main import meta

    assert meta()["expected_update_hours"] == EXPECTED_UPDATE_HOURS


def test_health_derives_its_staleness_threshold():
    """A hardcoded hour count here is how the flag became permanently true."""
    source = (SRC / "api" / "main.py").read_text(encoding="utf-8")
    marker = '"stale": age_hours is None or age_hours > EXPECTED_UPDATE_HOURS'
    assert marker in source, "health staleness must derive from the constant"


@pytest.mark.parametrize(
    "claim",
    ["Updated hourly", "updated hourly", "refreshes hourly", "every hour"],
)
def test_the_page_makes_no_hourly_promise(claim):
    """The user-visible copy. Not the comments or the table name: the claim
    the reader sees."""
    app = (SRC / "web" / "src" / "App.jsx").read_text(encoding="utf-8")
    # Strip comments properly. A line filter is not enough: a JSX comment
    # block spans several lines and its middle lines carry no marker, so the
    # old claim survived inside the very comment explaining why it was wrong.
    visible = re.sub(r"\{/\*.*?\*/\}", "", app, flags=re.S)
    visible = re.sub(r"/\*.*?\*/", "", visible, flags=re.S)
    visible = re.sub(r"^\s*//.*$", "", visible, flags=re.M)
    assert claim not in visible


def test_the_frontend_does_not_hardcode_a_different_cadence():
    """live.js has a fallback, which must match the server's value - if they
    drift, the strip is wrong for everyone whose meta request is slow."""
    live = (SRC / "web" / "src" / "live.js").read_text(encoding="utf-8")
    assert f"DEFAULT_EXPECTED_HOURS = {EXPECTED_UPDATE_HOURS}" in live
