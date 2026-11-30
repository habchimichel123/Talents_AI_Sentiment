"""Pins the static-export file naming.

The key format is implemented twice - `static_key()` in
exporter/build_static.py and `staticUrl()` in web/src/api.js - because the
generator is Python and the consumer is a browser. Nothing at runtime checks
that they agree: a mismatch is a 404 on the CDN, which looks like missing data
rather than a naming bug, and only in production.

So these are golden-value tests. If one fails because you changed the format
deliberately, change web/src/api.js in the same commit.

No database is needed: the SPECS grid and the key function are both pure.
"""

from __future__ import annotations

import pytest

from exporter.build_static import grid, iter_keys, static_key


def test_no_params_is_index():
    assert static_key("/api/meta", {}) == "api/meta/index.json"


def test_params_are_sorted_by_name_not_call_order():
    """The JS side sorts too. If either stops sorting, the same logical call
    produces two different filenames depending on how it was written."""
    a = static_key("/api/mood/now", {"track": "ai", "hours": 24})
    b = static_key("/api/mood/now", {"hours": 24, "track": "ai"})
    assert a == b == "api/mood/now/hours-24_track-ai.json"


def test_golden_keys():
    """Exact strings the deployed frontend will request."""
    assert (
        static_key("/api/mood/series", {"track": "all", "source": "all", "topic": "all",
                                        "days": 30, "bucket": "day"})
        == "api/mood/series/bucket-day_days-30_source-all_topic-all_track-all.json"
    )
    assert static_key("/api/events", {"days": 90}) == "api/events/days-90.json"
    assert (
        static_key("/api/sources", {"track": "si", "hours": 168})
        == "api/sources/hours-168_track-si.json"
    )


def test_leading_slash_is_stripped_so_paths_stay_relative():
    """An absolute key would write outside the output directory."""
    key = static_key("/api/meta", {})
    assert not key.startswith("/")


def test_keys_contain_only_safe_characters():
    """Only `-` `_` `/` `.` and alphanumerics, so no URL-encoding is needed and
    the tree checks out identically on Windows and Linux."""
    for key in iter_keys():
        assert all(ch.isalnum() or ch in "-_/." for ch in key), key


def test_every_key_is_unique():
    """Two SPECS entries colliding would silently overwrite one another, and
    one panel would quietly render another panel's numbers."""
    keys = list(iter_keys())
    duplicates = {k for k in keys if keys.count(k) > 1}
    assert not duplicates, f"duplicate output paths: {sorted(duplicates)}"


def test_the_default_panel_combinations_are_exported():
    """Pins the four combinations the default dashboard view needs.

    This does NOT verify the frontend. An earlier version of this test claimed
    to, with this same hand-written list, and passed while production served a
    blank page: App.jsx omitted `source` entirely, so it requested
    `hours-24_track-all.json` while the exporter wrote
    `hours-24_source-all_track-all.json`. A list written from memory confirms
    whatever its author assumed.

    `web/check-static-keys.mjs` is the real check: it parses the call sites out
    of App.jsx and refuses to pass if that parse comes back empty. This test
    only guards the SPECS grid against losing these combinations.
    """
    keys = set(iter_keys())
    required = [
        static_key("/api/meta", {}),
        static_key("/api/mood/now", {"track": "all", "source": "all", "hours": 24}),
        static_key("/api/mood/series", {"track": "all", "source": "all", "topic": "all",
                                        "days": 30, "bucket": "day"}),
        static_key("/api/mood/by-topic", {"track": "all", "source": "all", "hours": 168}),
    ]
    missing = [k for k in required if k not in keys]
    assert not missing, f"frontend calls these but they are not exported: {missing}"


def test_track_selector_is_exported_for_every_track():
    """App.jsx lets the reader switch track, so every track must exist for the
    calls that take one."""
    keys = set(iter_keys())
    for track in ("all", "ai", "si"):
        assert static_key("/api/mood/now", {"track": track, "source": "all", "hours": 24}) in keys
        assert (
            static_key("/api/mood/series", {"track": track, "source": "all", "topic": "all",
                                            "days": 30, "bucket": "day"})
            in keys
        )


def test_manifest_is_not_in_the_spec_keys():
    """api/manifest.json is added by export(), not generated from SPECS. If it
    appeared here too it would be written twice."""
    assert "api/manifest.json" not in set(iter_keys())


def test_grid_is_a_full_cartesian_product():
    out = grid(track=["a", "b"], hours=[1, 2, 3])
    assert len(out) == 6
    assert {"track": "a", "hours": 1} in out
    assert {"track": "b", "hours": 3} in out


def test_grid_of_one_axis_value_is_one_row():
    assert grid(days=[90]) == [{"days": 90}]


@pytest.mark.parametrize("path", ["/api/meta", "/api/mood/now", "/api/words"])
def test_keys_live_under_the_api_prefix(path):
    """Vite copies web/public verbatim, so the `api/` prefix is what puts these
    at /api/... on the deployed site."""
    assert static_key(path, {}).startswith("api/")
