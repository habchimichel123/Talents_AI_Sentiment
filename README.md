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
| `collectors/wikipedia.py` | The exception: pageviews, not posts, own table |
| `web/src/live.js` | Freshness, polling and the per-viewer "what changed" |
| `web/src/insights.js` | Turns figures into statements; pure, so it is tested |
| `web/src/Artwork.jsx` | The painting: the art layer the brief designed for |
| `classifier/rubric.py` | The prompt, the JSON schema, `RUBRIC_VERSION` |
| `classifier/cost.py` | Pricing table, spend ledger, the hard cap |
| `classifier/evaluate.py` | Scores the rubric against the hand-labelled test set |
| `aggregator/build.py` | Builds `hourly_mood`; also the 30-day text purge |
| `api/main.py` | Read-only FastAPI, in-process response cache |
| `exporter/build_static.py` | Renders the API to static JSON for CDN hosting |
| `web/src/components.jsx` | Shared marks and panels 1-3 |
| `web/src/panels.jsx` | Panels 4-8 |
| `web/src/api.js` | API client (live or static mode), labels, colour lookups |
| `.github/workflows/pipeline.yml` | The hourly job: pipeline → export → deploy |
| `db/migrations/` | Idempotent SQL, applied on every deploy |
| `scripts/run_pipeline.py` | The single hourly entrypoint |
| `scripts/seed_surveys.py` | The hand-entered reality-check figures, with rules |
| `scripts/seed_events.py` | The hand-entered event markers, with rules |

---

## Data sources

| Source | Status | Credentials | Notes |
|---|---|---|---|
| Bluesky | Working | **None** (jetstream mode) | Firehose sampled for 120s per run |
| Bluesky | Working | App password (search mode) | Much better recall — see below |
| Hacker News | Working | None | Algolia search API |
| YouTube | Working | API key | Quota-aware video id caching |
| Reddit | Working | Client id + secret | OAuth only; **submissions, not comments** |
| GDELT, Wikipedia | Not built | None | Phase 3 |
| Google Trends | Blocked | Approval required | See the brief |

### Reddit: anonymous access is gone

Verified 2026-11-30 against the live API: `www.reddit.com/search.json` and
`/r/<sub>/new.json` both return **403** with a "blocked ... network security"
body, whatever User-Agent is sent. Appending `.json` to any URL no longer
works. Secondary write-ups disagree about this, so it was tested rather than
assumed.

So [`collectors/reddit.py`](collectors/reddit.py) uses the application-only
`client_credentials` grant — no user account, nothing read or posted on
anyone's behalf. Create a **script** app at reddit.com/prefs/apps; an
*installed* app has no secret and cannot use this grant. Bearer requests go to
`oauth.reddit.com`; sending them to `www.reddit.com` returns 403 even with a
valid token.

Two properties of Reddit's API that shape what this source measures:

- **Submissions only.** Reddit's search endpoint indexes posts, not comments,
  and there is no official comment search. So Reddit tells you what people
  *post* about AI, not how they argue about it — closer to Hacker News stories
  than to YouTube comments. `SOURCE_LABELS` says so on every chart.
- **No exact timestamp filter.** Search takes a coarse `t` window, so the
  collector asks for `t=day` and applies the `since` cutoff locally. `t=hour`
  would silently lose posts whenever a scheduled run fired late, which on free
  GitHub runners is routine.

Privacy: `source_id` is Reddit's own base-36 post id, which carries no
identity, and `author` is never read. A test asserts that a username present
in the API response cannot reach the stored post.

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

Two options. Both run the same application code; nothing in `common/`,
`collectors/`, `classifier/` or `aggregator/` differs between them.

### Free, no card (current): Cloudflare Pages + Neon + GitHub Actions

| Piece | Where | Why |
|---|---|---|
| Frontend + JSON | Cloudflare Pages | Free, no card, no spin-down |
| Postgres | Neon free | 1 GB, no card, **does not expire** |
| Hourly pipeline | GitHub Actions cron | Free minutes, native Python |
| API | *none* | Pre-rendered to static JSON |

