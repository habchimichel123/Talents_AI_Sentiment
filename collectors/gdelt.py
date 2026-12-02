"""GDELT collector: news headlines about AI.

Free, no key, no auth. Endpoint: https://api.gdeltproject.org/api/v2/doc/doc
Verified 2026-12-02.

WHAT THIS SOURCE IS, AND IS NOT. Every other source here is people talking.
This one is outlets publishing. It measures how the press frames AI, which is
a different quantity from how the public feels about it - related, probably
causally, but not interchangeable. It is included because that contrast is
worth seeing, and SOURCE_LABELS states it on the site so a reader cannot
mistake a headline count for public sentiment.

Two consequences of the API shape:

  - **Headlines only.** `artlist` returns no article body and no per-article
    tone, so the classified text is the title alone. Titles are written to be
    provocative, which plausibly biases this source toward stronger emotions
    than the articles under them. GDELT does publish aggregate tone via
    `mode=timelinetone`, but that is one number per time bucket, computed by
    GDELT's own lexicon, and mixing it with our rubric would put two
    incompatible measures on one axis. So we classify the titles with the
    same rubric as everything else and keep one scale.
  - **`seendate` is when GDELT indexed the article**, not when it was
    published. For an hourly dashboard the two are close, and the indexing
    time is arguably the better one anyway: it is when the headline entered
    circulation.

RATE LIMIT. One request every five seconds, and GDELT signals a breach in
TWO different ways, which is the trap here: sometimes HTTP 429, and
sometimes HTTP 200 with a plain-text sentence where the JSON should be. Both
were observed on 2026-12-02. A client that only calls raise_for_status()
treats the first as a hard failure; one that only parses JSON reports
"Expecting value: line 1 column 1" for the second. Either way the real cause
- "wait a moment" - is lost. Both are detected here and treated as the
retryable condition they are.

The penalty also outlasts a single interval: after a burst, several spaced
requests kept returning 429. So this backs off rather than retrying once.
"""

from __future__ import annotations

import datetime as dt
import logging
import time

import httpx

from collectors.base import CollectedPost, build_post
from common.config import settings

log = logging.getLogger("collectors.gdelt")

API = "https://api.gdeltproject.org/api/v2/doc/doc"
SOURCE = "gdelt"

# Seconds between requests. The documented limit is one per five seconds;
# the margin is because the limiter appears to count arrival time, not
# completion, so a burst of fast responses can still trip it.
THROTTLE_SECONDS = 6.0

# Few, broad queries rather than one per keyword: at six seconds apiece the
# request count is the binding cost, not the record count. OR grouping is
# supported, and `sourcelang:english` is applied server-side because the
# aggregator only reports English and a non-English headline would be spend
# with no effect on any published number.
QUERIES: tuple[str, ...] = (
    '("artificial intelligence" OR "AI safety" OR superintelligence OR AGI) sourcelang:english',
    '(ChatGPT OR "AI jobs" OR "AI regulation") sourcelang:english',
)

MAX_ATTEMPTS = 3
MAX_RECORDS = 75
# GDELT's `timespan` is coarse. 3h rather than 1h so an hourly run that fires
# late still sees everything; `since` filtering then happens locally.
TIMESPAN = "3h"


class GdeltThrottled(RuntimeError):
    """GDELT replied with its plain-text rate-limit notice."""


def _parse_seendate(value: object) -> dt.datetime | None:
    """`seendate` is compact ISO basic format: 20261202T021500Z."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return dt.datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.UTC)
    except ValueError:
        return None


def _decode(text: str) -> dict:
    """Parse a response body, distinguishing throttling from malformed JSON.

    GDELT answers a rate-limited request with HTTP 200 and a plain-text
    sentence. Left alone that surfaces as "Expecting value: line 1 column 1",
    which looks like a bug in us rather than a limit on them.
    """
    import json

    stripped = text.lstrip()
    if not stripped.startswith("{"):
        if "limit requests" in text or "one every" in text:
            raise GdeltThrottled(text.strip()[:160])
        raise ValueError(f"unexpected non-JSON reply: {text.strip()[:160]}")
    return json.loads(stripped)


def parse_articles(payload: dict, since: dt.datetime) -> list[CollectedPost]:
    """Turn one artlist response into posts, dropping anything before `since`.

    Split from the HTTP call so the parsing is testable without waiting out
    the throttle.
    """
    out: list[CollectedPost] = []
    articles = payload.get("articles")
    if not isinstance(articles, list):
        return out
    for article in articles:
        if not isinstance(article, dict):
            continue
        url = article.get("url")
        if not url:
            continue
        seen = _parse_seendate(article.get("seendate"))
        if seen is None or seen < since:
            continue
        post = build_post(
            source=SOURCE,
            source_id=url,
            created_at=seen,
            # Title only; see the module docstring.
            text=(article.get("title") or "").strip(),
            # Outlets have no engagement metric here, and inventing one from
            # domain popularity would be a different measurement entirely.
            engagement=None,
            # GDELT reports "English", not "en".
            language="en" if article.get("language") == "English" else None,
        )
        if post:
            out.append(post)
    return out


def _fetch(client: httpx.Client, query: str) -> dict | None:
    """One query, with backoff. None means "gave up, try next hour"."""
    for attempt in range(MAX_ATTEMPTS):
        if attempt:
            # Linear, not exponential: the limiter is a fixed interval, not a
            # congestion signal, so doubling just wastes the run's time.
            time.sleep(THROTTLE_SECONDS * (attempt + 1))
        try:
            resp = client.get(
                API,
                params={
                    "query": query,
                    "mode": "artlist",
                    "maxrecords": MAX_RECORDS,
                    "format": "json",
                    "timespan": TIMESPAN,
                    "sort": "datedesc",
                },
            )
            if resp.status_code == 429:
                raise GdeltThrottled("HTTP 429")
            resp.raise_for_status()
            return _decode(resp.text)
        except GdeltThrottled as exc:
            log.info("gdelt throttled (attempt %d/%d): %s", attempt + 1, MAX_ATTEMPTS, exc)
        except (httpx.HTTPError, ValueError) as exc:
            # A real failure: no point retrying a malformed query.
            log.warning("query %r failed: %s: %s", query, type(exc).__name__, exc)
            return None
    log.warning("gdelt still throttled after %d attempts; skipping query", MAX_ATTEMPTS)
    return None


def collect(since: dt.datetime, limit: int) -> list[CollectedPost]:
    """Recent English-language AI headlines seen after `since`."""
    st = settings()
    out: dict[str, CollectedPost] = {}

    with httpx.Client(timeout=30.0, headers={"User-Agent": st.user_agent}) as client:
        for i, query in enumerate(QUERIES):
            if len(out) >= limit:
                break
            if i:
                time.sleep(THROTTLE_SECONDS)
            payload = _fetch(client, query)
            if payload is None:
                continue

            for post in parse_articles(payload, since):
                # Syndicated stories appear under many domains with different
                # URLs; url is the only identity GDELT gives, so near
                # duplicates are expected and are left for the classifier and
                # the aggregate to absorb.
                out.setdefault(post.source_id, post)

    return list(out.values())[:limit]
