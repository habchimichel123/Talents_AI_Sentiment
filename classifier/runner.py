"""Batch classifier.

Reads unclassified posts, sends them to Claude in batches with a strict JSON
schema, writes `classifications` rows, and prices every call into the ledger.

Design notes
- Thinking is off and effort is `low`: this is a rubric-application task, not a
  reasoning one, and both settings cut cost and variance. Haiku 5.5 accepts
  `thinking: disabled` at effort `high` or below.
- The rubric is the system prompt and carries `cache_control`, so across the
  many requests in one run it is a cache read rather than fresh input.
- Structured outputs (`output_config.format`) guarantee schema-valid JSON, so
  there is no retry-on-malformed-JSON path to maintain.
- Per-post sampling caps are applied in the SELECT, not in Python, so a backlog
  cannot blow the budget on the first run after an outage.
"""

from __future__ import annotations

import json
import logging
from decimal import Decimal

import anthropic

from classifier import cost
from classifier.rubric import OUTPUT_SCHEMA, RUBRIC_VERSION, SYSTEM_PROMPT, render_posts
from common.config import EMOTIONS, STANCES, TOPICS, settings
from common.db import conn

log = logging.getLogger("classifier")

# Generous enough for a full batch of compact results; low enough that a
# runaway response cannot cost much. ~70 output tokens per post.
MAX_TOKENS = 4096

_VALID_EMOTIONS = set(EMOTIONS)
_VALID_TOPICS = set(TOPICS)
_VALID_STANCES = set(STANCES)


def _client() -> anthropic.Anthropic:
    st = settings()
    if not st.anthropic_api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is not set; cannot classify.")
    # The SDK retries 429/5xx twice by default, which is what we want on a cron.
    return anthropic.Anthropic(api_key=st.anthropic_api_key, timeout=120.0)


def fetch_unclassified(limit_per_source: int) -> list[dict]:
    """Posts with text and no classification at the current rubric version.

    Newest first, capped per source so one loud platform cannot consume the
    whole hourly budget. `text_purged` rows can never be classified again.
    """
    with conn() as c:
        rows = c.execute(
            """
            with ranked as (
              select p.id, p.source, p.text,
                     row_number() over (
                       partition by p.source order by p.created_at desc
                     ) as rn
              from posts p
              left join classifications cl
                on cl.post_id = p.id and cl.rubric_version = %s
              where p.text is not null
                and not p.text_purged
                and cl.post_id is null
            )
            select id, source, text from ranked
            where rn <= %s
            order by source, id
            """,
            (RUBRIC_VERSION, limit_per_source),
        ).fetchall()
    return list(rows)


def _coerce(result: dict) -> dict | None:
    """Validate one result object defensively.

    The schema already constrains these, but a stored row is permanent and the
    aggregator trusts its contents, so unknown enum values are dropped rather
    than written through.
    """
    emotion = result.get("e")
    if emotion not in _VALID_EMOTIONS:
        return None
    # "none" is the schema's sentinel for "no secondary emotion".
    emotion_2 = result.get("e2")
    if emotion_2 not in _VALID_EMOTIONS:
        emotion_2 = None
    topics = [t for t in (result.get("t") or []) if t in _VALID_TOPICS][:2] or ["other"]
    stance = result.get("s") if result.get("s") in _VALID_STANCES else "observing"
    try:
        intensity = max(1, min(5, int(result.get("n", 1))))
    except (TypeError, ValueError):
        intensity = 1
    emojis = [str(e)[:8] for e in (result.get("em") or [])][:12]
    keywords = [str(k).lower()[:40] for k in (result.get("k") or []) if str(k).strip()][:5]
    lang = (str(result.get("l") or "un")[:2] or "un").lower()
    # Nullable on purpose: a v1 row has no estimate, and coercing a missing
    # value to 3 ("unsure") would be indistinguishable from the model
    # actually saying "unsure" about 2,500 posts it never read.
    try:
        ai_written = max(1, min(5, int(result["aiw"])))
    except (KeyError, TypeError, ValueError):
        ai_written = None

    return {
        "is_about_ai": bool(result.get("ai")),
        "emotion": emotion,
        "emotion_2": emotion_2,
        "topics": topics,
        "stance": stance,
        "intensity": intensity,
        "emojis": emojis,
        "keywords": keywords,
        "language": lang,
        "ai_written": ai_written,
    }


def _save(rows: list[tuple]) -> int:
    """Insert classifications and backfill each post's detected language."""
    if not rows:
        return 0
    with conn() as c, c.cursor() as cur:
        cur.executemany(
            """
            insert into classifications
                (post_id, rubric_version, is_about_ai, emotion, emotion_2,
                 topics, stance, intensity, emojis, keywords, ai_written)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            on conflict (post_id, rubric_version) do nothing
            """,
            rows,
        )
        inserted = cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
    return inserted


def _save_languages(pairs: list[tuple[str, int]]) -> None:
    if not pairs:
        return
    with conn() as c, c.cursor() as cur:
        cur.executemany(
            "update posts set language = %s where id = %s and language is null",
            pairs,
        )