**There is no API server.** `api/main.py`'s handlers are read-only aggregates
over `hourly_mood`, which changes once an hour — a CDN's job, not a server's.
After each pipeline run, [`exporter/build_static.py`](exporter/build_static.py)
*calls those same handlers* and writes one JSON file per parameter
combination: 92 files, ~150 KB total. The handlers are imported, never
reimplemented, so the static files and the live API cannot drift apart.

This removes the free tier's worst property. A free web service sleeps after 15
minutes without traffic, so a public dashboard nobody visited in an hour shows
its next visitor a blank page for ~50 seconds. Static files have no such state,
and the dashboard keeps serving the last good snapshot even if a pipeline run
or the database falls over.

Neon rather than Render Postgres because **Render's free database expires 30
days after creation** and is then inaccessible without upgrading. That would
destroy exactly the history the art layer depends on and that cannot be
backfilled. Neon's free plan scales to zero after 5 minutes idle and refuses
writes past 1 GB rather than billing.

Repository secrets (Settings → Secrets and variables → Actions):

| Secret | Notes |
|---|---|
| `DATABASE_URL` | Neon **pooled** connection string, `?sslmode=require` |
| `ANTHROPIC_API_KEY` | Classifier |
| `CLOUDFLARE_API_TOKEN` | Scope to *Cloudflare Pages: Edit*, nothing more |
| `CLOUDFLARE_ACCOUNT_ID` | |
| `YOUTUBE_API_KEY` | Optional; that collector no-ops without it |

Three things to know about this setup:

- **Scheduled runs are queued, not punctual** — 10-20 minutes late is normal on
  free runners. Harmless: the aggregator rebuilds a trailing 48-hour window, so
  a late run still recomputes its hour correctly.
- **GitHub disables a scheduled workflow after 60 days without a commit.** This
  workflow pushes nothing, so a repo left alone for two months stops updating
  silently. Push anything, or re-enable it in the Actions tab.
- **Free minutes**: unlimited on a public repo; 2,000/month on a private one, and
  hourly runs at ~3 minutes each would exceed that. Keep the repo public, or move
  to a two-hourly schedule.

Do **not** add an SPA catch-all rewrite (`/* → /index.html`). `/api/*` must
return a real 404, or a missing export answers 200 with HTML and the error
surfaces as a JSON parse failure instead of "this file is missing".

The frontend picks its mode from `VITE_API_MODE` (`live` by default, so
`npm run dev` against a local API is unchanged; CI builds with `static`).

### Paid: Render blueprint

See [`render.yaml`](render.yaml), kept as the upgrade path. Costs roughly
$25/month: a paid web service for the API (free ones sleep), a paid database
(free ones expire), and **one** cron job running collect → classify →
aggregate, because Render bills cron jobs per minute with a $1/month minimum
*each*.

Either way, scheduled at minute 7 rather than 0, to avoid the top-of-hour crush
on upstream APIs and to let the previous hour settle before aggregating it.
Secrets live in the platform, never in the repo. Set up a nightly export of
`hourly_mood` — it is the permanent record and cannot be rebuilt.

---

## Testing

```bash
python -m pytest tests/ -q      # 196 tests; DB tests skip if Docker is down
python -m ruff check .

# Static export: call every handler and report, writing nothing.
python -m exporter.build_static --dry-run

cd web && npm run build && npm run smoke
npm run check-keys              # needs a prior non-dry-run export
npm run check-panels            # ditto: renders panels against the real JSON
npm run check-live              # needs a browser; see below
```

`tests/test_aggregator.py` pins the invariant most likely to break silently: a
post with two topics appears in both topic rows but is counted **once** in the
`topic='all'` rollup. Getting that wrong inflates every headline number and
nothing in the UI would reveal it. The tests run against a sentinel hour in
2001 so real and seeded data cannot contaminate the hand-counted assertions.

