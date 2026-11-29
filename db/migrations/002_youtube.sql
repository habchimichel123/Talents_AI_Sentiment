-- YouTube video id cache.
--
-- Quota arithmetic (free tier is 10,000 units/day):
--   search.list         = 100 units per call
--   commentThreads.list =   1 unit per call
-- So searching is ~100x the cost of reading comments. We search a couple of
-- queries per run, remember the video ids here, and spend the rest of the
-- quota pulling comments from videos we already know about.

create table if not exists youtube_videos (
  video_id        text primary key,
  title           text,
  channel_title   text,       -- channel, not a person; no individual user data
  published_at    timestamptz,
  first_seen_at   timestamptz not null default now(),
  last_polled_at  timestamptz,
  poll_count      int not null default 0,
  -- Set when a video stops yielding new comments, so we stop spending
  -- quota on it.
  exhausted       boolean not null default false
);

create index if not exists youtube_videos_poll_idx
  on youtube_videos (exhausted, last_polled_at nulls first);
