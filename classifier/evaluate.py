"""Score the current rubric against the hand-labelled test set.

    python -m classifier.evaluate                       # score, print report
    python -m classifier.evaluate --save                # also append to history

Run this whenever RUBRIC_VERSION, the prompt, or the model changes, and keep the
history file. Without it, a rubric edit can shift every number on the dashboard
and nothing will say so - the time series would just quietly bend.

Agreement is reported per field, because the fields fail differently: `emotion`
on sarcastic posts and `stance` on posts that only imply use are the two that
actually move, and a single blended accuracy number hides both.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import pathlib

import anthropic

from classifier.rubric import OUTPUT_SCHEMA, RUBRIC_VERSION, SYSTEM_PROMPT, render_posts
from classifier.runner import MAX_TOKENS, _coerce
from common.config import settings

TESTSET = pathlib.Path(__file__).parent / "testset" / "testset.jsonl"
HISTORY = pathlib.Path(__file__).parent / "testset" / "agreement_history.jsonl"

LABEL_FIELDS = ("is_about_ai", "emotion", "stance", "intensity", "topics")


def load_labelled(path: pathlib.Path) -> list[dict]:
    """Read the test set, keeping only rows that have actually been labelled."""
    if not path.exists():
        raise SystemExit(
            f"no test set at {path}.\n"
            "Create one with:  python -m scripts.export_testset --n 200\n"
            "then label the rows by hand."
        )
    rows = []
    unlabelled = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("//"):
            continue
        rec = json.loads(line)
        if rec.get("is_about_ai") is None or not rec.get("emotion"):
            unlabelled += 1
            continue
        rows.append(rec)
    if not rows:
        raise SystemExit(
            f"{path} has no labelled rows yet ({unlabelled} awaiting labels). "
            "Fill in is_about_ai, emotion, topics, stance and intensity."
        )
    if unlabelled:
        print(f"note: skipping {unlabelled} unlabelled rows")
    return rows


def predict(rows: list[dict], batch_size: int) -> dict[int, dict]:
    """Classify the test set with the current rubric. Costs money."""
    st = settings()
    if not st.anthropic_api_key:
        raise SystemExit("ANTHROPIC_API_KEY is not set; cannot evaluate.")
    client = anthropic.Anthropic(api_key=st.anthropic_api_key, timeout=120.0)

    out: dict[int, dict] = {}
    for start in range(0, len(rows), batch_size):
        batch = rows[start : start + batch_size]
        payload = [(i, r["text"]) for i, r in enumerate(batch)]
        response = client.messages.create(
            model=st.classifier_model,
            max_tokens=MAX_TOKENS,
            system=[
                {
                    "type": "text",
                    "text": SYSTEM_PROMPT,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            messages=[{"role": "user", "content": render_posts(payload)}],
            thinking={"type": "disabled"},
            output_config={
                "effort": "low",
                "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA},
            },
        )
        text = next((b.text for b in response.content if b.type == "text"), "")
        if not text:
            continue
        for result in json.loads(text).get("results", []):
            idx = result.get("i")
            if not isinstance(idx, int) or idx >= len(batch):
                continue
            clean = _coerce(result)
            if clean:
                out[batch[idx]["post_id"]] = clean
    return out


def score(rows: list[dict], preds: dict[int, dict]) -> dict:
    """Per-field agreement plus an emotion confusion matrix."""
    hits = collections.Counter()
    totals = collections.Counter()
    confusion: dict[tuple[str, str], int] = collections.Counter()
    missing = 0

    for row in rows:
        pred = preds.get(row["post_id"])
        if pred is None:
            missing += 1
            continue

        for field in LABEL_FIELDS:
            gold = row.get(field)
            if gold in (None, "", []):
                continue
            totals[field] += 1
            if field == "topics":
                # Topic assignment is genuinely ambiguous, so credit any overlap
                # rather than demanding the exact set and ordering.
                if set(gold) & set(pred["topics"]):
                    hits[field] += 1
            elif field == "intensity":
                # +/-1 counts: a 3-vs-4 disagreement is not a real error.
                if abs(int(gold) - int(pred["intensity"])) <= 1:
                    hits[field] += 1
            elif gold == pred.get(field):
                hits[field] += 1

        if row.get("emotion"):
            confusion[(row["emotion"], pred["emotion"])] += 1

    agreement = {
        f: {
            "n": totals[f],
            "agree": hits[f],
            "pct": round(100 * hits[f] / totals[f], 1) if totals[f] else None,
        }
        for f in LABEL_FIELDS
    }
    return {
        "rubric_version": RUBRIC_VERSION,
        "model": settings().classifier_model,
        "evaluated_at": dt.datetime.now(dt.UTC).isoformat(),
        "n_labelled": len(rows),
        "n_predicted": len(rows) - missing,
        "agreement": agreement,
        "emotion_confusion": {f"{g}->{p}": n for (g, p), n in sorted(confusion.items())},
    }


def print_report(report: dict) -> None:
    print(f"\nRubric   {report['rubric_version']}")
    print(f"Model    {report['model']}")
    print(f"Labelled {report['n_labelled']}   predicted {report['n_predicted']}\n")
    print(f"{'field':<14}{'n':>6}{'agree':>8}{'pct':>8}")
    print("-" * 36)
    for field, stats in report["agreement"].items():
        pct = f"{stats['pct']}%" if stats["pct"] is not None else "-"
        print(f"{field:<14}{stats['n']:>6}{stats['agree']:>8}{pct:>8}")

    conf = report["emotion_confusion"]
    wrong = {k: v for k, v in conf.items() if k.split("->")[0] != k.split("->")[1]}
    if wrong:
        print("\nTop emotion disagreements (gold -> predicted):")
        for pair, n in sorted(wrong.items(), key=lambda kv: -kv[1])[:10]:
            print(f"  {pair:<28}{n}")
    print()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--testset", type=pathlib.Path, default=TESTSET)
    ap.add_argument("--batch-size", type=int, default=25)
    ap.add_argument("--save", action="store_true", help="append to agreement_history.jsonl")
    args = ap.parse_args()

    labelled = load_labelled(args.testset)
    predictions = predict(labelled, args.batch_size)
    report = score(labelled, predictions)
    print_report(report)

    if args.save:
        HISTORY.parent.mkdir(parents=True, exist_ok=True)
        with HISTORY.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(report, ensure_ascii=False) + "\n")
        print(f"appended to {HISTORY}")

    # Fail loudly in CI if the instrument has drifted badly.
    emotion_pct = report["agreement"]["emotion"]["pct"]
    if emotion_pct is not None and emotion_pct < 60:
        raise SystemExit(f"emotion agreement {emotion_pct}% is below the 60% floor")
