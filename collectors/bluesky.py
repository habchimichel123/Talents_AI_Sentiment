"""Bluesky collector. Two modes.

jetstream (default, NO credentials)
    Connects to the public Jetstream firehose for a fixed window each run and
    keeps the posts matching the keyword list. Free and open, but it only sees
    the window it is connected for, so it is a time-boxed sample of the hour
    rather than a complete one. Honest, and good enough for a mood share.

search (better recall, REQUIRES an app password)
    app.bsky.feed.searchPosts. Verified 2026-11-29: this endpoint returns
    403 Forbidden unauthenticated, even on public.api.bsky.app, so it needs a
    session token from com.atproto.server.createSession. Use a Bluesky APP
    PASSWORD, never the account password.

Privacy: both modes receive the author's DID, a stable user identifier. The
brief forbids storing user identifiers, so the DID is never persisted - it is
salted into a hash that forms `source_id`. That keeps the (source, source_id)
idempotency guarantee while making the author unrecoverable from our data.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json

import httpx
import websockets

from collectors.base import CollectedPost, build_post
from common.config import settings
from common.keywords import SEARCH_QUERIES

SOURCE = "bluesky"
JETSTREAM = "wss://jetstream2.us-east.bsky.network/subscribe"
AUTH_API = "https://bsky.social/xrpc"

# Fixed salt: stable across runs so the same post always hashes the same way
# (idempotency), but the DID cannot be read back out of the stored id.
_SALT = b"ai-mood/bluesky/v1"


def _opaque_id(did: str, rkey: str) -> str:
    return hashlib.sha256(_SALT + f"{did}/{rkey}".encode()).hexdigest()[:32]


def _parse_ts(raw: str | None, fallback: dt.datetime) -> dt.datetime:
    """Post timestamps are self-reported and sometimes absent or malformed."""
    if not raw:
        return fallback
    try:
        parsed = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return fallback
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.UTC)
    # Clients can post an absurd createdAt. Don't let one poison the time series.
    if parsed > fallback + dt.timedelta(hours=1) or parsed < fallback - dt.timedelta(days=7):
        return fallback
    return parsed


# --------------------------------------------------------------------------
# Jetstream mode
# --------------------------------------------------------------------------


async def _collect_jetstream(seconds: int, limit: int) -> list[CollectedPost]:
    url = f"{JETSTREAM}?wantedCollections=app.bsky.feed.post"
    out: dict[str, CollectedPost] = {}
    loop = asyncio.get_running_loop()
    deadline = loop.time() + seconds

    async with websockets.connect(url, max_size=2**20) as ws:
        while len(out) < limit:
            remaining = deadline - loop.time()
            if remaining <= 0:
                break
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
            except (TimeoutError, websockets.ConnectionClosed):
                break

            try:
                evt = json.loads(raw)
            except ValueError:
                continue

            commit = evt.get("commit") or {}
            if evt.get("kind") != "commit" or commit.get("operation") != "create":
                continue
            record = commit.get("record") or {}
            if record.get("$type") != "app.bsky.feed.post":
                continue

            text = record.get("text") or ""
            did = evt.get("did") or ""
            rkey = commit.get("rkey") or ""
            if not text or not did or not rkey:
                continue

            langs = record.get("langs") or []
            post = build_post(
                source=SOURCE,
                source_id=_opaque_id(did, rkey),
                created_at=_parse_ts(record.get("createdAt"), dt.datetime.now(dt.UTC)),
                text=text,
                engagement=None,  # the firehose sees the post before any likes
                language=langs[0][:8] if langs else None,
            )
            if post:
                out[post.source_id] = post

    return list(out.values())


# --------------------------------------------------------------------------
# Search mode (authenticated)
# --------------------------------------------------------------------------


def _create_session(client: httpx.Client, identifier: str, app_password: str) -> str:
    resp = client.post(
        f"{AUTH_API}/com.atproto.server.createSession",
        json={"identifier": identifier, "password": app_password},
    )
    resp.raise_for_status()
    token = resp.json().get("accessJwt")
    if not token:
        raise RuntimeError("createSession returned no accessJwt")
    return token


def _collect_search(since: dt.datetime, limit: int) -> list[CollectedPost]:
    st = settings()
    if not (st.bluesky_identifier and st.bluesky_app_password):
        raise RuntimeError(
            "BLUESKY_MODE=search needs BLUESKY_IDENTIFIER and BLUESKY_APP_PASSWORD "
            "(searchPosts returns 403 unauthenticated). Use BLUESKY_MODE=jetstream "
            "to run without credentials."
        )

    out: dict[str, CollectedPost] = {}
    per_query = max(10, limit // max(1, len(SEARCH_QUERIES)))
    now = dt.datetime.now(dt.UTC)

    with httpx.Client(timeout=20.0, headers={"User-Agent": st.user_agent}) as client:
        token = _create_session(client, st.bluesky_identifier, st.bluesky_app_password)
        headers = {"Authorization": f"Bearer {token}"}

        for query in SEARCH_QUERIES:
            if len(out) >= limit:
                break
            try:
                resp = client.get(
                    f"{AUTH_API}/app.bsky.feed.searchPosts",
                    params={
                        "q": query,
                        "limit": min(per_query, 100),
                        "sort": "latest",
                        "since": since.isoformat().replace("+00:00", "Z"),
                    },
                    headers=headers,
                )
                resp.raise_for_status()
                hits = resp.json().get("posts", [])
            except (httpx.HTTPError, ValueError):
                continue

            for hit in hits:
                uri = hit.get("uri") or ""
                record = hit.get("record") or {}
                did = (hit.get("author") or {}).get("did") or ""
                rkey = uri.rsplit("/", 1)[-1] if uri else ""
                text = record.get("text") or ""
                if not (text and did and rkey):
                    continue
                langs = record.get("langs") or []
                post = build_post(
                    source=SOURCE,
                    source_id=_opaque_id(did, rkey),
                    created_at=_parse_ts(record.get("createdAt"), now),
                    text=text,
                    engagement=(hit.get("likeCount") or 0) + (hit.get("repostCount") or 0),
                    language=langs[0][:8] if langs else None,
                )
                if post:
                    out[post.source_id] = post
                if len(out) >= limit:
                    break

    return list(out.values())


def collect(since: dt.datetime, limit: int) -> list[CollectedPost]:
    st = settings()
    if st.bluesky_mode == "search":
        return _collect_search(since, limit)
    return asyncio.run(_collect_jetstream(st.bluesky_sample_seconds, limit))
