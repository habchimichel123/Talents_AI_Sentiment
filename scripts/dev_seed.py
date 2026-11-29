"""LOCAL DEV ONLY: fabricate classifications and posts so the aggregator, API
and frontend can be worked on without an API key and without waiting days for
real history to accumulate.

The numbers it produces are meaningless. Never run this against the production
database. It refuses to run unless DATABASE_URL points at localhost.

    python -m scripts.dev_seed --hours 72
"""

from __future__ import annotations

import argparse
import datetime as dt
import random

from classifier.rubric import RUBRIC_VERSION
from common.config import EMOTIONS, SOURCES, STANCES, TOPICS, settings
from common.db import conn

EMOJI_POOL = ["\U0001f628", "\U0001f602", "\U0001f916", "\U0001f525", "\U0001f480", "\U0001f44d"]
KEYWORD_POOL = [
    "layoffs", "copilot", "art school", "homework", "rent", "automation",
    "alignment", "data center", "entry level", "burnout", "side hustle",
    "surveillance", "deepfake", "hiring freeze", "prompt",
]


def _guard() -> None:
    url = settings().database_url
    if not ("localhost" in url or "127.0.0.1" in url):
        raise SystemExit(
            f"refusing to seed fake data into a non-local database: {url!r}\n"
            "This script is for local development only."
        )


def seed(hours: int, per_hour: int, seed_value: int = 7) -> dict:
    """Create fake posts and classifications across the trailing `hours`."""
    _guard()
    rng = random.Random(seed_value)
    now = dt.datetime.now(dt.UTC).replace(minute=0, second=0, microsecond=0)

    # Give each source a different emotional character so the charts show
    # something distinguishable while developing.
    weights = {
        "bluesky":    [0.26, 0.17, 0.08, 0.17, 0.14, 0.12, 0.06],
        "youtube":    [0.20, 0.26, 0.09, 0.14, 0.11, 0.14, 0.06],
        "hackernews": [0.14, 0.22, 0.17, 0.11, 0.17, 0.10, 0.09],
    }

    posts: list[tuple] = []
    for h in range(hours):
        hour = now - dt.timedelta(hours=h)
        for source in SOURCES:
            for n in range(rng.randint(per_hour // 2, per_hour)):
                created = hour + dt.timedelta(minutes=rng.randint(0, 59))
                posts.append(
                    (
                        source,
                        f"devseed-{h}-{source}-{n}",
                        created,
                        "si" if rng.random() < 0.22 else "ai",
                        "en",
                        f"[dev seed] synthetic post {h}/{source}/{n}",
                        rng.randint(0, 80),
                    )
                )

    with conn() as c, c.cursor() as cur:
        cur.executemany(
            """
            insert into posts
                (source, source_id, created_at, track, language, text, engagement)
            values (%s,%s,%s,%s,%s,%s,%s)
            on conflict (source, source_id) do nothing
            """,
            posts,
        )
        rows = cur.execute(
            """
            select p.id, p.source from posts p
            left join classifications c
              on c.post_id = p.id and c.rubric_version = %s
            where c.post_id is null and p.text like '[dev seed]%%'
            """,
            (RUBRIC_VERSION,),
        ).fetchall()

        cls = []
        for row in rows:
            w = weights.get(row["source"], [1 / len(EMOTIONS)] * len(EMOTIONS))
            emotion = rng.choices(list(EMOTIONS), weights=w, k=1)[0]
            topics = rng.sample(list(TOPICS), k=rng.choice([1, 1, 1, 2]))
            cls.append(
                (
                    row["id"],
                    RUBRIC_VERSION,
                    rng.random() > 0.08,  # ~8% keyword false positives
                    emotion,
                    rng.choice([*EMOTIONS, None, None, None]),
                    topics,
                    rng.choices(list(STANCES), weights=[0.22, 0.12, 0.08, 0.58], k=1)[0],
                    rng.randint(1, 5),
                    rng.sample(EMOJI_POOL, k=rng.choice([0, 0, 1, 2])),
                    rng.sample(KEYWORD_POOL, k=rng.randint(1, 4)),
                )
            )

        cur.executemany(
            """
            insert into classifications
                (post_id, rubric_version, is_about_ai, emotion, emotion_2,
                 topics, stance, intensity, emojis, keywords)
            values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            on conflict (post_id, rubric_version) do nothing
            """,
            cls,
        )

    return {"posts_offered": len(posts), "classifications_written": len(cls)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=int, default=72)
    ap.add_argument("--per-hour", type=int, default=14)
    args = ap.parse_args()
    print(seed(args.hours, args.per_hour))