def classify_batch(client: anthropic.Anthropic, posts: list[dict]) -> tuple[int, Decimal]:
    """Classify one batch. Returns (rows written, usd spent)."""
    st = settings()
    index_to_id = {i: p["id"] for i, p in enumerate(posts)}
    payload = [(i, p["text"]) for i, p in enumerate(posts)]

    response = client.messages.create(
        model=st.classifier_model,
        max_tokens=MAX_TOKENS,
        system=[
            {
                "type": "text",
                "text": SYSTEM_PROMPT,
                # Stable prefix, reused by every request in the run.
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[{"role": "user", "content": render_posts(payload)}],
        thinking={"type": "disabled"},
        output_config={
            "effort": "low",
            "format": {
                "type": "json_schema",
                "schema": OUTPUT_SCHEMA,
            },
        },
    )

    usd = cost.record(
        st.classifier_model,
        response.usage,
        note=f"classify {len(posts)} posts @ {RUBRIC_VERSION}",
    )

    if response.stop_reason == "refusal":
        log.warning("batch refused by safety classifier; skipping %d posts", len(posts))
        return (0, usd)
    if response.stop_reason == "max_tokens":
        log.warning("batch hit max_tokens; results may be short of %d", len(posts))

    text = next((b.text for b in response.content if b.type == "text"), "")
    if not text:
        log.warning("batch returned no text block")
        return (0, usd)
    data = json.loads(text)

    rows: list[tuple] = []
    langs: list[tuple[str, int]] = []
    for result in data.get("results", []):
        idx = result.get("i")
        post_id = index_to_id.get(idx)
        if post_id is None:
            continue
        clean = _coerce(result)
        if clean is None:
            continue
        rows.append(
            (
                post_id,
                RUBRIC_VERSION,
                clean["is_about_ai"],
                clean["emotion"],
                clean["emotion_2"],
                clean["topics"],
                clean["stance"],
                clean["intensity"],
                clean["emojis"],
                clean["keywords"],
                clean["ai_written"],
            )
        )
        langs.append((clean["language"], post_id))

    written = _save(rows)
    _save_languages(langs)
    return (written, usd)


def run() -> dict:
    """Classify the pending backlog within the monthly cap."""
    st = settings()
    try:
        cost.check_budget()
    except cost.BudgetExhausted as exc:
        log.warning("%s", exc)
        return {"classified": 0, "usd": 0.0, "capped": True, "detail": str(exc)}

    posts = fetch_unclassified(st.max_posts_per_source_per_hour)
    if not posts:
        return {"classified": 0, "usd": 0.0, "capped": False, "detail": "nothing pending"}

    client = _client()
    size = max(1, st.classify_batch_size)
    total_written = 0
    total_usd = Decimal(0)
    capped = False

    for start in range(0, len(posts), size):
        batch = posts[start : start + size]
        remaining = cost.remaining_budget()
        forecast = cost.estimate_batch_usd(st.classifier_model, len(batch))
        if forecast > remaining:
            log.warning(
                "stopping: next batch ~$%.4f exceeds remaining $%.4f", forecast, remaining
            )
            capped = True
            break
        try:
            written, usd = classify_batch(client, batch)
        except anthropic.APIStatusError as exc:
            # One failed batch should not lose the batches already written.
            # Log the server's message, not just the status: a bare "400" says
            # nothing about whether the schema, the model or the key is wrong.
            detail = ""
            try:
                detail = exc.response.json().get("error", {}).get("message", "")
            except Exception:  # noqa: BLE001 - non-JSON error body
                detail = (getattr(exc.response, "text", "") or "")[:300]
            log.error("batch failed (%s): %s", exc.status_code, detail)
            if exc.status_code == 400:
                # A 400 is a bug in the request, identical for every batch.
                # Retrying the rest just burns the run; stop and surface it.
                raise
            continue
        total_written += written
        total_usd += usd

    return {
        "classified": total_written,
        "pending_seen": len(posts),
        "usd": float(round(total_usd, 6)),
        "capped": capped,
        "rubric_version": RUBRIC_VERSION,
    }


def dry_run() -> dict:
    """Assemble a real request and price it, without calling the API.

    Lets the prompt, schema and cost model be checked before an API key
    exists, and lets you see what a run would cost before paying for it.
    """
    st = settings()
    posts = fetch_unclassified(st.max_posts_per_source_per_hour)
    size = max(1, st.classify_batch_size)
    n_batches = (len(posts) + size - 1) // size if posts else 0
    sample = posts[:size]
    rendered = render_posts([(i, p["text"]) for i, p in enumerate(sample)])
    per_batch = cost.estimate_batch_usd(st.classifier_model, len(sample) or size)

    return {
        "model": st.classifier_model,
        "rubric_version": RUBRIC_VERSION,
        "pending_posts": len(posts),
        "batch_size": size,
        "batches": n_batches,
        "system_prompt_chars": len(SYSTEM_PROMPT),
        "first_batch_user_chars": len(rendered),
        "est_usd_per_batch": float(round(per_batch, 6)),
        "est_usd_this_run": float(round(per_batch * n_batches, 6)),
        "est_usd_per_1k_posts": float(
            round(cost.estimate_batch_usd(st.classifier_model, 1000), 4)
        ),
        "month_to_date_usd": float(round(cost.month_to_date(), 6)),
        "cap_usd": float(st.monthly_usd_cap),
        "schema_valid_json": bool(json.dumps(OUTPUT_SCHEMA)),
    }


if __name__ == "__main__":
    import sys

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if "--dry-run" in sys.argv:
        print(json.dumps(dry_run(), indent=2))
    else:
        print(json.dumps(run(), indent=2))
