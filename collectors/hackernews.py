"""Hacker News collector, via the Algolia search API.

Free, no key, no auth. Tech-professional skew - the dashboard labels it as such
(see common.config.SOURCE_LABELS).

Endpoint: https://hn.algolia.com/api/v1/search_by_date
`search_by_date` (not `search`) returns newest-first, which is what an hourly
incremental pull wants.
"""

from __future__ import annotations

import datetime as dt
import html
import re

import httpx

from collectors.base import CollectedPost, build_post
from common.config import settings
from common.keywords import SEARCH_QUERIES

API = "https://hn.algolia.com/api/v1/search_by_date"
SOURCE = "hackernews"

_TAG_RE = re.compile(r"<[^>]+>")


def _clean(raw: str) -> str:
    """HN comment bodies are HTML fragments. Strip tags, unescape entities."""
    if not raw:
        return ""
    text = raw.replace("<p>", "\n").replace("</p>", "")
    text = _TAG_RE.sub(" ", text)
    return html.unescape(text).strip()


def collect(since: dt.datetime, limit: int) -> list[CollectedPost]:
    """Comments and stories matching the search queries, posted after `since`."""
    st = settings()
    out: dict[str, CollectedPost] = {}
    since_ts = int(since.timestamp())
    # Split the budget across queries so one popular term can't crowd out the rest.
    per_query = max(10, limit // max(1, len(SEARCH_QUERIES)))

    with httpx.Client(timeout=20.0, headers={"User-Agent": st.user_agent}) as client:
        for query in SEARCH_QUERIES:
            if len(out) >= limit:
                break
            try:
                resp = client.get(
                    API,
                    params={
                        "query": query,
                        "tags": "(comment,story)",
                        "numericFilters": f"created_at_i>{since_ts}",
                        "hitsPerPage": min(per_query, 100),
                    },
                )
                resp.raise_for_status()
                hits = resp.json().get("hits", [])
            except (httpx.HTTPError, ValueError):
                # One bad query must not lose the other queries' results.
                continue

            for hit in hits:
                hid = hit.get("objectID")
                if not hid or hid in out:
                    continue
                text = _clean(hit.get("comment_text") or "") or (hit.get("title") or "")
                created = hit.get("created_at_i")
                if not text or not created:
                    continue
                post = build_post(
                    source=SOURCE,
                    source_id=hid,
                    created_at=dt.datetime.fromtimestamp(int(created), dt.UTC),
                    text=text,
                    engagement=hit.get("points"),
                    language=None,
                )
                if post:
                    out[hid] = post
                if len(out) >= limit:
                    break

    return list(out.values())
