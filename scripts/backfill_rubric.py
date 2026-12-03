"""Classify the stored backlog under the CURRENT rubric version.

Why this exists: bumping RUBRIC_VERSION does not invalidate old data, it
orphans it. Every query filters on the current version, so the dashboard goes
empty the moment the version moves and refills only as new posts arrive -
days of a blank site for a change that took a minute.

Re-classifying the stored text fixes that, and the window to do it is
limited: `text_purged` rows can never be classified again, and the purge runs
on a 30-day retention. A rubric change made late enough simply cannot carry
its history across.

Purely additive - old rows keep their old version - so running this cannot
lose anything. It costs money, so it does nothing without --spend, and it
stops at the monthly cap.

    python -m scripts.backfill_rubric              # estimate only, $0
    python -m scripts.backfill_rubric --spend      # classify the backlog
"""

from __future__ import annotations

import argparse
import sys
from decimal import Decimal

from classifier import cost
from classifier import runner as classifier
from classifier.rubric import RUBRIC_VERSION
from common.config import settings
from common.db import close_pool, conn

# A run classifies at most `max_posts_per_source_per_hour` per source, so a
# backlog of thousands needs many passes. Bounded so a mistake cannot loop
# forever against a paid API.
MAX_PASSES = 200


def pending() -> int:
    with conn() as c:
        row = c.execute(
            """
            select count(*) as n
            from posts p
            where p.text is not null and p.text <> '' and not p.text_purged
              and not exists (
                select 1 from classifications c
                where c.post_id = p.id and c.rubric_version = %s
              )
            """,
            (RUBRIC_VERSION,),
        ).fetchone()
    return int(row["n"]) if row else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--spend", action="store_true", help="actually classify")
    ap.add_argument(
        "--max-usd",
        type=str,
        default="",
        help="stop once this much has been spent in this run (default: the cap)",
    )
    args = ap.parse_args(argv)

    st = settings()
    try:
        todo = pending()
        estimate = cost.estimate_batch_usd(st.classifier_model, todo)
        spent_before = cost.month_to_date()
        cap = st.monthly_usd_cap
        ceiling = Decimal(args.max_usd) if args.max_usd else cap - spent_before

        print(f"rubric        {RUBRIC_VERSION}")
        print(f"backlog       {todo:,} posts with text and no label at this version")
        print(f"estimate      ${estimate}")
        print(f"month to date ${spent_before:.4f} of ${cap} cap")
        print(f"this run caps at ${ceiling:.4f}")

        if not todo:
            print("\nnothing to do.")
            return 0
        if not args.spend:
            print("\nDRY RUN - no API call made, $0 spent.")
            print("Re-run with --spend to classify for real.")
            return 0
        if estimate > ceiling:
            print(
                "\nNOTE: the estimate exceeds this run's ceiling. It will "
                "classify what fits and stop; rerun to continue."
            )

        done = 0
        for i in range(MAX_PASSES):
            spent_now = cost.month_to_date() - spent_before
            if spent_now >= ceiling:
                print(f"stopping: ${spent_now:.4f} spent this run")
                break
            result = classifier.run()
            n = int(result.get("classified") or 0)
            done += n
            if result.get("capped"):
                print(f"stopping: monthly cap reached ({result.get('detail')})")
                break
            if n == 0:
                # Nothing pending, or every batch failed. Either way, looping
                # again would only repeat it.
                break
            left = pending()
            print(f"  pass {i + 1}: classified {n}, {left:,} left")
            if left == 0:
                break

        spent = cost.month_to_date() - spent_before
        print(f"\nclassified {done:,} post(s) for ${spent:.4f}")
        print(f"remaining backlog: {pending():,}")
        print("\nRun the aggregator next, or the series will still be empty:")
        print("    python -m scripts.run_pipeline --only aggregate")
    finally:
        close_pool()
    return 0


if __name__ == "__main__":
    sys.exit(main())
