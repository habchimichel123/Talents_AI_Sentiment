"""Published survey figures for the reality-check panel.

These are entered by hand, on purpose. The brief asks for them because the
dashboard measures people who post publicly, which is not the public, and the
only honest corrective is a figure from someone who sampled properly.

Rules for anything added here, all of which exist because a wrong number on
this panel is worse than an empty panel:

  1. The figure must appear as TEXT on the linked page. Not inferred from a
     chart image, not remembered, not carried over from a previous year's
     edition of the same tracker.
  2. `question` must name the population first. "32-country average" and
     "US adults" are not interchangeable, and the panel has no other column
     to carry that distinction.
  3. `question` should paraphrase the pollster's own wording closely. Where
     the paraphrase loses something, the note in the dict says so.
  4. `url` must point at the page the figure was read from, so a reader can
     check it. Not the pollster's homepage.
  5. `published_at` is the publication date printed on that page, not the
     fieldwork date and not the date it was entered here.

Verified 2026-12-02 by reading each page. Re-verify before trusting these:
pollsters restructure their sites and renumber trackers.

    python -m scripts.seed_surveys           # replace the table
    python -m scripts.seed_surveys --dry-run # print, change nothing

This REPLACES the whole table rather than appending, because the list below
is the single source of truth for the panel. Running it twice is a no-op;
removing an entry here removes it from the dashboard.
"""

from __future__ import annotations

import argparse
import sys

from common.db import close_pool, conn

# fmt: off
POINTS: list[dict] = [
    # --- Pew Research Center, survey of 3,488 US adults, 22-28 June 2026 ----
    {
        "published_at": "2026-09-16",
        "publisher": "Pew Research Center",
        "question": "US adults: more concerned than excited about the increased"
                    " use of AI in daily life",
        "value": 52.0,
        "url": "https://www.pewresearch.org/short-reads/2026/09/16/democrats-are-now-more-worried-than-republicans-about-ai-and-its-impact-on-jobs/",
        # Pew's trend on the identical question: 37 (2021), 38, 52, 51, 50,
        # 52 (2026). Worth knowing before reading any single year as news.
    },
    {
        "published_at": "2026-09-16",
        "publisher": "Pew Research Center",
        "question": "US adults: more excited than concerned about the increased"
                    " use of AI in daily life",
        "value": 9.0,
        "url": "https://www.pewresearch.org/short-reads/2026/09/16/democrats-are-now-more-worried-than-republicans-about-ai-and-its-impact-on-jobs/",
        # The remaining 37% say equally concerned and excited.
    },
    {
        "published_at": "2026-09-16",
        "publisher": "Pew Research Center",
        "question": "US adults: expect AI to lead to fewer jobs in the US over the next 20 years",
        "value": 71.0,
        "url": "https://www.pewresearch.org/short-reads/2026/09/16/democrats-are-now-more-worried-than-republicans-about-ai-and-its-impact-on-jobs/",
        # Pew's wording is "fewer jobs", not "take" or "eliminate" jobs.
        # 64% in 2024.
    },

    # --- Pew Research Center, survey of 5,119 US adults, 17-23 Feb 2026 -----
    # A DIFFERENT survey from the three above. Do not read the two sets as one
    # instrument: different field dates, different sample.
    {
        "published_at": "2026-06-17",
        "publisher": "Pew Research Center",
        "question": "US adults: have ever used an AI chatbot such as ChatGPT, Gemini or Copilot",
        "value": 49.0,
        "url": "https://www.pewresearch.org/internet/2026/06/17/americans-and-ai-2026-chatbots-smart-devices-and-views-on-impact/",
        # 33% in 2024. The closest published analogue to this dashboard's
        # "using it" stance, though self-reported use and posting about use
        # are different things.
    },
    {
        "published_at": "2026-06-17",
        "publisher": "Pew Research Center",
        "question": "US adults: say AI is advancing too quickly",
        "value": 63.0,
        "url": "https://www.pewresearch.org/internet/2026/06/17/americans-and-ai-2026-chatbots-smart-devices-and-views-on-impact/",
    },
    {
        "published_at": "2026-06-17",
        "publisher": "Pew Research Center",
        "question": "US adults: little or no confidence in the US government to"
                    " regulate AI effectively",
        "value": 67.0,
        "url": "https://www.pewresearch.org/internet/2026/06/17/americans-and-ai-2026-chatbots-smart-devices-and-views-on-impact/",
        # 62% in 2024. Pew's wording: "not too much or no confidence".
    },

    # --- Ipsos AI Monitor 2026, 32 countries --------------------------------
    # Country AVERAGES, not global population estimates, and not US figures.
    # The Monitor's headline excited/nervous split is deliberately absent:
    # Ipsos states it only as "near parity" in text and puts the numbers in a
    # chart image, and an approximation does not belong on this panel.
    {
        "published_at": "2026-06-02",
        "publisher": "Ipsos AI Monitor 2026",
        "question": "32-country average: say AI has already changed their lives in"
                    " the past three to five years",
        "value": 54.0,
        "url": "https://www.ipsos.com/en/global-attitudes-ai-2026-wonder-vs-worry-divide-deepens",
    },
    {
        "published_at": "2026-06-02",
        "publisher": "Ipsos AI Monitor 2026",
        "question": "32-country average, workers only: say AI saved them time at"
                    " work in the last 12 months",
        "value": 62.0,
        "url": "https://www.ipsos.com/en/global-attitudes-ai-2026-wonder-vs-worry-divide-deepens",
    },
]
# fmt: on


def _validate() -> list[str]:
    """Catch the entry mistakes that would publish a wrong figure."""
    problems = []
    seen = set()
    for i, p in enumerate(POINTS):
        where = f"POINTS[{i}] {p.get('publisher', '?')}"
        if not 0 <= p["value"] <= 100:
            problems.append(f"{where}: value {p['value']} is not a percentage")
        if not str(p.get("url", "")).startswith("https://"):
            problems.append(f"{where}: url must be an https link to the page read")
        key = (p["publisher"], p["question"])
        if key in seen:
            problems.append(f"{where}: duplicate publisher+question")
        seen.add(key)
        # Rule 2: the population has to be stated, and ':' is how it is.
        if ":" not in p["question"]:
            problems.append(
                f"{where}: question must name the population first, e.g. "
                f"'US adults: ...' or '32-country average: ...'"
            )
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

    for p in POINTS:
        print(f"  {p['published_at']}  {p['value']:>5.1f}%  {p['publisher']}: {p['question']}")

    if args.dry_run:
        print(f"\n--dry-run: {len(POINTS)} point(s) validated, nothing written")
        return 0

    try:
        with conn() as c:
            before = c.execute("select count(*) as n from survey_points").fetchone()["n"]
            # Full replace: this file is the source of truth, so a row deleted
            # here must disappear from the dashboard rather than linger.
            c.execute("delete from survey_points")
            for p in POINTS:
                c.execute(
                    """
                    insert into survey_points (published_at, publisher, question, value, url)
                    values (%s, %s, %s, %s, %s)
                    """,
                    (p["published_at"], p["publisher"], p["question"], p["value"], p["url"]),
                )
            after = c.execute("select count(*) as n from survey_points").fetchone()["n"]
        print(f"\nsurvey_points: {before} -> {after}")
    finally:
        close_pool()
    return 0


if __name__ == "__main__":
    sys.exit(main())
