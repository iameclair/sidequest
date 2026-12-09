"""Data-backed badges for the comparison tables, worked out at build time from the rows in one table.

Rules (kept deliberately plain so every badge can be checked by hand):
- Each badge compares only the rows shown in that one table (eSIMs: only rows for the same destination).
- Ties: every tied row gets the badge, so no provider is favoured by sort order.
- A table with fewer than two rows gets no badges, and a badge that every row would share is dropped,
  because it would say nothing.
- Rows with unknown data are never eligible for a data-based badge; "Unlimited" is excluded from
  "Most data per £" because it cannot be divided.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Callable, Iterable

CHEAPEST = "Cheapest"
MOST_DATA_PER_POUND = "Most data per £"
LOWEST_PER_GB = "Lowest price per GB"
FASTEST = "Fastest"

_DIGITS = 6  # round before comparing so 0.1 + 0.2 style float noise cannot break a tie


def _winners(rows: list, value: Callable, best: Callable) -> set[str]:
    """Ids of the rows holding the best value; empty if nothing is eligible or all rows tie."""
    scored = [(r.id, round(v, _DIGITS)) for r in rows if (v := value(r)) is not None]
    if not scored:
        return set()
    top = best(v for _, v in scored)
    winners = {i for i, v in scored if v == top}
    return set() if len(winners) == len(rows) else winners


def _label(out: dict[str, list[str]], ids: Iterable[str], text: str) -> None:
    for i in ids:
        out[i].append(text)


def _finite_gb(row) -> float | None:
    gb = getattr(row, "data_gb", None)
    return gb if gb and gb != float("inf") else None


def sim_badges(deals: list) -> dict[str, list[str]]:
    out: dict[str, list[str]] = defaultdict(list)
    if len(deals) < 2:
        return out
    _label(out, _winners(deals, lambda d: d.price, min), CHEAPEST)
    _label(out, _winners(deals, lambda d: _finite_gb(d) / d.price if _finite_gb(d) and d.price > 0 else None, max),
           MOST_DATA_PER_POUND)
    return out


def esim_badges(esims: list) -> dict[str, list[str]]:
    out: dict[str, list[str]] = defaultdict(list)
    by_destination: dict[str, list] = defaultdict(list)
    for e in esims:
        by_destination[e.destination].append(e)
    for rows in by_destination.values():
        if len(rows) < 2:
            continue
        _label(out, _winners(rows, lambda e: e.price, min), CHEAPEST)
        _label(out, _winners(rows, lambda e: e.price_per_gb, min), LOWEST_PER_GB)
    return out


def broadband_badges(deals: list) -> dict[str, list[str]]:
    out: dict[str, list[str]] = defaultdict(list)
    if len(deals) < 2:
        return out
    _label(out, _winners(deals, lambda d: d.price, min), CHEAPEST)
    _label(out, _winners(deals, lambda d: d.download_mbps, max), FASTEST)
    return out


def table_badges(kind: str, rows: list) -> dict[str, list[str]]:
    """Template entry point: table_badges("sim" | "esim" | "broadband", rows) -> {row id: [labels]}."""
    return {"sim": sim_badges, "esim": esim_badges, "broadband": broadband_badges}[kind](list(rows))
