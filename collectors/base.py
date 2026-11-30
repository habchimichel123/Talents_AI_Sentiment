"""Shared collector contract.

Every collector yields CollectedPost objects and nothing else. Writing to the
database happens here, once, so a new source cannot invent its own insert
semantics or forget the idempotency guard.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Iterable
from dataclasses import dataclass

from psycopg.rows import dict_row

from common.config import settings
from common.db import conn
from common.keywords import match_track

log = logging.getLogger("collectors.base")


@dataclass(slots=True)
class CollectedPost:
    source: str
    source_id: str          # the platform's own id; (source, source_id) is unique
    created_at: dt.datetime  # tz-aware
    text: str
    track: str              # ai | si
    engagement: int | None = None
    language: str | None = None

    def __post_init__(self) -> None:
        if self.created_at.tzinfo is None:
            raise ValueError(f"{self.source}:{self.source_id} created_at must be tz-aware")
        if self.track not in ("ai", "si"):
            raise ValueError(f"bad track {self.track!r}")


def build_post(
    *,
    source: str,
    source_id: str,
    created_at: dt.datetime,
    text: str,
    engagement: int | None = None,
    language: str | None = None,
) -> CollectedPost | None:
    """Make a CollectedPost, or None if the text matches no keyword.

    Centralising the keyword gate here means every source applies the same
    one, and the `track` tag can never drift between collectors.
    """
    text = (text or "").strip()
    if not text:
        return None
    track = match_track(text)
    if track is None:
        return None
    return CollectedPost(
        source=source,
        source_id=str(source_id),
        created_at=created_at,
        text=text[: settings().max_text_chars],
        track=track,
        engagement=engagement,
        language=language,
    )


def save(posts: Iterable[CollectedPost]) -> tuple[int, int]:
    """Insert posts, ignoring ones already stored. Returns (seen, inserted).

    `on conflict do nothing` on the (source, source_id) unique index is what
    makes re-running an hour safe, which section 3 of the brief requires.
    """
    rows = [
        (
            p.source,
            p.source_id,
            p.created_at,
            p.track,
            p.language,
            p.text,
            p.engagement,
        )
        for p in posts
    ]
    if not rows:
        return (0, 0)

    with conn() as c, c.cursor(row_factory=dict_row) as cur:
        cur.executemany(
            """
            insert into posts
                (source, source_id, created_at, track, language, text, engagement)
            values (%s, %s, %s, %s, %s, %s, %s)
            on conflict (source, source_id) do nothing
            """,
            rows,
        )
        inserted = cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
    return (len(rows), inserted)


def record_run(
    source: str,
    *,
    started_at: dt.datetime,
    seen: int,
    new: int,
    ok: bool,
    detail: str = "",
) -> None:
    """Log the run, so the dashboard footer can show real freshness per source.

    Never raises. This is called from the collector error handler, so if it
    threw on its own it would convert one source's failure into a crash of the
    whole pipeline - exactly the case it exists to record. Bookkeeping must not
    be able to take down the work it is bookkeeping for.
    """
    try:
        with conn() as c:
            c.execute(
                """
                insert into collector_runs
                    (source, started_at, finished_at, posts_seen, posts_new, ok, detail)
                values (%s, %s, now(), %s, %s, %s, %s)
                """,
                (source, started_at, seen, new, ok, detail[:2000]),
            )
    except Exception as exc:  # noqa: BLE001 - bookkeeping is best-effort
        log.warning("could not record %s run: %s: %s", source, type(exc).__name__, exc)


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)
