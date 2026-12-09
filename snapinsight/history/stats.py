"""Per-deal price stats and the two badges shown on deal tables."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .store import Snapshot

MIN_HISTORY_DAYS = 14


@dataclass
class DealStats:
    first_seen: str
    days_at_current_price: int
    lowest_30: float
    lowest_90: float
    history_days: int  # days between first seen and today
    lowest_in_90_days: bool = False  # badge: today's price is the lowest in 90 days
    was_price: float | None = None  # badge: "Was £X on <was_date>"
    was_date: str | None = None


def item_stats(item_id: str, current_price: float, today: date, history: list[Snapshot],
               kind: str = "deals") -> DealStats:
    """`history` is every snapshot dated before `today`, oldest first."""
    points: list[tuple[date, float]] = []
    for snap in history:
        item = snap.by_id(kind).get(item_id)
        if item is not None:
            points.append((date.fromisoformat(snap.date), item["price"]))

    if not points:
        return DealStats(today.isoformat(), 0, current_price, current_price, 0)

    first_seen = points[0][0]
    history_days = (today - first_seen).days

    def lowest(days: int) -> float:
        cutoff = today - timedelta(days=days)
        return min([current_price] + [p for d, p in points if d >= cutoff])

    run_start = today
    for d, price in reversed(points):
        if price != current_price:
            break
        run_start = d
    stats = DealStats(first_seen.isoformat(), (today - run_start).days, lowest(30), lowest(90), history_days)

    if history_days >= MIN_HISTORY_DAYS:
        cutoff = today - timedelta(days=90)
        window = [(d, p) for d, p in points if d >= cutoff]
        # Only worth saying "lowest" if the price really was higher at some point.
        if window and current_price <= min(p for _, p in window) and any(p > current_price for _, p in window):
            stats.lowest_in_90_days = True
        # "Was £X": the price before the latest change, shown only when that change was a drop.
        for d, p in reversed(window):
            if p != current_price:
                if p > current_price:
                    stats.was_price, stats.was_date = p, d.isoformat()
                break
    return stats


def build_badges(items, today: date, history: list[Snapshot], kind: str = "deals") -> dict[str, DealStats]:
    """Stats for badges, keyed by item id. Only items that earn a badge are included."""
    out = {}
    for item in items:
        s = item_stats(item.id, item.price, today, history, kind)
        if s.lowest_in_90_days or s.was_price is not None:
            out[item.id] = s
    return out
