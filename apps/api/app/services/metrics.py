"""Pure dashboard arithmetic (no DB): windows, deltas, daily series. Unit-tested."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Iterable


def pct_delta(current: float | None, previous: float | None) -> float | None:
    """Percent change; None when there is no meaningful prior period (never infinity/NaN)."""
    if current is None or previous is None or previous == 0:
        return None
    return round((current - previous) / previous * 100, 1)


def split_windows(now: datetime, days: int) -> tuple[datetime, datetime]:
    """(start of current window, start of previous window), both UTC."""
    cur = now - timedelta(days=days)
    return cur, cur - timedelta(days=days)


def daily_series(timestamps: Iterable[datetime], now: datetime, days: int) -> tuple[list[str], list[int]]:
    end = now.astimezone(timezone.utc).date()
    labels = [(end - timedelta(days=days - 1 - i)) for i in range(days)]
    counts = {d: 0 for d in labels}
    for ts in timestamps:
        d = ts.astimezone(timezone.utc).date()
        if d in counts:
            counts[d] += 1
    return [d.isoformat() for d in labels], [counts[d] for d in labels]


def success_rate(completed: int, failed: int) -> float | None:
    total = completed + failed
    return None if total == 0 else round(completed / total * 100, 1)


def mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 3) if values else None


def duration_seconds(started: datetime | None, finished: datetime | None) -> float | None:
    if not started or not finished:
        return None
    return max(0.0, (finished - started).total_seconds())


__all__ = ["pct_delta", "split_windows", "daily_series", "success_rate", "mean", "duration_seconds", "date"]
