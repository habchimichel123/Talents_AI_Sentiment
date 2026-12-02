"""Classification spend tracking and the hard monthly cap.

Every API call is priced from its reported `usage` and appended to `api_spend`.
Before each batch the runner asks `remaining_budget()`; when the month-to-date
total reaches CLASSIFIER_MONTHLY_USD_CAP, classification stops. Collection and
aggregation keep running, so the dashboard degrades to "no new labels" rather
than going dark.

Prices are USD per million tokens, checked 2026-11-29. Re-verify at
https://platform.claude.com/docs/en/about-claude/pricing before trusting a
forecast - this table is the only place they live.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from common.config import settings
from common.db import conn

MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class Price:
    input: Decimal
    output: Decimal
    cache_read: Decimal
    cache_write: Decimal


# Cache read/write are the standard multipliers on the input price
# (0.1x read, 1.25x write) rather than separately published figures.
PRICES: dict[str, Price] = {
    "claude-haiku-5-5": Price(
        input=Decimal("0.10"),
        output=Decimal("0.50"),
        cache_read=Decimal("0.01"),
        cache_write=Decimal("0.125"),
    ),
    # Used only by scripts/autolabel_testset.py, never by the hourly pipeline.
    # Priced here anyway: the cap is enforced from this table, so a model
    # missing from it cannot be billed against the budget at all.
    "claude-opus-5-5": Price(
        input=Decimal("4.00"),
        output=Decimal("20.00"),
        cache_read=Decimal("0.20"),
        cache_write=Decimal("5.00"),
    ),
    "claude-sonnet-5-5": Price(
        input=Decimal("2.00"),
        output=Decimal("10.00"),
        cache_read=Decimal("0.10"),
        cache_write=Decimal("2.50"),
    ),
}


class BudgetExhausted(RuntimeError):
    """Raised when the monthly cap is reached. Not an error condition - the cap
    working as designed. Callers should stop classifying and exit cleanly."""


def price_for(model: str) -> Price:
    if model not in PRICES:
        raise KeyError(
            f"no price entry for {model!r}. Add it to classifier/cost.py PRICES "
            "before using this model, or the cap cannot be enforced."
        )
    return PRICES[model]


def usd_for_usage(model: str, usage) -> Decimal:
    """Price one API response's usage object."""
    p = price_for(model)
    inp = int(getattr(usage, "input_tokens", 0) or 0)
    out = int(getattr(usage, "output_tokens", 0) or 0)
    c_read = int(getattr(usage, "cache_read_input_tokens", 0) or 0)
    c_write = int(getattr(usage, "cache_creation_input_tokens", 0) or 0)
    return (
        Decimal(inp) * p.input
        + Decimal(out) * p.output
        + Decimal(c_read) * p.cache_read
        + Decimal(c_write) * p.cache_write
    ) / MILLION


def record(model: str, usage, note: str = "") -> Decimal:
    """Price a response and append it to the ledger. Returns the cost."""
    usd = usd_for_usage(model, usage)
    with conn() as c:
        c.execute(
            """
            insert into api_spend
                (model, input_tokens, cache_read_tokens, cache_creation_tokens,
                 output_tokens, usd, note)
            values (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                model,
                int(getattr(usage, "input_tokens", 0) or 0),
                int(getattr(usage, "cache_read_input_tokens", 0) or 0),
                int(getattr(usage, "cache_creation_input_tokens", 0) or 0),
                int(getattr(usage, "output_tokens", 0) or 0),
                usd,
                note[:500],
            ),
        )
    return usd


def month_to_date() -> Decimal:
    """Spend since the first of the current month, UTC."""
    with conn() as c:
        row = c.execute(
            """
            select coalesce(sum(usd), 0) as total
            from api_spend
            where occurred_at >= date_trunc('month', now() at time zone 'utc')
            """
        ).fetchone()
    return Decimal(str(row["total"]))


def remaining_budget() -> Decimal:
    """Dollars left this month. Zero or negative means stop."""
    return settings().monthly_usd_cap - month_to_date()


def check_budget() -> Decimal:
    """Return the remaining budget, or raise BudgetExhausted."""
    left = remaining_budget()
    if left <= 0:
        raise BudgetExhausted(
            f"monthly cap ${settings().monthly_usd_cap} reached "
            f"(spent ${month_to_date():.4f}). Classification paused until next month, "
            "or raise CLASSIFIER_MONTHLY_USD_CAP."
        )
    return left


def estimate_batch_usd(model: str, n_posts: int, avg_chars: int = 400) -> Decimal:
    """Rough forward cost of one batch, for the pre-flight check.

    ~4 chars per token. Deliberately pessimistic on output so the cap is
    approached from below rather than overshot.
    """
    p = price_for(model)
    rubric_tokens = 1300          # the system prompt, usually a cache read
    per_post_in = avg_chars / 4 + 20
    per_post_out = 70
    return (
        Decimal(rubric_tokens) * p.cache_read
        + Decimal(int(per_post_in * n_posts)) * p.input
        + Decimal(int(per_post_out * n_posts)) * p.output
    ) / MILLION


def spend_summary() -> dict:
    """Ledger figures for the API's /meta endpoint and the dashboard footer."""
    with conn() as c:
        row = c.execute(
            """
            select
              coalesce(sum(usd), 0)                              as month_usd,
              coalesce(sum(input_tokens + cache_read_tokens), 0)  as in_tokens,
              coalesce(sum(output_tokens), 0)                     as out_tokens,
              count(*)                                            as calls
            from api_spend
            where occurred_at >= date_trunc('month', now() at time zone 'utc')
            """
        ).fetchone()
    cap = settings().monthly_usd_cap
    spent = Decimal(str(row["month_usd"]))
    return {
        "month_usd": float(round(spent, 4)),
        "cap_usd": float(cap),
        "pct_of_cap": float(round(spent / cap * 100, 1)) if cap else None,
        "calls": int(row["calls"]),
        "input_tokens": int(row["in_tokens"]),
        "output_tokens": int(row["out_tokens"]),
    }
