-- Wikipedia pageviews: an ATTENTION signal, not an emotion one.
--
-- Everything else in this schema is a post that gets classified. This is not
-- that: nobody wrote anything, so there is no emotion, topic or stance to
-- read, and no classifier cost. It answers a question the rest of the
-- dashboard cannot - how many people went looking for AI topics - which is
-- the closest free proxy for public attention as opposed to public posting.
--
-- Kept in its own table rather than squeezed into `posts` because a row here
-- is a count for a day, not a thing somebody said. Putting it in `posts`
-- would mean every aggregate query had to remember to exclude it.
create table if not exists attention (
  id        bigserial primary key,
  project   text not null,          -- e.g. en.wikipedia
  article   text not null,          -- the page title, as the API spells it
  day       date not null,
  views     integer not null,
  -- The same (project, article, day) is re-fetched on every run because
  -- Wikipedia revises recent counts as it filters out automated traffic.
  -- Upsert on this key so a later, better number replaces an earlier one.
  unique (project, article, day)
);

create index if not exists attention_day_idx on attention (day desc);
