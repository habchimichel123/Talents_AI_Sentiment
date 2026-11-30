# AI Mood

A public dashboard of how online conversation talks about AI and
superintelligence. Public posts are collected hourly from open APIs, each post
is labelled by a language model against a fixed rubric on three axes (emotion,
topic, stance), and the hourly aggregates are stored permanently so a
generative art layer can read them later.

**What this measures:** how people who post publicly, on platforms with
accessible data, talk about AI. It is not a survey of the world. That statement
appears on the site itself, not just here.

See [PROJECT_BRIEF.md](PROJECT_BRIEF.md) for the full specification.

---

## Status

| Phase | Scope | State |
|---|---|---|
| 0 | Repo, Docker, migrations, keyword config | **Done** |
| 1 | Bluesky → classifier → aggregator → local page | **Done**, verified against the live API |
| 2 | YouTube + Hacker News, all nine panels, Render deploy | Partly: all three collectors **working live**, 3 of 9 panels |
| 3 | GDELT, Wikipedia pageviews, events, surveys, 2nd language | Not started (schema and endpoints ready) |
| 4 | Daily portrait art generator | Not started (`hourly_mood` contract is in place) |

Three of the nine dashboard panels are built (mood now, mood over time, mood by
topic). The API already serves all nine; the remaining six are frontend work.

---

## Quick start

Requires Python 3.12+, Node 20+, and Docker.

```bash
# 1. Database
docker compose up -d

# 2. Python environment
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"      # Windows
# .venv/bin/python -m pip install -e ".[dev]"        # macOS / Linux

# 3. Config
cp .env.example .env
#    Then set ANTHROPIC_API_KEY. Nothing else is required to start:
#    Bluesky and Hacker News need no credentials.

# 4. Schema
python -m common.db

# 5. Collect, classify, aggregate
python -m scripts.run_pipeline

# 6. API  (terminal 1)
python -m uvicorn api.main:app --reload --port 8000

# 7. Frontend  (terminal 2)
cd web && npm install && npm run dev      # http://localhost:5173
```

**No API key yet?** Everything except classification works without one.
Seed plausible fake labels so the API and frontend are workable:

```bash
python -m scripts.dev_seed --hours 72     # refuses to run on a non-local DB
python -m aggregator.build
```

Check what a real classification run would cost before paying for one:

```bash
python -m classifier.runner --dry-run
```

---

## How it works

```
 cron, hourly
     │
     ├─ collect ──► posts ──┐
     │                      │
     ├─ classify ───────────┴─► classifications ──┐
     │   (Claude Haiku 5.5, strict JSON,          │
     │    hard monthly $ cap)                     │
     │                                            │
     ├─ aggregate ──────────────────────────────► hourly_mood  (permanent)
     │                                                 │
     └─ purge (text older than 30 days)                │
                                                       ▼
                                        read-only API ──► frontend
                                                       └─► art layer (later)
```

`hourly_mood` is the only permanent table and the only thing the frontend
reads. Raw post text is deleted after 30 days; aggregates are never deleted.
History cannot be backfilled, which is why the aggregate schema was fixed
before any of the art work began.

### Repository layout

| Path | What lives there |
|---|---|
| `common/keywords.py` | **The one keyword list.** Every collector imports it. |
| `common/config.py` | Settings, the taxonomy, the validated colour palette |
| `collectors/` | One module per source, all yielding the same shape |
| `classifier/rubric.py` | The prompt, the JSON schema, `RUBRIC_VERSION` |
| `classifier/cost.py` | Pricing table, spend ledger, the hard cap |
| `classifier/evaluate.py` | Scores the rubric against the hand-labelled test set |
| `aggregator/build.py` | Builds `hourly_mood`; also the 30-day text purge |
| `api/main.py` | Read-only FastAPI, in-process response cache |
| `web/` | React + Vite + Recharts frontend |
| `db/migrations/` | Idempotent SQL, applied on every deploy |
| `scripts/run_pipeline.py` | The single hourly entrypoint |

---

## Data sources

| Source | Status | Credentials | Notes |
|---|---|---|---|
| Bluesky | Working | **None** (jetstream mode) | Firehose sampled for 120s per run |
| Bluesky | Working | App password (search mode) | Much better recall — see below |
| Hacker News | Working | None | Algolia search API |
| YouTube | Working | API key | Quota-aware video id caching |
| GDELT, Wikipedia | Not built | None | Phase 3 |
| Reddit, Google Trends | Blocked | Approval required | See the brief |

