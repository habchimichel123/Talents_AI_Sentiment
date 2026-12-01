"""Reddit collector, via the official OAuth API.

Anonymous access is gone. Verified 2026-11-30: `www.reddit.com/search.json`
and `/r/<sub>/new.json` both return 403 with a "blocked ... network security"
body, regardless of User-Agent. The old trick of appending `.json` to any URL
no longer works, so this collector requires app credentials.

Auth is the application-only `client_credentials` grant: no user account is
involved and nothing is posted or read on anyone's behalf. Create a "script"
app at reddit.com/prefs/apps to get the id and secret.

Two consequences of Reddit's API worth knowing, both visible in the dashboard:

  - **Submissions, not comments.** Reddit's search endpoint indexes posts
    only; there is no official comment search. This source therefore measures
    what people *post* about AI, not how they argue about it in threads -
    closer to Hacker News stories than to YouTube comments. SOURCE_LABELS
    says so.
  - **No exact timestamp filter.** Search takes a coarse `t` window
    (hour/day/week), not an epoch cutoff, so this asks for `t=day` and
    filters on `created_utc` locally. A cron run that fires late therefore
    still sees everything it should, where `t=hour` would silently lose posts.

Privacy: `source_id` is Reddit's own base-36 post id (e.g. "1abc2de"), which
is opaque and carries no identity. `author` is never read, so no usernames
enter the database. Unlike Bluesky's DIDs, nothing needs hashing here.
"""

from __future__ import annotations

import datetime as dt
import logging

import httpx

from collectors.base import CollectedPost, build_post
from common.config import settings
from common.keywords import SEARCH_QUERIES

log = logging.getLogger("collectors.reddit")

TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
# Bearer-token requests go to oauth.reddit.com. Sending them to www.reddit.com
# returns 403 even with a valid token.
API = "https://oauth.reddit.com/search"
SOURCE = "reddit"

# Reddit caps `limit` at 100 per request.
MAX_PER_REQUEST = 100
# Rate limit is ~100 requests/minute per OAuth client. One token call plus a
# handful of searches per hourly run is nowhere near it, so no throttling here.


class RedditAuthError(RuntimeError):
    """Credentials were rejected. Distinct from a transient HTTP failure, so
    the caller can tell "fix the secret" from "try again next hour"."""


def _token(client: httpx.Client, client_id: str, client_secret: str) -> str:
    """Fetch an application-only bearer token.

    These expire after an hour and have no refresh token, but each pipeline
    run is a fresh process making one request, so there is nothing to cache
    and nothing to refresh.
    """
    resp = client.post(
        TOKEN_URL,
        auth=(client_id, client_secret),
        data={"grant_type": "client_credentials"},
    )
    if resp.status_code in (401, 403):
        raise RedditAuthError(
            f"Reddit rejected the credentials ({resp.status_code}). Check "
            "REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET against the app at "
            "reddit.com/prefs/apps, and that it is a 'script' app (installed "
            "apps have no secret and cannot use this grant)."
        )
    resp.raise_for_status()
    token = resp.json().get("access_token")
    if not token:
        raise RedditAuthError("Reddit returned no access_token in its response")
    return token


def _text_of(data: dict) -> str:
    """Title plus body. A link post has no body, and its title is the content.

    Joined with a newline rather than a space so the classifier sees the
    title as its own line; Reddit titles are often the whole opinion and the
    body a link dump.
    """
    title = (data.get("title") or "").strip()
    body = (data.get("selftext") or "").strip()
    if body in ("[removed]", "[deleted]"):
        body = ""
    return f"{title}\n{body}".strip() if body else title


def _parse_created(data: dict) -> dt.datetime | None:
    """`created_utc` is an epoch float. Absent or malformed means skip the
    post rather than guess a time, since the hour it lands in is the whole
    point of the record."""
    raw = data.get("created_utc")
    if raw is None:
        return None
    try:
        return dt.datetime.fromtimestamp(float(raw), dt.UTC)
    except (TypeError, ValueError, OSError):
        return None


def parse_listing(payload: dict, since: dt.datetime) -> list[CollectedPost]:
    """Turn one search response into posts, dropping anything before `since`.

    Split out from the HTTP call so it can be tested without a network or
    credentials - which matters here, because the credentials are the user's
    and CI is the first place this runs for real.
    """
    out: list[CollectedPost] = []
    children = (payload.get("data") or {}).get("children") or []
    for child in children:
        data = child.get("data") or {}
        post_id = data.get("id")
        if not post_id:
            continue
        created = _parse_created(data)
        # Reddit's `t` window is coarse, so the cutoff is enforced here.
        if created is None or created < since:
            continue
        post = build_post(
            source=SOURCE,
            source_id=post_id,
            created_at=created,
            text=_text_of(data),
            engagement=data.get("score"),
            # Left to the classifier, which detects language and backfills it.
            language=None,
        )
        if post:
            out.append(post)
    return out


def configured() -> bool:
    """Whether credentials exist for this collector.

    The pipeline skips an unconfigured collector instead of recording a failed
    run. That distinction matters: a failure row makes `/api/meta` report the
    source as broken, which is a claim about Reddit being down rather than
    about us not having signed up yet.
    """
    st = settings()
    return bool(st.reddit_client_id and st.reddit_client_secret)


def collect(since: dt.datetime, limit: int) -> list[CollectedPost]:
    """Submissions matching the shared search queries, posted after `since`."""
    st = settings()
    if not st.reddit_client_id or not st.reddit_client_secret:
        raise RuntimeError(
            "REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET are not set. Create a "
            "'script' app at reddit.com/prefs/apps, or remove reddit from "
            "COLLECTORS in scripts/run_pipeline.py. Reddit has no anonymous "
            "mode: its public .json endpoints return 403."
        )

    out: dict[str, CollectedPost] = {}
    # Split the budget across queries so one popular term cannot crowd out
    # the rest - same reasoning as the Hacker News collector.
    per_query = max(10, limit // max(1, len(SEARCH_QUERIES)))

    with httpx.Client(timeout=20.0, headers={"User-Agent": st.user_agent}) as client:
        token = _token(client, st.reddit_client_id, st.reddit_client_secret)
        auth_headers = {"Authorization": f"Bearer {token}"}

        for query in SEARCH_QUERIES:
            if len(out) >= limit:
                break
            try:
                resp = client.get(
                    API,
                    headers=auth_headers,
                    params={
                        "q": query,
                        "sort": "new",
                        "type": "link",
                        "t": "day",
                        "limit": min(per_query, MAX_PER_REQUEST),
                        # Without this, Reddit HTML-escapes &, < and > in text.
                        "raw_json": 1,
                    },
                )
                resp.raise_for_status()
                payload = resp.json()
            except (httpx.HTTPError, ValueError) as exc:
                # One bad query must not lose the other queries' results.
                log.warning("query %r failed: %s: %s", query, type(exc).__name__, exc)
                continue

            for post in parse_listing(payload, since):
                if post.source_id not in out:
                    out[post.source_id] = post

    return list(out.values())[:limit]
