# PROJECT_BRIEF.md — AI Mood Dashboard

Working title: **AI Mood** (rename freely).
Brief written 2026-11-29. Facts about third-party APIs and pricing were checked on that date and change often: re-verify before building on them.

## 1. What this is

A public, live dashboard that collects public online conversation about AI and superintelligence (SI), classifies how people feel about it, and visualizes the result. Later, the same stored data drives generative digital art (colors, emojis, keywords, fields).

**Questions the dashboard should answer**

- Are people afraid, relaxed, excited, angry, or resigned about AI?
- Are they happy to use it, avoiding it, or forced to use it?
- Do they see it as a way to make money more easily?
- How does this differ by topic, by platform, and over time?

**Honest scope statement (must appear on the site)**

This measures how people who post publicly, on platforms with accessible data, talk about AI. It is not a survey of the world. Show published surveys next to it as a reality check.

## 2. Goals and non-goals

**Goals**

- Anyone can open the dashboard with no login.
- Data refreshes hourly ("live" means hourly, not real-time).
- Every hour of history is stored in a form the art layer can use later.
- Cheap to run (target under ~$25/month hosting, plus classification cost).

**Non-goals for v1**

- No TikTok or Instagram collection (no practical public access; scraping breaks their terms).
- No real-time streaming UI.
- No user accounts, no storing usernames or personal data.
- No art generator yet, only the data it will need.

## 3. Data sources

| Source | Status for v1 | Notes (checked 2026-11-29) |
|---|---|---|
| Bluesky | **Use** | Open public firehose/Jetstream, free. Filter by keyword list. |
| YouTube | **Use** | Official Data API, free daily quota. Video titles + comments for a fixed keyword list. Search calls are quota-expensive, so cache video IDs. |
| Hacker News | **Use** | Free official API (and Algolia search). Tech-skewed audience; label it so. |
| GDELT | Add in v1.1 | Free global news tone data. Gives a "media mood" line and non-English coverage. |
| Wikipedia pageviews | Add in v1.1 | Free. Attention signal, not emotion. |
| Mastodon | Optional | Open APIs per instance. Small volume. |
| Reddit | **Hold** | Free tier is 100 queries/min, approved non-commercial use only, approval required. Unconfirmed reports that public access is being wound down (new requests ending 2026-10-31, access ending March 2027). Read Reddit's current Data API terms before any work. |
| Google Trends | **Hold, apply now** | Official API exists but is an approval-only alpha. Apply at developers.google.com/search/apis/trends. Do not scrape the website. |
| X | **Skip or tiny sample** | Pay-per-use, $0.005 per post read. 10,000 posts/day is about $1,500/month. If used, cap at a few hundred posts/day with a hard spending limit. |
| TikTok, Instagram | **Out** | See non-goals. |
| Surveys (Pew, Ipsos, Stanford AI Index) | Manual | Enter a handful of published figures by hand as a calibration panel, with links. |

**Collector rules**

- Use official APIs only. Respect rate limits and terms.
- One collector module per source, same output shape (section 5).
- Each collector is idempotent: re-running an hour must not duplicate rows.
- Keyword list lives in one config file, shared by all collectors.

**Starter keyword list** (tune after first week)

`AI`, `artificial intelligence`, `ChatGPT`, `Claude`, `Gemini`, `Copilot`, `LLM`, `AGI`, `superintelligence`, `AI agents`, `AI jobs`, `AI art`, `AI side hustle`, `make money with AI`, `AI girlfriend`, `AI safety`, `AI doom`

Tag each post as track `ai` or `si` (AGI/superintelligence/doom terms). Report the two tracks separately.

## 4. Classification

Positive/negative is not enough. Classify every post on three axes.

**Emotion** (pick one primary, optional secondary)

`fear`, `excitement`, `trust`, `anger`, `resignation`, `humor`, `neutral`

**Topic** (pick one or two)

`jobs`, `money`, `creativity`, `education`, `relationships`, `safety_si`, `privacy`, `productivity`, `other`

**Stance**

`using`, `avoiding`, `forced`, `observing`

**Also extract**

- `intensity` 1–5
- `emojis` found in the text
- `keywords` (up to 5 salient terms)
- `is_about_ai` boolean, to throw out false matches (e.g. "AI" as a name)
- `language`

**Method**

- Small LLM with a fixed rubric and strict JSON output, run in batches. Keyword sentiment tools misread sarcasm, which is common in AI talk.
- Version the rubric (`rubric_version` stored on every row) so later changes don't silently break the time series.
- Keep a hand-labelled test set of ~200 posts. Re-run it whenever the rubric or model changes and record agreement.
- Budget control: sample per source per hour (start at 200 posts/source/hour max) rather than classifying everything.

## 5. Data model

Postgres. Raw text is kept short-term for debugging and re-classification; aggregates are kept forever.

```sql
-- One row per collected post. Purge text after 30 days.
posts (
  id              bigserial primary key,
  source          text not null,          -- bluesky | youtube | hackernews | ...
  source_id       text not null,          -- platform's own id
  created_at      timestamptz not null,   -- when it was posted
  collected_at    timestamptz not null,
  track           text not null,          -- ai | si
  language        text,
  text            text,                   -- nulled after 30 days
  engagement      int,                    -- likes/score if available
  unique (source, source_id)
)

-- One row per classified post.
classifications (
  post_id         bigint references posts(id),
  rubric_version  text not null,
  is_about_ai     boolean not null,
  emotion         text,
  emotion_2       text,
  topics          text[],
  stance          text,
  intensity       smallint,
  emojis          text[],
  keywords        text[],
  primary key (post_id, rubric_version)
)

-- One row per hour x source x track x topic. NEVER deleted. The art layer reads this.
hourly_mood (
  hour            timestamptz not null,
  source          text not null,          -- or 'all'
  track           text not null,
  topic           text not null,          -- or 'all'
  post_count      int not null,
  emotion_counts  jsonb not null,         -- {"fear": 41, "excitement": 63, ...}
  stance_counts   jsonb not null,
  avg_intensity   real,
  top_emojis      jsonb,                  -- [{"e":"😬","n":12}, ...]
  top_keywords    jsonb,                  -- [{"k":"layoffs","n":9}, ...]
  rubric_version  text not null,
  primary key (hour, source, track, topic, rubric_version)
)

-- Manually entered events and survey figures.
events (id, happened_at, title, url)
survey_points (id, published_at, publisher, question, value, url)
```

