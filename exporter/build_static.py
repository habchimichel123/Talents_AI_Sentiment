"""Renders every API response to a static JSON file tree.

Why this exists
---------------
The dashboard's API is read-only aggregates over `hourly_mood`, which changes
once an hour, and the handlers already cache for 300s. That is a CDN's job, not
a server's. Rendering the responses to files after each pipeline run means:

  - no always-on web service, so no cold start on a free tier (a sleeping
    container greets its first visitor with ~50s of blank page);
  - no database reachable from the public internet;
  - the dashboard keeps serving the last good snapshot even if a pipeline run
    or the database falls over.

The handlers in `api.main` are imported and CALLED, not reimplemented, so the
static files and the live API can never drift apart in their SQL or their
response shape. `api/main.py` stays deployable unchanged for anyone who wants
a live API instead.

Snapshot semantics
------------------
The handlers' SQL is written against `now()` ("the trailing 24 hours"), so each
file is a snapshot taken at export time, not a pure function of the data. That
is why the manifest records `generated_at`: the UI shows it, and a stale
dashboard is then visibly stale rather than quietly wrong.

Output layout
-------------
    <out>/api/meta/index.json
    <out>/api/mood/now/hours-24_track-all.json
    <out>/api/manifest.json

`static_key()` below defines that naming, and `web/src/api.js` reimplements it
in JavaScript. The two MUST agree; `tests/test_static_keys.py` pins the
format with golden values. A combination that is not exported 404s, so adding
a parameter to a UI call means adding it to SPECS here.
"""

from __future__ import annotations

import argparse
import datetime as dt
import itertools
import json
import logging
import shutil
import sys
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi.encoders import jsonable_encoder

from api import main as api
from classifier.rubric import RUBRIC_VERSION
from common.config import SOURCES, TOPICS, TRACKS

log = logging.getLogger("exporter")

# The dimension values the UI can ask for. "all" is a real stored rollup in
# hourly_mood, not a computed sum, so it is a legitimate value here.
TRACK_OPTS = ("all", *TRACKS)
SOURCE_OPTS = ("all", *SOURCES)


def grid(**axes: Iterable[Any]) -> list[dict[str, Any]]:
    """Cartesian product of named parameter axes, as a list of kwargs dicts."""
    keys = list(axes)
    return [
        dict(zip(keys, combo, strict=True))
        for combo in itertools.product(*(list(axes[k]) for k in keys))
    ]


@dataclass(frozen=True)
class Spec:
    """One endpoint and every parameter combination to export for it."""

    path: str
    handler: Callable[..., dict]
    params: list[dict[str, Any]]


# Which combinations get rendered.
#
# This is deliberately a hand-written list rather than the full cartesian
# product of every parameter: `mood_series` alone would be 240 files across
# topic x days x bucket, most of which nothing draws. Each entry below is a
# call some panel actually makes, plus the one dimension that panel's controls
# can vary. Adding a control to the UI means adding its values here.
def _specs() -> list[Spec]:
    return [
        Spec("/api/meta", api.meta, [{}]),
        # Panel 1 headline, and the per-source/per-track selectors.
        Spec(
            "/api/mood/now",
            api.mood_now,
            grid(track=TRACK_OPTS, source=SOURCE_OPTS, hours=[24, 168]),
        ),
        # Panel 2 time series: 30 days by day is the default view; 7 days by
        # hour is the "recent detail" zoom; per-topic is the topic drill-down.
        Spec(
            "/api/mood/series",
            api.mood_series,
            grid(track=TRACK_OPTS, source=SOURCE_OPTS, topic=["all"], days=[30], bucket=["day"])
            + grid(track=TRACK_OPTS, source=["all"], topic=["all"], days=[7], bucket=["hour"])
            # Real topics only: topic="all" is already covered by the first
            # grid above, and exporting it twice would query for it twice.
            + grid(track=["all"], source=["all"], topic=list(TOPICS), days=[30], bucket=["day"]),
        ),
        Spec(
            "/api/mood/by-topic",
            api.mood_by_topic,
            grid(track=TRACK_OPTS, source=SOURCE_OPTS, hours=[168]),
        ),
        Spec(
            "/api/stance/series",
            api.stance_series,
            grid(track=TRACK_OPTS, source=SOURCE_OPTS, days=[30], bucket=["day"]),
        ),
        Spec("/api/tracks", api.tracks, grid(hours=[168])),
        Spec("/api/sources", api.sources, grid(track=TRACK_OPTS, hours=[168])),
        Spec(
            "/api/words",
            api.words,
            grid(track=TRACK_OPTS, source=SOURCE_OPTS, days=[7]),
        ),
        Spec("/api/reality-check", api.reality_check, [{}]),
        Spec("/api/events", api.events, grid(days=[90])),
        Spec("/api/attention", api.attention, grid(days=[30])),
    ]


