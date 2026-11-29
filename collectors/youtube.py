"""YouTube collector, via the official Data API v3.

Quota is the whole design constraint. The free tier is 10,000 units/day:

    search.list          100 units   (expensive - finds new videos)
    commentThreads.list    1 unit    (cheap - reads comments)

Running hourly gives ~416 units/hour. So each run does a small number of
searches, caches the video ids it found in `youtube_videos`, and spends the rest
of its budget reading comments from videos it already knows. That is the
"cache video IDs" instruction in the brief, made concrete.

What is stored: comment text, the comment id, its timestamp, and its like
count. Not the author's name, channel, or avatar - `channel_title` on the
video row is the publishing channel, not a commenter.
"""

from __future__ import annotations

import datetime as dt
import html
import logging

import httpx

from collectors.base import CollectedPost, build_post
from common.config import settings
from common.db import conn
from common.keywords import SEARCH_QUERIES

log = logging.getLogger("collectors.youtube")

API = "https://www.googleapis.com/youtube/v3"
SOURCE = "youtube"

# Per-run quota budget. 2 searches (200) + ~150 comment pages, comfortably
# inside 10,000/day when run hourly with headroom for retries.
SEARCHES_PER_RUN = 2
COMMENT_CALLS_PER_RUN = 60
VIDEOS_PER_SEARCH = 25


class QuotaExceeded(RuntimeError):
    """The daily quota is gone. Not a bug; wait for the Pacific-time reset."""


def _get(client: httpx.Client, path: str, params: dict) -> dict:
    resp = client.get(f"{API}/{path}", params=params)
    if resp.status_code == 403:
        body = resp.text.lower()
        if "quota" in body:
            raise QuotaExceeded("youtube daily quota exhausted")
    resp.raise_for_status()
    return resp.json()


def _discover_videos(client: httpx.Client, key: str, since: dt.datetime) -> int:
    """Search for recent videos on a rotating subset of queries. Returns new ids."""
    # Rotate which queries get the expensive search calls, by hour, so over a
    # day every query is covered without exceeding the budget in any one run.
    hour = dt.datetime.now(dt.UTC).hour
    chosen = [
        SEARCH_QUERIES[(hour * SEARCHES_PER_RUN + i) % len(SEARCH_QUERIES)]
        for i in range(SEARCHES_PER_RUN)
    ]

    rows: list[tuple] = []
    for query in chosen:
        try:
            data = _get(
                client,
                "search",
                {
                    "key": key,
                    "part": "snippet",
                    "q": query,
                    "type": "video",
                    "order": "date",
                    "maxResults": VIDEOS_PER_SEARCH,
                    "publishedAfter": since.isoformat().replace("+00:00", "Z"),
                    "relevanceLanguage": "en",
                },
            )
        except QuotaExceeded:
            raise
        except httpx.HTTPError as exc:
            log.warning("search %r failed: %s", query, exc)
            continue

        for item in data.get("items", []):
            vid = (item.get("id") or {}).get("videoId")
            snippet = item.get("snippet") or {}
            if not vid:
                continue
            published = snippet.get("publishedAt")
            rows.append(
                (
                    vid,
                    html.unescape(snippet.get("title") or "")[:300],
                    html.unescape(snippet.get("channelTitle") or "")[:200],
                    published,
                )
            )

    if not rows:
        return 0

    with conn() as c, c.cursor() as cur:
        cur.executemany(
            """
            insert into youtube_videos (video_id, title, channel_title, published_at)
            values (%s, %s, %s, %s)
            on conflict (video_id) do nothing
            """,
            rows,
        )
        return max(cur.rowcount, 0)


def _videos_to_poll(limit: int) -> list[dict]:
    """Least-recently-polled live videos first."""
    with conn() as c:
        return list(
            c.execute(
                """
                select video_id, title from youtube_videos
                where not exhausted
                order by last_polled_at nulls first, first_seen_at desc
                limit %s
                """,
                (limit,),
            ).fetchall()
        )


def _mark_polled(video_id: str, *, exhausted: bool) -> None:
    with conn() as c:
        c.execute(
            """
            update youtube_videos
               set last_polled_at = now(),
                   poll_count = poll_count + 1,
                   exhausted = %s
             where video_id = %s
            """,
            (exhausted, video_id),
        )


def collect(since: dt.datetime, limit: int) -> list[CollectedPost]:
    st = settings()
    if not st.youtube_api_key:
        raise RuntimeError(
            "YOUTUBE_API_KEY is not set. Create one at console.cloud.google.com "
            "(enable 'YouTube Data API v3'), or remove youtube from the pipeline."
        )

    out: dict[str, CollectedPost] = {}
    headers = {"User-Agent": st.user_agent}

    with httpx.Client(timeout=20.0, headers=headers) as client:
        try:
            found = _discover_videos(client, st.youtube_api_key, since)
            log.info("discovered %d new videos", found)
        except QuotaExceeded:
            log.warning("quota gone during discovery; reading cached videos only")

        # Video titles are themselves AI talk worth counting.
        for video in _videos_to_poll(COMMENT_CALLS_PER_RUN):
            if len(out) >= limit:
                break
            title_post = build_post(
                source=SOURCE,
                source_id=f"title:{video['video_id']}",
                created_at=dt.datetime.now(dt.UTC),
                text=video["title"] or "",
            )
            if title_post:
                out[title_post.source_id] = title_post

            try:
                data = _get(
                    client,
                    "commentThreads",
                    {
                        "key": st.youtube_api_key,
                        "part": "snippet",
                        "videoId": video["video_id"],
                        "order": "time",
                        "maxResults": 100,
                        "textFormat": "plainText",
                    },
                )
            except QuotaExceeded:
                log.warning("quota gone; stopping with %d posts", len(out))
                break
            except httpx.HTTPError as exc:
                # 403 with comments disabled, or 404 for a deleted video.
                log.debug("commentThreads %s failed: %s", video["video_id"], exc)
                _mark_polled(video["video_id"], exhausted=True)
                continue

            items = data.get("items", [])
            matched_any = False
            for item in items:
                top = (
                    ((item.get("snippet") or {}).get("topLevelComment") or {}).get(
                        "snippet"
                    )
                    or {}
                )
                cid = (
                    ((item.get("snippet") or {}).get("topLevelComment") or {}).get("id")
                    or item.get("id")
                )
                text = top.get("textDisplay") or top.get("textOriginal") or ""
                published = top.get("publishedAt")
                if not (cid and text and published):
                    continue
                try:
                    created = dt.datetime.fromisoformat(published.replace("Z", "+00:00"))
                except ValueError:
                    continue
                post = build_post(
                    source=SOURCE,
                    source_id=cid,
                    created_at=created,
                    text=html.unescape(text),
                    engagement=top.get("likeCount"),
                )
                if post:
                    out[post.source_id] = post
                    matched_any = True
                if len(out) >= limit:
                    break

            # A video whose comments never match the keywords is not worth
            # more quota.
            _mark_polled(
                video["video_id"],
                exhausted=bool(items) and not matched_any and len(items) >= 50,
            )

    return list(out.values())