No usernames, handles, or profile data are stored anywhere.

## 6. Dashboard

Single public page, mobile-friendly.

1. **Mood right now**: emotion mix for the last 24 hours, as the headline.
2. **Mood over time**: emotion share by day, with event markers (model launches, layoffs news, regulation).
3. **Mood by topic**: e.g. fear about jobs next to excitement about money.
4. **Using vs avoiding**: stance split over time.
5. **AI vs SI**: the two tracks side by side.
6. **By platform**: same emotions per source, labelled with each platform's skew.
7. **Rising words and emojis**: this week vs last week.
8. **Reality check**: survey figures next to the dashboard's numbers.
9. **About this data**: sources, sample sizes, method, limits. Always visible in the footer, with last-updated time.

Show sample size on every chart. Hide or grey out any slice with fewer than ~30 posts.

## 7. Architecture and stack

```
[cron: collectors] -> posts -> [cron: classifier] -> classifications
                                      |
                              [cron: aggregator] -> hourly_mood
                                                        |
                                             [API, read-only] -> [frontend]
```

**Suggested stack** (change if you prefer otherwise)

- Python 3.12 for collectors, classifier, aggregator
- FastAPI for a small read-only JSON API, with response caching
- Postgres
- Frontend: React + Vite, built to static files; a charting library (Recharts or ECharts)
- Later art layer: p5.js or canvas, reading `hourly_mood` through the same API

**Repo layout**

```
/collectors      one module per source + shared keyword config
/classifier      rubric, prompt, batch runner, test set
/aggregator      builds hourly_mood
/api             FastAPI app
/web             React frontend
/db              migrations
/scripts         one-off and backfill scripts
render.yaml      deployment blueprint
.env.example     all required keys, no values
```

## 8. Deployment on Render

Checked 2026-11-29; confirm on render.com/pricing.

- **Frontend**: static site (free, no spin-down).
- **API**: paid Starter web service. Free web services sleep after 15 minutes idle and take about a minute to wake, which is poor for a public dashboard.
- **Jobs**: one cron job service that runs collect -> classify -> aggregate hourly. Cron jobs bill per minute while running, with a $1/month minimum each, so prefer one job over three.
- **Database**: paid Postgres from day one. Free Postgres databases expire (reported as 30 days), which would destroy the history the art layer needs.
- Secrets in Render environment variables, never in the repo.
- Nightly database backup or export of `hourly_mood`.

Local development in VS Code with Docker Compose for Postgres and a `.env` file.

## 9. Art layer (later, but designed for now)

History cannot be backfilled, so `hourly_mood` is the art layer's contract from day one.

- Emotion mix -> color palette (fixed emotion-to-hue mapping, stored in config)
- Post volume -> density or scale
- Intensity -> contrast or motion
- Top emojis -> texture or particles
- Top keywords -> typography layer
- Topic -> spatial regions or fields

First art feature after v1: a **daily portrait**, one generated image per day from that day's 24 records, saved to a public archive.

## 10. Build phases

**Phase 0: Setup**
Repo, Docker Compose, migrations, `.env.example`, keyword config.

**Phase 1: One source end to end**
Bluesky collector -> classifier -> aggregator -> one chart on a local page. Build the 200-post test set here.

**Phase 2: v1 public**
Add YouTube and Hacker News. All nine dashboard panels. Deploy to Render. "About this data" page.

**Phase 3: Breadth**
GDELT, Wikipedia pageviews, events and survey panels, second language.

**Phase 4: Art**
Daily portrait generator and archive.

**Phase 5: If access is granted**
Google Trends API, Reddit.

## 11. Open decisions (owner to confirm)

Defaults below are assumed until changed.

1. **v1 sources**: Bluesky, YouTube, Hacker News. *(default)*
2. **Languages**: English only in v1, one more language in Phase 3. Which one?
3. **Commercial or not**: assumed non-commercial, no ads. This determines what Reddit and other terms allow.
4. **Budget**: assumed about $25/month hosting plus a capped classification spend. What is the cap?
5. **Classifier model**: which provider and model, and the monthly ceiling.
6. **Project name and domain.**

## 12. Risks

- **Representativeness**: posters are not the public. Mitigate with the scope statement, per-platform labels, and the survey panel.
- **API terms change**: keep collectors isolated so one source can be dropped without touching the rest.
- **Classifier drift**: rubric versioning plus the fixed test set.
- **Sarcasm and bots**: `is_about_ai` filter, intensity field, and per-source sampling limits reduce but do not remove this.
- **Cost creep**: hard caps on posts per source per hour and on any paid API.

## Sources checked

- X API pricing: https://docs.x.com/x-api/getting-started/pricing
- Google Trends API alpha: https://developers.google.com/search/apis/trends
- Reddit free tier and reported wind-down (third-party reports, unconfirmed): https://apiserpent.com/blog/free-reddit-api , https://www.xpoz.ai/blog/guides/reddit-api-pricing-tiers-and-alternatives/
- Render free tier and pricing: https://render.com/docs/faq , https://render.com/pricing