`npm run smoke` server-side renders the app with no data, so every panel is in
its loading state. It catches render crashes that a successful bundle build
does not, and asserts all nine panels are present by name *and* by count.

`npm run check-panels` renders each panel against the JSON the exporter
actually wrote. The division of labour matters: `check-keys` proves the files
exist at the paths the UI asks for, `check-panels` proves the panels can read
what is inside them. A field renamed in the API passes the first and fails the
second. Recharts is swapped for `recharts-stub.jsx`, which emits each chart
component as a div carrying its `dataKey` / `stackId`, so the check can assert
what the chart was built from rather than only that it did not throw.

`npm run check-panels` also covers two claims the page makes in words. The
hero says "every stroke takes its colour from one post's emotion, so the
colours on screen are the mix itself"; that is a factual claim about
`pickWeighted`, checked by drawing 40,000 strokes from a real mix and
comparing the distribution (currently within 0.4 percentage points). And
every tooltip insight is built from the real payloads and scanned for holes,
because a sentence reading "undefined points above NaN" is worse than the
bare number it replaced.

`npm run check-live` is the only check that exercises the live-refresh
behaviour, and it needs a real browser because that behaviour is entirely
about what happens over time in one: poll the manifest, notice a new export,
refetch, swap the numbers in place without a reload. It publishes a fake
export into `dist/` and asserts the page picks it up. It caught a production
bug no static check could reach - the page announced "new data" while the
browser answered the refetch from its own `max-age=300` cache, so the numbers
did not move. Data URLs now carry a version stamp.

Neither one sees the page. `node shoot.mjs` does: it serves `dist/` and
screenshots it light, dark and at 390px. It is not in CI and Playwright is
deliberately not a dependency — set `PLAYWRIGHT_MODULE` to an existing install.
Run it when panels change. It has already caught two things the other checks
could not: a stale export, and every chart rendering blank because a full-page
capture restarts Recharts' entry animation (the app now honours
`prefers-reduced-motion`, which fixes both the capture and the accessibility).

`npm run check-keys` is the cross-language guard. The static file naming is
implemented twice — `static_key()` in Python, `staticKey()` in JavaScript —
because the generator is Python and the consumer is a browser. Nothing at
runtime checks they agree, and a mismatch shows up *only* as a 404 on the
deployed CDN: every panel works in dev and the production dashboard is empty.
The check diffs the JS function against the manifest the exporter wrote, and
the hourly workflow runs it before deploying.

---

## Known gaps

1. **The test set is unlabelled**, so there is no agreement figure yet. Spot
   checks of real output look right — sarcasm handled, an SEO spam video
   correctly flagged `is_about_ai: false` — but "looks right" is not a
   measurement. Until labelled, classifier accuracy is an assumption.
2. **The two hand-entered tables go stale on their own.** `events` and
   `survey_points` are seeded (`scripts/seed_events.py`,
   `scripts/seed_surveys.py`) and nothing refreshes them. Each file's
   docstring carries the rules an entry must satisfy, and the matching test
   module enforces the checkable ones; re-verify before trusting either.

   Event markers before 2026-11-26 are kept in the file but cannot render,
   because collection began then and an earlier event must not be clamped
   onto the first day of data. They become live only if history is ever
   backfilled.

   `survey_points` is seeded with eight figures (see
   `scripts/seed_surveys.py`). The Ipsos AI Monitor's headline
   excited-vs-nervous split is deliberately **absent**: Ipsos states it only
   as "near parity" in text and puts the numbers in a chart image, and an
   approximation has no place on the panel whose job is to check this
   dashboard's numbers. Re-verify every figure before trusting it — the
   rules the entries must satisfy are in that file's docstring, and
   `tests/test_surveys.py` enforces the checkable ones.
3. **The rising-terms comparison has no baseline yet.** Panel 7 needs twice
   its period in history before "rising" means anything; until then it says so
   on the panel and shows counts only.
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
