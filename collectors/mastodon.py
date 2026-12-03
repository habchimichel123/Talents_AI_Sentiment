"""Mastodon collector, via public hashtag timelines.

Free, no key, no account. Verified 2026-12-02 against mastodon.social:

  - `/api/v1/timelines/tag/<tag>` works unauthenticated. This is the one we
    can use.
  - `/api/v2/search?type=statuses` returns 200 with an EMPTY statuses array
    unauthenticated. It looks like it worked, which is the dangerous kind of
    failure: a collector built on it would report success and collect zero
    forever.
  - `/api/v1/timelines/public` returns 422 "This method requires an
    authenticated user".

What that means for the data, and why SOURCE_LABELS says so: a hashtag
timeline contains only posts whose author chose to tag them. People writing
about AI without a hashtag are invisible here, and hashtag use skews toward
broadcasting rather than conversation. This is a narrower slice than the
Bluesky firehose, not a comparable one.

Federation note: an instance's tag timeline includes posts it has federated
from elsewhere, so two instances overlap. Deduplication is on the status
`uri`, which is the post's global identity, rather than `id`, which is local
to the instance that served it - the same post seen via two instances has two
different `id`s and one `uri`. Verified: the same status appeared on both
mastodon.social and fosstodon.org with identical `uri`.

Privacy: no account fields are read. Mastodon returns a full `account` object
on every status; nothing here touches it.
"""

from __future__ import annotations

import datetime as dt
import html
import logging
import re

import httpx

from collectors.base import CollectedPost, build_post
from common.config import settings

log = logging.getLogger("collectors.mastodon")

SOURCE = "mastodon"

# Several instances, because any one of them is a community with its own
# character and because a single instance is a single point of failure. These
# are large, long-running, open-registration-ish general instances.
# Verified unauthenticated on 2026-12-02. Instances differ in whether they
# allow anonymous timeline reads at all: mstdn.social, infosec.exchange and
# mstdn.party each returned 422 "requires an authenticated user" for the same
# request these three answered with 200. That is a per-instance policy, not a
# Mastodon version difference, and it can change either way - which is the
# main reason to read from several.
INSTANCES: tuple[str, ...] = (
    "mastodon.social",
    "fosstodon.org",
    "mas.to",
    "hachyderm.io",
)

# Hashtags, not search terms: this endpoint matches tags only, so the shared
# SEARCH_QUERIES (which contain spaces and phrases) do not apply. Keep these
# aligned in spirit with common.keywords; the keyword gate still runs on the
# text afterwards, so an off-topic tagged post is still dropped.
TAGS: tuple[str, ...] = (
    # Arabic hashtags first: they are rarer, and the per-request budget is
    # split evenly, so putting them after the English ones would mean they
    # are the first to be cut when the limit is reached.
    "الذكاء_الاصطناعي",
    "ai",
    "artificialintelligence",
    "chatgpt",
    "llm",
    "agi",
    "aisafety",
)

MAX_PER_REQUEST = 40  # Mastodon caps tag timelines at 40

# Hashtag timelines carry a lot of broadcast spam - crypto, SEO, dropshipping -
# whose signature is tag stuffing: a dozen tags attached to one sentence so it
# lands in every timeline at once. Observed live on 2026-12-02. The classifier
# would catch most of it via is_about_ai, but only after we had paid to
# classify it, and anything it missed would be counted as a person's opinion.
# A crude cap is worth more here than a clever filter: a human writing about
# AI rarely needs more than a handful of tags.
MAX_TAGS = 6

# Languages the aggregator reports. A post DECLARED as something else is
# spend with no possible effect on any published number, so it is dropped at
# collection. Posts with no declared language are kept, because the
# classifier detects and backfills it - dropping those would silently lose
# posts from clients that do not set the field.
LANGUAGES = ("en", "ar")

_TAG_RE = re.compile(r"<[^>]+>")


def _clean(raw: str) -> str:
    """Status content is an HTML fragment. Strip tags, unescape entities.

    Paragraph and line breaks become newlines first, so sentences do not run
    together into one word when the tags are removed.
    """
    if not raw:
        return ""
    text = raw.replace("</p>", "\n").replace("<br>", "\n").replace("<br />", "\n")
    text = _TAG_RE.sub(" ", text)
    return html.unescape(text).strip()


def _parse_created(value: object) -> dt.datetime | None:
    """`created_at` is ISO 8601 with a Z suffix. Absent or malformed means
    skip the post rather than guess a time."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_timeline(payload: object, since: dt.datetime) -> list[CollectedPost]:
    """Turn one tag-timeline response into posts, dropping anything before
    `since`. Split from the HTTP call so it can be tested offline."""
    out: list[CollectedPost] = []
    if not isinstance(payload, list):
        return out
    for status in payload:
        if not isinstance(status, dict):
            continue
        # A boost carries the original post in `reblog`; counting it would
        # double-count that post's text under a second id.
        if status.get("reblog"):
            continue
        uri = status.get("uri")
        if not uri:
            continue
        created = _parse_created(status.get("created_at"))
        if created is None or created < since:
            continue
        language = status.get("language") or None
        if language and not any(language.startswith(x) for x in LANGUAGES):
            continue
        tags = status.get("tags")
        if isinstance(tags, list) and len(tags) > MAX_TAGS:
            continue
        post = build_post(
            source=SOURCE,
            source_id=uri,
            created_at=created,
            text=_clean(status.get("content") or ""),
            # favourites + boosts: the closest analogue to the other sources'
            # engagement number.
            engagement=(status.get("favourites_count") or 0)
            + (status.get("reblogs_count") or 0),
            # Mastodon reports a per-status language, set by the author or
            # their client. Trust it when present; the classifier backfills
            # the rest.
            language=language,
        )
        if post:
            out.append(post)
    return out


def collect(since: dt.datetime, limit: int) -> list[CollectedPost]:
    """Tagged public statuses from several instances, posted after `since`."""
    st = settings()
    out: dict[str, CollectedPost] = {}
    pairs = [(host, tag) for host in INSTANCES for tag in TAGS]
    per_request = max(5, min(MAX_PER_REQUEST, limit // max(1, len(pairs)) + 5))

    with httpx.Client(timeout=20.0, headers={"User-Agent": st.user_agent}) as client:
        for host, tag in pairs:
            if len(out) >= limit:
                break
            try:
                resp = client.get(
                    f"https://{host}/api/v1/timelines/tag/{tag}",
                    params={"limit": per_request},
                )
                resp.raise_for_status()
                payload = resp.json()
            except (httpx.HTTPError, ValueError) as exc:
                # One instance being down or rate-limiting must not lose the
                # others; this is the main reason for using more than one.
                log.warning(
                    "%s #%s failed: %s: %s", host, tag, type(exc).__name__, exc
                )
                continue

            for post in parse_timeline(payload, since):
                # Keyed on uri, so the same federated status collected from
                # two instances is stored once.
                out.setdefault(post.source_id, post)

    return list(out.values())[:limit]
