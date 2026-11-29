"""Postgres access. One connection pool per process."""

from __future__ import annotations

import atexit
import pathlib
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from common.config import settings

MIGRATIONS_DIR = pathlib.Path(__file__).resolve().parent.parent / "db" / "migrations"


@lru_cache(maxsize=1)
def pool() -> ConnectionPool:
    p = ConnectionPool(
        settings().database_url,
        min_size=1,
        max_size=4,
        kwargs={"row_factory": dict_row},
        open=False,
    )
    p.open()
    # Close the pool's worker threads before interpreter shutdown. Without
    # this, psycopg_pool's __del__ tries to join threads too late and Python
    # 3.14 raises PythonFinalizationError into every script's output.
    atexit.register(close_pool)
    return p


def close_pool() -> None:
    """Shut the pool down. Idempotent; safe to call from atexit."""
    cached = pool.cache_info()
    if cached.currsize == 0:
        return
    try:
        pool().close()
    except Exception:  # noqa: BLE001 - shutdown path, nothing useful to do
        pass
    finally:
        pool.cache_clear()


@contextmanager
def conn() -> Iterator[psycopg.Connection]:
    """A pooled connection. Commits on clean exit, rolls back on exception."""
    with pool().connection() as c:
        yield c


def migrate() -> list[str]:
    """Apply every .sql file in db/migrations, in name order.

    The migrations are written to be idempotent (`create table if not exists`),
    so this is safe to run on every deploy. Returns the files applied.
    """
    applied = []
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not files:
        raise RuntimeError(f"no migrations found in {MIGRATIONS_DIR}")
    with conn() as c:
        for path in files:
            c.execute(path.read_text(encoding="utf-8"))
            applied.append(path.name)
    return applied


if __name__ == "__main__":
    for name in migrate():
        print(f"applied {name}")
