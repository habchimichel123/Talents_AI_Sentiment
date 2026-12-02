"""The hourly pipeline: collect -> classify -> aggregate -> purge.

One process, because Render bills cron jobs per minute with a $1/month minimum
each, so three jobs cost three times as much as one that does three things.

    python -m scripts.run_pipeline              # everything
    python -m scripts.run_pipeline --only collect
    python -m scripts.run_pipeline --skip classify

Failure policy: a collector that fails must not stop the others, and must not
stop classification of what was already collected. Each stage is isolated, and
the exit code is non-zero only if every collector failed or a stage that should
always work (aggregate) broke - so the cron alerts on real breakage and stays
quiet when one platform's API is briefly down.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import sys
import traceback

from aggregator import build as aggregator
from classifier import cost
from classifier import runner as classifier
from collectors import (
    base,
    bluesky,
    hackernews,
    mastodon,
    reddit,
    wikipedia,
    youtube,
)
from common.config import settings
from common.db import close_pool

log = logging.getLogger("pipeline")

COLLECTORS = {
    "bluesky": bluesky,
    "hackernews": hackernews,
    "youtube": youtube,
    "reddit": reddit,
    "mastodon": mastodon,
    # gdelt is written, tested and verified against the live API, but is NOT
    # enabled: its keyword-gate yield is unmeasured, and an unmeasured source
    # under a shared budget takes posts away from the sources that do
    # produce. `scripts/measure_gdelt.py`, run from a clean IP by the
    # measure-gdelt workflow, settles it. Add the line back once it has.
}

STAGES = ("collect", "attention", "classify", "aggregate", "purge")

# No source may be squeezed below this, however many sources there are.
MIN_POSTS_PER_SOURCE = 15


def _per_source_limit(active: int) -> int:
    """How many posts each source may collect this run.

    The budget is GLOBAL and the sources divide it, because every collected
    post is eventually classified and classification is the only part of this
    that costs money. A per-source cap would mean each new source multiplies
    the bill - three sources at 100/hour already exceeded the monthly cap, and
    the governor's response is to stop classifying partway through the month,
    which freezes the dashboard rather than slowing it.

    The per-source ceiling still applies, so one source cannot take the whole
    budget when the others are down or disabled.
    """
    st = settings()
    if active <= 0:
        return 0
    share = st.max_posts_per_hour // active
    # A floor, so a low-volume source is not rounded out of existence as
    # sources are added; small sources cost little and dropping one silently
    # would be worse than slightly overrunning the budget.
    share = max(share, MIN_POSTS_PER_SOURCE)
    return min(share, st.max_posts_per_source_per_hour)


def stage_collect(hours_back: int) -> dict:
    """Run every collector. One failure does not stop the rest."""
    since = dt.datetime.now(dt.UTC) - dt.timedelta(hours=hours_back)
    results: dict[str, dict] = {}

    configured = [
        (name, module)
        for name, module in COLLECTORS.items()
        if not (hasattr(module, "configured") and not module.configured())
    ]
    limit = _per_source_limit(len(configured))
    log.info(
        "collecting from %d source(s), up to %d posts each (global budget %d/hour)",
        len(configured),
        limit,
        settings().max_posts_per_hour,
    )

    for name, module in COLLECTORS.items():
        # A collector may declare itself unconfigured (no credentials). Skip it
        # rather than record a failed run: a failure row would make /api/meta
        # report the source as broken every hour, and would make "every
        # collector failed" fire on a source we never intended to run.
        if hasattr(module, "configured") and not module.configured():
            log.info("%s: skipped, not configured", name)
            results[name] = {"ok": None, "skipped": "not configured"}
            continue

        started = dt.datetime.now(dt.UTC)
        try:
            posts = module.collect(since, limit)
            seen, new = base.save(posts)
            base.record_run(name, started_at=started, seen=seen, new=new, ok=True)
            results[name] = {"ok": True, "seen": seen, "new": new}
            log.info("%s: %d seen, %d new", name, seen, new)
        except Exception as exc:  # noqa: BLE001 - one source must not sink the run
            detail = f"{type(exc).__name__}: {exc}"
            log.error("%s collector failed: %s", name, detail)
            log.debug("%s", traceback.format_exc())
            base.record_run(name, started_at=started, seen=0, new=0, ok=False, detail=detail)
            results[name] = {"ok": False, "error": detail}

    return results


def stage_attention() -> dict:
    """Wikipedia pageviews.

    Its own stage rather than a collector, because it produces no posts: it
    is a daily count, costs no classifier spend, and writes to its own table.
    Putting it in COLLECTORS would have it share the post budget it does not
    consume.
    """
    return wikipedia.collect()


def stage_classify() -> dict:
    try:
        return classifier.run()
    except cost.BudgetExhausted as exc:
        log.warning("%s", exc)
        return {"classified": 0, "capped": True, "detail": str(exc)}


def stage_aggregate(hours_back: int) -> dict:
    return aggregator.build(hours_back=hours_back)


def stage_purge() -> dict:
    return {"text_purged": aggregator.purge_old_text()}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=STAGES, action="append", default=None)
    ap.add_argument("--skip", choices=STAGES, action="append", default=[])
    ap.add_argument(
        "--collect-hours",
        type=int,
        default=3,
        help="how far back collectors look; >1h so a late-arriving post is not missed",
    )
    ap.add_argument(
        "--aggregate-hours",
        type=int,
        default=48,
        help="window rebuilt in hourly_mood; posts can belong to an earlier hour",
    )
    args = ap.parse_args(argv)

    wanted = set(args.only or STAGES) - set(args.skip)
    report: dict = {"started_at": dt.datetime.now(dt.UTC).isoformat(), "stages": {}}
    exit_code = 0

    try:
        if "collect" in wanted:
            collected = stage_collect(args.collect_hours)
            report["stages"]["collect"] = collected
            attempted = {k: v for k, v in collected.items() if not v.get("skipped")}
            if not attempted:
                log.error("no collector is configured; nothing was collected")
                exit_code = 1
            elif not any(r.get("ok") for r in attempted.values()):
                log.error("every configured collector failed")
                exit_code = 1

        # Before classify, so a failure here still leaves time for the rest;
        # after collect, because it shares nothing with it.
        if "attention" in wanted:
            try:
                report["stages"]["attention"] = stage_attention()
            except Exception as exc:  # noqa: BLE001
                log.error("attention stage failed: %s", exc)
                log.debug("%s", traceback.format_exc())
                report["stages"]["attention"] = {"error": str(exc)}
                # Not fatal: an attention outage must not stop the mood
                # pipeline, which is the point of the dashboard.

        if "classify" in wanted:
            try:
                report["stages"]["classify"] = stage_classify()
            except Exception as exc:  # noqa: BLE001
                log.error("classify stage failed: %s", exc)
                log.debug("%s", traceback.format_exc())
                report["stages"]["classify"] = {"error": str(exc)}
                exit_code = 1

        # Aggregate even if classification failed: previously classified posts
        # may still belong to hours that need rebuilding.
        if "aggregate" in wanted:
            try:
                report["stages"]["aggregate"] = stage_aggregate(args.aggregate_hours)
            except Exception as exc:  # noqa: BLE001
                log.error("aggregate stage failed: %s", exc)
                log.debug("%s", traceback.format_exc())
                report["stages"]["aggregate"] = {"error": str(exc)}
                exit_code = 1

        if "purge" in wanted:
            try:
                report["stages"]["purge"] = stage_purge()
            except Exception as exc:  # noqa: BLE001
                log.error("purge stage failed: %s", exc)
                report["stages"]["purge"] = {"error": str(exc)}

        try:
            report["spend"] = cost.spend_summary()
        except Exception as exc:  # noqa: BLE001 - a summary must not fail the run
            report["spend"] = {"error": f"{type(exc).__name__}: {exc}"}
    finally:
        report["finished_at"] = dt.datetime.now(dt.UTC).isoformat()
        print(json.dumps(report, indent=2, default=str))
        close_pool()

    return exit_code


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    sys.exit(main())
