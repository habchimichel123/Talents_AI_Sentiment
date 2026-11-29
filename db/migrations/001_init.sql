-- AI Mood: initial schema.
-- Aggregates (hourly_mood) are permanent; raw post text is transient.

create table if not exists posts (
  id            bigserial primary key,
  source        text        not null,   -- bluesky | youtube | hackernews
  source_id     text        not null,   -- the platform's own id
  created_at    timestamptz not null,   -- when it was posted
  collected_at  timestamptz not null default now(),
  track         text        not null,   -- ai | si
  language      text,
  text          text,                   -- nulled by the 30-day purge
  engagement    int,
  text_purged   boolean     not null default false,
  unique (source, source_id)
);

-- The classifier picks up work with: where not text_purged and no classification
-- for the current rubric. This index keeps that scan cheap.
create index if not exists posts_created_at_idx   on posts (created_at desc);
create index if not exists posts_source_track_idx on posts (source, track, created_at desc);

create table if not exists classifications (
  post_id        bigint      not null references posts(id) on delete cascade,
  rubric_version text        not null,
  classified_at  timestamptz not null default now(),
  is_about_ai    boolean     not null,
  emotion        text,
  emotion_2      text,
  topics         text[]      not null default '{}',
  stance         text,
  intensity      smallint,
  emojis         text[]      not null default '{}',
  keywords       text[]      not null default '{}',
  primary key (post_id, rubric_version)
);

create index if not exists classifications_rubric_idx on classifications (rubric_version);

-- One row per hour x source x track x topic. NEVER deleted: this is the
-- contract the art layer reads, and history cannot be backfilled.
create table if not exists hourly_mood (
  hour           timestamptz not null,
  source         text        not null,   -- a source name, or 'all'
  track          text        not null,   -- ai | si | all
  topic          text        not null,   -- a topic name, or 'all'
  post_count     int         not null,
  emotion_counts jsonb       not null,
  stance_counts  jsonb       not null,
  avg_intensity  real,
  top_emojis     jsonb       not null default '[]',
  top_keywords   jsonb       not null default '[]',
  rubric_version text        not null,
  built_at       timestamptz not null default now(),
  primary key (hour, source, track, topic, rubric_version)
);

create index if not exists hourly_mood_hour_idx on hourly_mood (hour desc);

-- Manually curated context for the dashboard.
create table if not exists events (
  id          bigserial primary key,
  happened_at timestamptz not null,
  title       text not null,
  url         text
);

create table if not exists survey_points (
  id           bigserial primary key,
  published_at date not null,
  publisher    text not null,
  question     text not null,
  value        real not null,     -- percent, 0-100
  url          text
);

-- Classification spend, appended per API call. The cost governor sums the
-- current calendar month and refuses to start a run past the cap.
create table if not exists api_spend (
  id                bigserial primary key,
  occurred_at       timestamptz not null default now(),
  model             text not null,
  input_tokens      int  not null default 0,
  cache_read_tokens int  not null default 0,
  cache_creation_tokens int not null default 0,
  output_tokens     int  not null default 0,
  usd               numeric(12,6) not null,
  note              text
);

create index if not exists api_spend_occurred_idx on api_spend (occurred_at desc);

-- Per-source collector bookkeeping, for idempotency and for the
-- "last updated" line the dashboard footer must show.
create table if not exists collector_runs (
  id            bigserial primary key,
  source        text not null,
  started_at    timestamptz not null default now(),
  finished_at   timestamptz,
  posts_seen    int not null default 0,
  posts_new     int not null default 0,
  ok            boolean,
  detail        text
);

create index if not exists collector_runs_source_idx on collector_runs (source, started_at desc);
