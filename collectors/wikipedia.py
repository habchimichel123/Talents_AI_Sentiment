"""Wikipedia pageviews: how many people went looking up AI topics.

Free, no key, no auth. Wikimedia REST API, verified 2026-12-02:
https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/...

This collector is deliberately NOT in COLLECTORS and yields no CollectedPost.
Nobody wrote anything here, so there is no emotion, topic or stance to read
and no classifier cost. It measures attention, not sentiment, and it answers
something the rest of the dashboard structurally cannot: the posting sources
only ever show you people who chose to post. A pageview is a person who went
looking and said nothing.

Reading it honestly:

  - Attention is not interest and not approval. A spike means a lot of people
    looked something up, which is as consistent with alarm as with
    enthusiasm. Set next to the emotion panels it is context, not a
    corroborating measure, and the panel says so.
  - Counts are DAILY, not hourly, and lag by roughly a day. The most recent
    day present is usually yesterday.
  - Wikipedia revises recent counts as it reclassifies automated traffic, so
    every run re-fetches the whole window and upserts. A number that changes
    after the fact is the API being careful, not us being wrong.
  - `all-agents` includes spiders. `user` excludes them and is what we ask
    for, because bot traffic is not public attention.
"""

from __future__ import annotations

import datetime as dt
import logging

import httpx

from common.config import settings
from common.db import conn

log = logging.getLogger("collectors.wikipedia")

API = (
    "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"
    "{project}/all-access/user/{article}/daily/{start}/{end}"
)
PROJECT = "en.wikipedia"

# Hand-picked, and the choice is a judgement that shapes the panel: these are
# the pages a non-specialist reaches for. Deep technical pages would measure
# researchers, not the public. Titles must match Wikipedia's exact spelling,
# underscores included, or the API returns 404 for that article alone.
ARTICLES: tuple[str, ...] = (
    "Artificial_intelligence",
    "Artificial_general_intelligence",
    "Large_language_model",
    "ChatGPT",
    "Existential_risk_from_artificial_intelligence",
    "AI_safety",
    "Technological_singularity",
)

# Re-fetch this many days every run, so revised counts land.
WINDOW_DAYS = 14


def _parse_timestamp(value: object) -> dt.date | None:
    """Timestamps come back as YYYYMMDD00 - a day with a zero hour glued on."""
    if not isinstance(value, str) or len(value) < 8:
        return None
    try:
        return dt.datetime.strptime(value[:8], "%Y%m%d").date()
    except ValueError:
        return None


def parse_pageviews(payload: object) -> list[tuple[str, str, dt.date, int]]:
    """Turn one article response into (project, article, day, views) rows.

    Split from the HTTP call so it is testable offline.
    """
    out: list[tuple[str, str, dt.date, int]] = []
    if not isinstance(payload, dict):
        return out
    items = payload.get("items")
    if not isinstance(items, list):
        return out
    for item in items:
        if not isinstance(item, dict):
            continue
        day = _parse_timestamp(item.get("timestamp"))
        views = item.get("views")
        article = item.get("article")
        project = item.get("project")
        if day is None or article is None or project is None:
            continue
        if not isinstance(views, int) or views < 0:
            continue
        out.append((project, article, day, views))
    return out


def save(rows: list[tuple[str, str, dt.date, int]]) -> int:
    """Upsert, because Wikipedia revises recent days."""
    if not rows:
        return 0
    with conn() as c, c.cursor() as cur:
        cur.executemany(
            """
            insert into attention (project, article, day, views)
            values (%s, %s, %s, %s)
            on conflict (project, article, day)
            do update set views = excluded.views
            """,
            rows,
        )
    return len(rows)


def collect(days: int = WINDOW_DAYS) -> dict:
    """Fetch and store the last `days` of pageviews for every tracked page."""
    st = settings()
    # End yesterday: today's count is partial and would draw a cliff at the
    # right-hand edge of the chart that looks like collapsing interest.
    end = dt.date.today() - dt.timedelta(days=1)
    start = end - dt.timedelta(days=days)
    rows: list[tuple[str, str, dt.date, int]] = []
    failed: list[str] = []

    with httpx.Client(timeout=20.0, headers={"User-Agent": st.user_agent}) as client:
        for article in ARTICLES:
            url = API.format(
                project=PROJECT,
                article=article,
                start=start.strftime("%Y%m%d"),
                end=end.strftime("%Y%m%d"),
            )
            try:
                resp = client.get(url)
                if resp.status_code == 404:
                    # A renamed or deleted page. Worth a warning rather than a
                    # failure: the other articles are still good, and a silent
                    # zero would read as "nobody looked this up".
                    log.warning("no pageview data for %s (404) - renamed?", article)
                    failed.append(article)
                    continue
                resp.raise_for_status()
                payload = resp.json()
            except (httpx.HTTPError, ValueError) as exc:
                log.warning("%s failed: %s: %s", article, type(exc).__name__, exc)
                failed.append(article)
                continue
            rows.extend(parse_pageviews(payload))

    saved = save(rows)
    return {
        "articles": len(ARTICLES),
        "failed": failed,
        "rows": saved,
        "from": start.isoformat(),
        "to": end.isoformat(),
    }