### The Bluesky finding

`app.bsky.feed.searchPosts` **returns 403 unauthenticated**, verified
2026-11-29, including on `public.api.bsky.app`. The public AppView still serves
other endpoints unauthenticated (`getProfile` returns 200), so this is specific
to search. The brief's "open public firehose, free" is still correct; keyword
*search* is not free of credentials.

Two modes, therefore:

- **`BLUESKY_MODE=jetstream`** (default) — no credentials. Connects to the open
  Jetstream firehose for `BLUESKY_SAMPLE_SECONDS` each run and keeps matching
  posts. Measured ~23 posts/minute match the keyword list, so a 120-second
  window samples ~45 posts/hour. This is a **time-boxed sample of the hour**,
  not a complete one, and the site says so.
- **`BLUESKY_MODE=search`** — needs `BLUESKY_IDENTIFIER` and
  `BLUESKY_APP_PASSWORD` (Settings → Privacy and Security → App Passwords;
  never the account password). Much better recall.

### Privacy

No usernames, handles, or profile data are stored anywhere. Bluesky and
searchPosts both return the author's DID, a stable user identifier — it is
never persisted. It is salted and hashed into `source_id`, which keeps
re-running an hour idempotent while making the author unrecoverable from
stored data.

---

## Classification

Claude Haiku 5.5, one request per batch of 25 posts, strict JSON schema
(`output_config.format`), thinking off at `low` effort. The rubric is the
system prompt and is prompt-cached, so across a run it is a cache read rather
than fresh input.

Sarcasm is the hard part and the reason a keyword sentiment library is not used:
"Oh great, another AI that can do my job, love that for me" is resignation, and
a lexicon scores it positive. The rubric addresses it explicitly.

### Cost

Measured by `--dry-run` against the real token shape:

| | |
|---|---|
| Per 1,000 posts | **~$0.047** estimated, **~$0.060** measured at batch size 10 |
| $10/month cap buys | ~213,000 posts/month |
| | ~7,100/day, ~295/hour across all sources |

The default `MAX_POSTS_PER_SOURCE_PER_HOUR=100` across three sources is
300/hour — just at the cap, and in practice below it because Bluesky's
jetstream window yields ~45/hour rather than 100. **Raising this setting is
the main way to overspend**; re-run `--dry-run` first.

The cap is enforced, not advisory:

- every API call's `usage` is priced and appended to the `api_spend` ledger
- before each batch, the forecast cost is compared against the remaining budget
- when the month-to-date total reaches the cap, classification stops while
  collection and aggregation keep running, so the dashboard shows "no new
  labels" rather than going dark
- prices live in exactly one place, `classifier/cost.py`

Output keys in the schema are abbreviated (`e` not `emotion`). Output tokens
cost 5× input on Haiku and these keys repeat once per post, so it is a
material share of the bill.

### Rubric versioning

`RUBRIC_VERSION` is stored on every classification row. Bump it when the
prompt, schema, taxonomy, or model changes — otherwise the time series
silently mixes two different definitions of "fear".

```bash
python -m scripts.export_testset --n 200   # sample real posts, stratified
# ... label them by hand ...
python -m classifier.evaluate --save       # per-field agreement + confusion
```

`classifier/testset/testset.jsonl` is **not yet labelled.** The harness is
built and the scoring is written, but the 200 labels are a human calibration
judgment — fabricated labels would produce an agreement number that means
nothing. `evaluate.py` exits non-zero if emotion agreement falls below 60%, so
it can gate CI once labels exist.

---

## Dashboard design notes

### The palette is computed, not chosen

Seven emotion colours are steps from a validated categorical theme, checked
with a palette validator for lightness band, chroma floor, colour-vision
separation, normal-vision separation, and contrast, in **both** light and dark
mode. The first hand-picked attempt failed: two near-greys fell below the
chroma floor and red/orange were indistinguishable.

**Seven categorical hues cannot all be told apart from each other at once** —
red vs orange and magenta vs aqua both fail. That is a design constraint, not
just a colour one, and it drove two decisions:

