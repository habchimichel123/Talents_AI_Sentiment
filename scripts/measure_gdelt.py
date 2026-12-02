"""Measure GDELT's usable yield, before deciding whether to enable it.

Why this exists as its own script: the question "is this source worth a share
of the budget?" is not answered by "does the API respond". Lobsters and Stack
Exchange both responded perfectly and turned out to produce two to five
usable posts a MONTH, far below the 30-post slice minimum, which would have
left permanently empty rows on the platform panel while quietly taking budget
from the sources that do produce. GDELT returns plenty of articles; what is
unknown is how many survive the keyword gate.

It writes nothing to the database. It is read-only on purpose, so it can be
run against production from CI without consequences.

Run it from a clean IP - GDELT rate-limits hard, and a development machine
that has been probing the API will be in a penalty box for a while. The
`measure-gdelt` workflow does this.

    python -m scripts.measure_gdelt
"""

from __future__ import annotations

import argparse
import sys
import time

import httpx

from collectors.gdelt import API, QUERIES, THROTTLE_SECONDS, _decode
from common.config import settings
from common.keywords import match_track

# What the source needs to clear to be worth including. min_slice_posts is 30
# per slice; a source that cannot reach that in a week is decoration.
USEFUL_PER_HOUR = 5

# GDELT's own ceiling, and the reason this does not reuse the collector's
# setting. A first run asked for 75 records over a 24h window and got back
# exactly 75 - the cap, not the volume - so the per-hour figure was a lower
# bound on a truncated sample and the verdict drawn from it meant nothing.
# Ask for the maximum, and say so loudly if the answer still comes back at
# the cap.
MAX_RECORDS = 250


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--timespan", default="3h", help="GDELT timespan, e.g. 3h, 12h, 1d")
    args = ap.parse_args(argv)

    st = settings()
    hours = int(args.timespan.rstrip("hd")) * (24 if args.timespan.endswith("d") else 1)
    total = 0
    per_query_counts: list[int] = []
    passed: list[str] = []
    rejected: list[str] = []
    seen_urls: set[str] = set()

    with httpx.Client(timeout=30.0, headers={"User-Agent": st.user_agent}) as client:
        for i, query in enumerate(QUERIES):
            if i:
                time.sleep(THROTTLE_SECONDS)
            resp = client.get(
                API,
                params={
                    "query": query,
                    "mode": "artlist",
                    "maxrecords": MAX_RECORDS,
                    "format": "json",
                    "timespan": args.timespan,
                    "sort": "datedesc",
                },
            )
            if resp.status_code == 429:
                print(f"query {i}: HTTP 429 - still rate limited, result incomplete")
                continue
            try:
                payload = _decode(resp.text)
            except Exception as exc:  # noqa: BLE001 - this is a diagnostic
                print(f"query {i}: {type(exc).__name__}: {exc}")
                continue
            articles = payload.get("articles") or []
            per_query_counts.append(len(articles))
            print(f"query {i}: {len(articles)} articles returned")
            for article in articles:
                url = article.get("url")
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)
                total += 1
                title = (article.get("title") or "").strip()
                (passed if match_track(title) else rejected).append(title)

    if not total:
        print("\nNo articles retrieved. Cannot conclude anything - rerun later.")
        return 1

    rate = len(passed) / total
    per_hour = len(passed) / max(1, hours)
    truncated = any(c >= MAX_RECORDS for c in per_query_counts)
    print(f"\nwindow          {args.timespan} ({hours}h)")
    print(f"articles        {total} unique")
    print(f"pass gate       {len(passed)} ({rate:.0%})")
    print(f"usable per hour {per_hour:.1f}")
    print(f"\nSample ACCEPTED ({min(6, len(passed))} of {len(passed)}):")
    for t in passed[:6]:
        print(f"  + {t[:96]}")
    print(f"\nSample REJECTED ({min(6, len(rejected))} of {len(rejected)}):")
    for t in rejected[:6]:
        print(f"  - {t[:96]}")

    if truncated:
        print()
        print(f"INCONCLUSIVE: a query returned the full {MAX_RECORDS}-record cap,")
        print("so this is a LOWER BOUND, not the volume. Rerun with a shorter")
        print("--timespan (try 1h) so the cap does not bind.")
        print(f"It does establish that {rate:.0%} of headlines pass the gate.")
        return 2

    verdict = "WORTH ENABLING" if per_hour >= USEFUL_PER_HOUR else "NOT WORTH ENABLING"
    print(f"\n{verdict}: {per_hour:.1f} usable posts/hour vs a {USEFUL_PER_HOUR}/hour bar.")
    if per_hour < USEFUL_PER_HOUR:
        print(
            "A source below the bar cannot reach the 30-post slice minimum and "
            "would take budget from sources that can."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