def static_key(path: str, params: dict[str, Any]) -> str:
    """Relative file path for one (endpoint, params) pair.

    Parameters are sorted by name so the key does not depend on call order,
    joined as `name-value` with `_`. No parameters gives `index`.

        /api/mood/now + {track: "ai", hours: 24}
            -> "api/mood/now/hours-24_track-ai.json"

    Only `-` and `_` are used as separators, so nothing needs URL-encoding and
    the paths are the same on Windows and Linux checkouts. Values come from our
    own frozen taxonomy and small integers, never from user input.

    web/src/api.js MUST produce the identical string. See the module docstring.
    """
    name = "_".join(f"{k}-{params[k]}" for k in sorted(params)) if params else "index"
    return f"{path.lstrip('/')}/{name}.json"


def _render(specs: list[Spec]) -> dict[str, Any]:
    """Call every handler and collect the payloads, keyed by output path.

    Everything is rendered before anything is written: a half-exported tree
    deployed to the CDN would show some panels from the new snapshot and some
    from the old, which is worse than showing the previous snapshot whole.
    """
    out: dict[str, Any] = {}
    for spec in specs:
        for params in spec.params:
            key = static_key(spec.path, params)
            try:
                out[key] = jsonable_encoder(spec.handler(**params))
            except Exception as exc:
                raise RuntimeError(
                    f"{spec.path} failed for {params or '{}'}: {type(exc).__name__}: {exc}"
                ) from exc
        log.info("rendered %-22s %3d file(s)", spec.path, len(spec.params))
    return out


def export(out_dir: Path, clean: bool = True) -> dict[str, Any]:
    """Render every endpoint and write the JSON tree under `out_dir`."""
    specs = _specs()
    payloads = _render(specs)

    generated_at = dt.datetime.now(dt.UTC).isoformat()
    manifest = {
        "generated_at": generated_at,
        "rubric_version": RUBRIC_VERSION,
        "endpoints": sorted({s.path for s in specs}),
        "files": sorted(payloads),
    }
    payloads["api/manifest.json"] = manifest

    api_root = out_dir / "api"
    if clean and api_root.exists():
        # Removing the old tree stops a combination dropped from SPECS from
        # lingering on the CDN as a stale file that still answers 200.
        shutil.rmtree(api_root)

    for key, payload in payloads.items():
        dest = out_dir / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        # separators: no gratuitous whitespace, since every byte is served.
        dest.write_text(
            json.dumps(payload, separators=(",", ":"), ensure_ascii=False),
            encoding="utf-8",
        )

    total_bytes = sum((out_dir / k).stat().st_size for k in payloads)
    return {
        "out_dir": str(out_dir),
        "files": len(payloads),
        "bytes": total_bytes,
        "generated_at": generated_at,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("web/public"),
        help="Directory to write `api/` into. Vite copies web/public into dist "
        "verbatim, so the default lands the tree at /api/... on the deployed "
        "site with no extra upload step.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Call every handler and report, but write nothing. Verifies the "
        "database and the whole SPECS grid without touching the output.",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    if args.dry_run:
        payloads = _render(_specs())
        sizes = {
            k: len(json.dumps(v, separators=(",", ":"), ensure_ascii=False))
            for k, v in payloads.items()
        }
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "files": len(sizes),
                    "bytes": sum(sizes.values()),
                    "largest": sorted(sizes.items(), key=lambda kv: -kv[1])[:5],
                },
                indent=2,
            )
        )
        return 0

    print(json.dumps(export(args.out), indent=2))
    return 0


def iter_keys() -> Iterator[str]:
    """Every output path, without touching the database. For tests."""
    for spec in _specs():
        for params in spec.params:
            yield static_key(spec.path, params)


if __name__ == "__main__":
    sys.exit(main())
