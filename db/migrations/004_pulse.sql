-- Rubric v2: the AI-written estimate, and language as an aggregate dimension.

-- How much a post READS as machine-written, 1-5, from style alone. A separate
-- question from is_about_ai, and deliberately nullable: every v1 row predates
-- the field, and writing a default would invent a measurement for 2,500 posts
-- nobody looked at.
alter table classifications add column if not exists ai_written smallint;

-- Language becomes a dimension of the aggregate, not just a filter.
--
-- Until now the aggregator kept English and discarded the rest, so there was
-- one series and its language was implicit. With Arabic in scope there are
-- two populations that should not be averaged into one number: "the mood"
-- across both would move whenever the mix of languages moved, which is a
-- fact about collection, not about anyone's feelings.
--
-- 'all' is a real stored rollup here, exactly as source/track/topic already
-- do it, so a reader can still ask for everything at once and the panels
-- that do not care about language keep working unchanged.
alter table hourly_mood add column if not exists language text not null default 'all';

-- Mean AI-written score for the slice, so the "is this bot noise?" question
-- can be asked of any cut of the data.
alter table hourly_mood add column if not exists avg_ai_written real;

-- The primary key has to grow with the new dimension, or the per-language
-- rows collide with the 'all' rollup and silently overwrite each other.
-- Dropping and recreating is safe: this table is rebuilt from classifications
-- by the aggregator, and the rubric version has changed anyway.
alter table hourly_mood drop constraint if exists hourly_mood_pkey;
alter table hourly_mood
  add constraint hourly_mood_pkey
  primary key (hour, source, track, topic, language, rubric_version);

create index if not exists hourly_mood_language_idx on hourly_mood (language);
