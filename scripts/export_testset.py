"""Sample real collected posts into a file for hand labelling.

    python -m scripts.export_testset --n 200 --out classifier/testset/testset.jsonl

Writes JSONL with the label fields blank. Fill them in by hand, then score the
rubric against them with:

    python -m classifier.evaluate

Sampling is stratified across source and track so the test set is not 90%
whichever platform happened to be loudest, and it deliberately includes posts
the keyword filter matched but that may not be about AI at all - those are the
cases `is_about_ai` exists to catch, and a test set without them will overstate
agreement.
"""

from __future__ import annotations

import argparse
import json
import pathlib

from common.db import conn

FIELDS_TO_LABEL = {
    "is_about_ai": None,
    "emotion": "",
    "emotion_2": None,
    "topics": [],
    "stance": "",
    "intensity": None,
    "note": "",
}


def export(n: int, out: pathlib.Path) -> int:
    with conn() as c:
        rows = c.execute(
            """
            with pool as (
              select id, source, track, text,
                     row_number() over (
                       partition by source, track order by random()
                     ) as rn
              from posts
              where text is not null and not text_purged
                and text not like '[dev seed]%%'
            )
            select id, source, track, text from pool
            where rn <= greatest(1, %s / 6)
            order by random()
            limit %s
            """,
            (n, n),
        ).fetchall()

    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        for r in rows:
            record = {
                "post_id": r["id"],
                "source": r["source"],
                "track": r["track"],
                "text": r["text"],
                **FIELDS_TO_LABEL,
            }
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return len(rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument(
        "--out",
        type=pathlib.Path,
        default=pathlib.Path("classifier/testset/testset.jsonl"),
    )
    args = ap.parse_args()
    count = export(args.n, args.out)
    print(f"wrote {count} unlabelled posts to {args.out}")
    if count < args.n:
        print(
            f"note: only {count} real posts available; collect for longer "
            "before building the full test set."
        )