- `EMOTION_STACK_ORDER` in `common/config.py` is **part of the validation.**
  Charts are built so only *adjacent* segments ever touch, and that order is
  the one whose adjacent pairs pass. Reordering it silently breaks
  accessibility.
- "Mood over time" is **small multiples, not a 7-way stacked area chart.** Each
  panel is a single series, so there is no colour-telling-apart problem, and
  each emotion's own trend is readable instead of being a band whose thickness
  you have to estimate inside a stack. All panels share a fixed 0–60% scale so
  they stay comparable.

Every segment carries a visible label and a table view is available, because
four of the light-mode fills fall under 3:1 contrast against white.

### Honesty features

These are requirements, not polish:

- the scope statement is on the page, above the charts
- every chart shows its sample size
- slices under 30 posts are hidden, with a message saying why, rather than
  drawn as if they meant something
- each platform's audience skew is labelled wherever its numbers appear
- the keyword false-match rate (posts discarded as not about AI) is published
  in the footer
- the footer shows the data's age; `/api/health` reports `stale` past 3 hours

---

## Deployment

See [`render.yaml`](render.yaml). Verify plan ids against render.com/pricing
before the first deploy — Render renames plans.

- **Frontend**: static site, free, no spin-down
- **API**: Starter web service, **paid**. Free web services sleep after 15
  minutes and take ~1 minute to wake, which is unacceptable for a public page.
- **Pipeline**: **one** cron job running collect → classify → aggregate. Render
  bills cron jobs per minute with a $1/month minimum *each*, so three jobs
  cost three times as much as one.
- **Database**: **paid from day one.** Free Postgres instances expire (~30
  days), which would destroy history that cannot be backfilled.

Scheduled at minute 7, not 0, to avoid the top-of-hour crush on upstream APIs
and to let the previous hour settle before aggregating it.

Secrets go in Render environment variables (`sync: false` in the blueprint),
never in the repo. Set up a nightly backup or export of `hourly_mood`.

---

## Testing

```bash
python -m pytest tests/ -q      # 27 tests; DB tests skip if Docker is down
python -m ruff check .
cd web && npm run build && npm run smoke
```

`tests/test_aggregator.py` pins the invariant most likely to break silently: a
post with two topics appears in both topic rows but is counted **once** in the
`topic='all'` rollup. Getting that wrong inflates every headline number and
nothing in the UI would reveal it. The tests run against a sentinel hour in
2001 so real and seeded data cannot contaminate the hand-counted assertions.

`npm run smoke` server-side renders the app against the live API to catch
render crashes that a successful bundle build does not reveal.

---

## Known gaps

1. **The test set is unlabelled**, so there is no agreement figure yet. Spot
   checks of real output look right — sarcasm handled, an SEO spam video
   correctly flagged `is_about_ai: false` — but "looks right" is not a
   measurement. Until labelled, classifier accuracy is an assumption.
2. **Six of nine panels are not built**: using vs avoiding, AI vs SI, by
   platform, rising words/emojis, reality check, events. All six already have
   working API endpoints.
3. **No visual check of the frontend.** It builds and server-side renders
   without crashing, but nobody has opened it in a browser.
4. **Cache read/write prices** in `classifier/cost.py` are the standard 0.1x
   and 1.25x input multipliers, not separately published figures. Verify
   against the first real invoice.
5. **YouTube quota is unmeasured over a full day.** One run works; whether the
   hourly budget holds against the 10,000-unit daily limit has not been
   observed across 24 runs.
6. **Non-English posts are collected but not counted.** The language filter is
   at the aggregator, so that history is preserved and a Phase 3 widening of
   `aggregate_languages` backfills it. Roughly a third of raw collected posts
   are currently non-English.

## Verified against the live APIs (2026-11-30)

- All three collectors return real posts; re-running an hour inserts 0 rows.
- The classifier labels real posts end to end. 30 posts cost $0.0018.
- Structured outputs **reject** `minItems`, `maxItems`, `minimum` and
  `maximum`. Only `type`, `enum`, `properties`, `required` and
  `additionalProperties` are honoured — list lengths are enforced in
  `runner._coerce`, and the 1-5 intensity range is expressed as an enum.
- Per-source emotion divergence is real and in the expected direction:
  Hacker News skews fear, YouTube skews excitement, Bluesky skews anger.
