"""Event markers for the mood-over-time chart.

Hand-entered, like the survey figures, and for the same reason: there is no
feed of "things that moved the AI conversation" to collect, and a wrong one
is worse than none. A marker is an implicit claim that the line moved
*because of this*, placed on a specific day. Put it on the wrong day and the
chart invents a causal story.

Rules for anything added here:

  1. The date must be the date the event HAPPENED, printed on a page that
     says so. Not a date inferred from a URL slug, not derived from "on
     Monday" plus a publication timestamp, and not the date a roundup
     mentioned it. If only the publication date is confirmable, either use
     a source that prints the event date or leave the event out.
  2. Prefer the primary source - the company's own announcement, the
     regulator's own notice - over coverage of it.
  3. Plausibly visible to people who do not follow AI closely. A niche
     research post is a real event but not one that moves public mood, and
     seven markers in a week is noise rather than context.
  4. `title` is short enough to read in a list under a 92px chart.

Times are midnight UTC: the sources give a day, not a time, and inventing an
hour would imply precision that is not there. The chart buckets by day, so
nothing is lost.

Verified 2026-12-02 by reading each linked page.

    python -m scripts.seed_events           # replace the table
    python -m scripts.seed_events --dry-run # print, change nothing

NOTE ON WHAT RENDERS. A marker only appears if it falls inside the plotted
series, and collection began 2026-11-26. Anything earlier is dropped by
snapEventsToBuckets rather than clamped onto the first bucket, which is
deliberate - a launch from before we were collecting must not appear to sit
on our first day of data. Earlier entries are kept here anyway, so they are
already correct if history is ever backfilled.

DELIBERATELY EXCLUDED, so nobody re-adds them without new evidence:
  - AWS's "Ergo" open-weight model. Announced at re:Invent and covered on
    2026-12-01, but no source read states the day of the announcement. The
    one dated photo caption on that page is from 2025.
  - Anthropic's post-quantum cryptography finding. Coverage says "on
    Monday" and was published Tue 2026-12-01, which implies 2026-11-30 by
    arithmetic rather than by anything printed. Rule 1.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys

from common.db import close_pool, conn

# Collection started here. Markers before this cannot render; see the note
# above. Kept as a constant so the dry run can say which entries are dormant.
HISTORY_FROM = dt.date(2026, 11, 26)

EVENTS: list[dict] = [
    {
        "happened_at": "2026-11-09",
        "title": "Anthropic releases Claude Fable 5.2 and Mythos 5.2",
        "url": "https://www.anthropic.com/claude-fable-and-mythos-5-2",
    },
    {
        "happened_at": "2026-11-20",
        "title": "Anthropic closes its initial public offering",
        "url": "https://www.anthropic.com/news/ipo-close",
    },
    {
        "happened_at": "2026-11-23",
        "title": "OpenAI and Cisco introduce Shirudo",
        "url": "https://openai.com/index/introducing-shirudo/",
    },
    {
        "happened_at": "2026-11-24",
        "title": "OpenAI says GPT-6 shows intrinsic protein-design ability",
        "url": "https://openai.com/index/gpt-6-models-demonstrate-intrinsic-protein-design-capabilities/",
    },
    {
        "happened_at": "2026-11-30",
        "title": "OpenAI publishes 'People must remain in control of the future'",
        "url": "https://openai.com/index/people-must-remain-in-control-of-the-future/",
    },
    {
        "happened_at": "2026-12-01",
        "title": "Nvidia announces Nemotron 4 open-weight models",
        "url": "https://www.cnbc.com/2026/12/01/nvidia-nemotron-4-open-models.html",
    },
    {
        "happened_at": "2026-12-01",
        "title": "OpenAI and AWS expand their partnership at re:Invent",
        "url": "https://openai.com/index/openai-aws-reinvent-2026/",
    },
]

MAX_TITLE = 70


def _validate() -> list[str]:
    problems = []
    seen = set()
    today = dt.date.today()
    for i, e in enumerate(EVENTS):
        where = f"EVENTS[{i}] {e.get('title', '?')[:40]}"
        try:
            when = dt.date.fromisoformat(e["happened_at"])
        except (ValueError, KeyError):
            problems.append(f"{where}: happened_at must be YYYY-MM-DD")
            continue
        if when > today:
            problems.append(f"{where}: {when} is in the future")
        if not str(e.get("url", "")).startswith("https://"):
            problems.append(f"{where}: url must be an https link to the source")
        if len(e["title"]) > MAX_TITLE:
            problems.append(
                f"{where}: title is {len(e['title'])} chars, over {MAX_TITLE} - "
                f"it has to be readable in the list under the chart"
            )
        if e["title"] in seen:
            problems.append(f"{where}: duplicate title")
        seen.add(e["title"])
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="print, change nothing")
    args = ap.parse_args(argv)

    problems = _validate()
    if problems:
        for p in problems:
            print(f"INVALID  {p}", file=sys.stderr)
        return 1

    dormant = 0
    for e in sorted(EVENTS, key=lambda x: x["happened_at"]):
        when = dt.date.fromisoformat(e["happened_at"])
        flag = ""
        if when < HISTORY_FROM:
            flag = "  (before history begins; will not render yet)"
            dormant += 1
        print(f"  {e['happened_at']}  {e['title']}{flag}")
    print(f"\n{len(EVENTS)} event(s), {len(EVENTS) - dormant} inside the plotted series")

    if args.dry_run:
        print("--dry-run: nothing written")
        return 0

    try:
        with conn() as c:
            before = c.execute("select count(*) as n from events").fetchone()["n"]
            # Full replace: this file is the source of truth for the markers.
            c.execute("delete from events")
            for e in EVENTS:
                c.execute(
                    "insert into events (happened_at, title, url) values (%s, %s, %s)",
                    # Midnight UTC; the sources give a day, not a time.
                    (f"{e['happened_at']}T00:00:00+00:00", e["title"], e["url"]),
                )
            after = c.execute("select count(*) as n from events").fetchone()["n"]
        print(f"events: {before} -> {after}")
    finally:
        close_pool()
    return 0


if __name__ == "__main__":
    sys.exit(main())
