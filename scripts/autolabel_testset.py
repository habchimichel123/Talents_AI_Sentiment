"""Label the test set with a stronger model, as a proxy for ground truth.

WHAT THIS IS, AND WHAT IT IS NOT. Real ground truth is a person reading 114
posts and deciding what they mean. This is a stronger model reading them
instead. The resulting number is therefore MODEL-VS-MODEL AGREEMENT, not
accuracy, and the two differ in a specific and predictable way: both models
read the same rubric, so where the rubric itself is ambiguous they will tend
to be wrong together and agree anyway. Agreement is an upper bound on
accuracy, and a loose one.

That is still worth having - it finds the cases where the cheap model and a
capable one read the same post differently, which is where the production
classifier is least trustworthy - but the figure must never be published as
"accuracy". Anything shown on the site has to say which it is.

SPENDING. This costs money, so it does nothing by default. A dry run prints
the estimate and exits; `--spend` is required to make a single API call, and
the script refuses if the estimate would breach the monthly cap. Every call
is recorded in the same ledger as the pipeline, so the cap stays honest.

    python -m scripts.autolabel_testset              # estimate only, $0
    python -m scripts.autolabel_testset --spend      # actually label

Human labels are never overwritten: a row whose `label_source` is "human"
is left exactly as it is, so hand-labelling a subset later only improves the
set.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import sys
from decimal import Decimal

from classifier import cost
from classifier.rubric import OUTPUT_SCHEMA, SYSTEM_PROMPT, render_posts
from classifier.runner import _coerce
from common.config import settings

TESTSET = pathlib.Path("classifier/testset/testset.jsonl")

# The grader. Deliberately a different and more capable model than the
# production classifier (claude-haiku-5-5): two runs of the same model would
# measure its self-consistency, which is not the question.
GRADER_MODEL = "claude-opus-5-5"

# Smaller batches than the pipeline uses. The grader is reasoning about each
# post rather than skimming, and a batch that overruns max_tokens loses every
# label in it, not just the last one.
BATCH_SIZE = 8
MAX_TOKENS = 8000

# The rubric's JSON schema uses SHORT keys to save output tokens - "ai", "e",
# "e2", "t", "s", "n" - and classifier.runner._coerce is what turns them into
# the long names the test set and the database use. Reusing it here is not
# tidiness: writing `result["emotion"]` straight from the response silently
# produces empty labels, because that key does not exist. _coerce also drops
# values outside the enums, which is what a permanent stored row deserves.
LABEL_FIELDS = ("is_about_ai", "emotion", "emotion_2", "stance", "intensity", "topics")


def load(path: pathlib.Path) -> list[dict]:
    if not path.exists():
        raise SystemExit(
            f"no test set at {path}. Create one with:\n"
            "    python -m scripts.export_testset --n 200"
        )
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("//"):
            rows.append(json.loads(line))
    return rows


def write(path: pathlib.Path, rows: list[dict]) -> None:
    path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
        encoding="utf-8",
    )


def needs_label(row: dict) -> bool:
    """Rows a person labelled are never touched."""
    if row.get("label_source") == "human":
        return False
    return row.get("is_about_ai") is None or not row.get("emotion")


def label_batch(client, batch: list[dict]) -> dict[int, dict]:
    """One request. Returns {index within batch: label dict}."""
    payload = [(i, r["text"]) for i, r in enumerate(batch)]
    response = client.messages.create(
        model=GRADER_MODEL,
        max_tokens=MAX_TOKENS,
        system=[
            {
                "type": "text",
                "text": SYSTEM_PROMPT,
                # Identical prefix on every batch, so this is cached after the
                # first call - most of the input cost of the run.
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[{"role": "user", "content": render_posts(payload)}],
        # No `thinking` parameter: on this model thinking is always on and
        # passing {"type": "disabled"} - which the production runner sends to
        # Haiku - is a 400 here. Effort is the only control, and its default
        # on this model is "medium", so it is set explicitly.
        output_config={
            "effort": "high",
            "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA},
        },
    )
    cost.record(GRADER_MODEL, response.usage, note="autolabel testset")

    # A safety decline returns HTTP 200 with no usable content. Skipping the
    # batch is correct; pretending it returned nothing is not.
    if getattr(response, "stop_reason", None) == "refusal":
        detail = getattr(response, "stop_details", None)
        print(f"  batch refused ({getattr(detail, 'category', 'unknown')}), skipped")
        return {}

    text = next((b.text for b in response.content if b.type == "text"), "")
    if not text:
        print("  empty response, batch skipped")
        return {}
    out: dict[int, dict] = {}
    for result in json.loads(text).get("results", []):
        idx = result.get("i")
        coerced = _coerce(result)
        if coerced and isinstance(idx, int) and 0 <= idx < len(batch):
            out[idx] = coerced
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--spend",
        action="store_true",
        help="actually call the API; without this the script only estimates",
    )
    ap.add_argument("--limit", type=int, default=0, help="label at most N rows")
    args = ap.parse_args(argv)

    rows = load(TESTSET)
    todo = [r for r in rows if needs_label(r)]
    if args.limit:
        todo = todo[: args.limit]

    human = sum(1 for r in rows if r.get("label_source") == "human")
    auto = sum(1 for r in rows if str(r.get("label_source", "")).startswith("auto"))
    estimate = cost.estimate_batch_usd(GRADER_MODEL, len(todo))
    spent = cost.month_to_date()
    cap = Decimal(str(settings().monthly_usd_cap))

    print(f"test set      {TESTSET} ({len(rows)} rows)")
    print(f"  labelled    {human} by hand, {auto} by a model")
    print(f"  to label    {len(todo)}")
    print(f"grader        {GRADER_MODEL}")
    print(f"estimate      ${estimate} (excludes thinking tokens, so a floor)")
    print(f"month to date ${spent:.4f} of ${cap} cap")

    if not todo:
        print("\nnothing to do.")
        return 0

    if not args.spend:
        print("\nDRY RUN - no API call made, $0 spent.")
        print("Re-run with --spend to label for real.")
        return 0

    if spent + estimate > cap:
        print(
            f"\nREFUSED: ${estimate} would take the month to "
            f"${spent + estimate:.4f}, over the ${cap} cap."
        )
        return 1

    st = settings()
    if not st.anthropic_api_key:
        raise SystemExit("ANTHROPIC_API_KEY is not set.")
    import anthropic

    client = anthropic.Anthropic(api_key=st.anthropic_api_key, timeout=300.0)

    stamp = dt.datetime.now(dt.UTC).isoformat()
    by_id = {r["post_id"]: r for r in rows}
    done = 0
    for start in range(0, len(todo), BATCH_SIZE):
        batch = todo[start : start + BATCH_SIZE]
        print(f"batch {start // BATCH_SIZE + 1}: {len(batch)} posts")
        labels = label_batch(client, batch)
        for i, row in enumerate(batch):
            label = labels.get(i)
            if not label:
                continue
            target = by_id[row["post_id"]]
            for field in LABEL_FIELDS:
                if field in label:
                    target[field] = label[field]
            # Provenance travels with the label. Without it, nobody reading
            # this file later can tell a model's guess from a person's
            # judgement, and the agreement figure silently becomes "accuracy".
            target["label_source"] = f"auto:{GRADER_MODEL}"
            target["labelled_at"] = stamp
            done += 1
        write(TESTSET, rows)  # after each batch, so a crash loses one batch

    print(f"\nlabelled {done} row(s); spend this month now ${cost.month_to_date():.4f}")
    print(
        "NOTE: these are model labels. classifier.evaluate reports AGREEMENT "
        "with them, which is an upper bound on accuracy, not accuracy."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
