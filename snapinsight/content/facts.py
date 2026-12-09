"""What a page is allowed to say: the numbers behind its `facts`, and how they may be combined.

This is the ONE place that defines which derived numbers are allowed. A page's front matter lists
`facts: [{deal: "1003", snapshot: "2026-12-08"}]` (optionally `kind: esims` or `kind: broadband`). Every money amount,
data figure, contract length and speed in the body must equal a value computed here.

Allowed values, per kind of number:

  money   each fact's price and upfront cost
          price x contract months (and price x 12), plus upfront
          total contract cost, from pricing.true_cost.total_contract_cost, only when the
            price rise config makes it confirmed (or the plan is a 30-day plan)
          the extra paid because of in-contract rises, and the yearly rise itself, when confirmed
          the saving: the difference between any two fact prices, or any two totals
  data    each fact's data allowance (GB), also written as MB or TB
  length  contract months (also "N-day" for a plan of one month or less: 30), eSIM validity days
  speed   any `download_mbps` / `upload_mbps` style field on a record (broadband), written as Mbps or Gbps

Comparison is numeric, so GBP 12, GBP 12.00 and GBP 12.0 are the same value.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace

from ..history.store import load_snapshot
from ..pricing.true_cost import CONFIRMED, ROLLING, RiseEntry, find_entry, total_contract_cost

KINDS = ("deals", "esims", "broadband")


@dataclass
class FactSet:
    records: list[dict] = field(default_factory=list)
    money: set[float] = field(default_factory=set)
    data_gb: set[float] = field(default_factory=set)
    months: set[int] = field(default_factory=set)
    days: set[int] = field(default_factory=set)
    speed_mbps: set[float] = field(default_factory=set)
    urls: set[str] = field(default_factory=set)
    deal_ids: list[str] = field(default_factory=list)


def _r(x: float) -> float:
    return round(float(x), 2)


def _num(x) -> float | None:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) != float("inf") else None


def load_fact_records(facts: list, data_dir: Path) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve each fact entry to (snapshot date, record). Returns (records, problems)."""
    found, problems = [], []
    for i, entry in enumerate(facts, 1):
        if not isinstance(entry, dict) or not entry.get("deal") or not entry.get("snapshot"):
            problems.append(f"facts entry {i} must look like {{deal: <id>, snapshot: YYYY-MM-DD}}")
            continue
        deal_id, day = str(entry["deal"]), str(entry["snapshot"])
        kind = str(entry.get("kind") or "deals")
        if kind not in KINDS:
            problems.append(f"facts entry {i}: kind must be deals, esims or broadband, got {kind!r}")
            continue
        try:
            date.fromisoformat(day)
        except ValueError:
            problems.append(f"facts entry {i}: snapshot must be a date like 2026-12-08, got {day!r}")
            continue
        snap = load_snapshot(data_dir, day)
        if snap is None:
            problems.append(f"facts entry {i}: no snapshot for {day} in {Path(data_dir) / 'snapshots'}")
            continue
        record = snap.by_id(kind).get(deal_id)
        if record is None:
            problems.append(f"facts entry {i}: {kind[:-1]} id {deal_id!r} is not in the {day} snapshot")
            continue
        found.append((day, kind, record))
    return [(d, r | {"_kind": k}) for d, k, r in found], problems


def build_factset(records: list[tuple[str, dict]], rises: dict[str, RiseEntry], today: date) -> FactSet:
    fs = FactSet()
    prices: list[float] = []
    totals: list[float] = []
    for day, rec in records:
        fs.records.append(rec)
        fs.deal_ids.append(str(rec["id"]))
        if rec.get("url"):
            fs.urls.add(str(rec["url"]).strip())
        price, upfront = _num(rec.get("price")), _num(rec.get("upfront")) or 0.0
        if price is not None:
            prices.append(_r(price))
            fs.money.add(_r(price))
        if upfront:
            fs.money.add(_r(upfront))
        gb = _num(rec.get("data_gb"))  # "unlimited" is text, so it is skipped
        if gb is not None:
            fs.data_gb.add(gb)
        months = rec.get("contract_months")
        if isinstance(months, int):
            fs.months.add(months)
            if months <= 1:
                fs.days.add(30)  # a "30-day" plan
        if isinstance(rec.get("validity_days"), int):
            fs.days.add(rec["validity_days"])
        for key, val in rec.items():
            if key.endswith("_mbps") and _num(val) is not None:
                fs.speed_mbps.add(float(val))
        if price is None:
            continue
        for n in {months, 12} if isinstance(months, int) and months > 1 else {12}:
            totals.append(_r(upfront + price * n))
            fs.money.add(_r(price * n))
        if rec["_kind"] in ("deals", "broadband") and isinstance(months, int):
            deal = SimpleNamespace(price=price, upfront=upfront, contract_months=months,
                                   merchant=rec.get("merchant") or rec.get("provider", ""), network=rec.get("network", ""))
            start = date.fromisoformat(day)
            cost = total_contract_cost(deal, start, find_entry(deal, rises), today)
            if cost.status in (CONFIRMED, ROLLING) and cost.total is not None:
                totals.append(_r(cost.total))
                if cost.status == CONFIRMED:
                    fs.money.add(_r(cost.rise_extra))
                    entry = find_entry(deal, rises)
                    if entry:
                        fs.money.add(_r(entry.yearly_rise_gbp))
    fs.money.update(totals)
    for a, b in combinations(sorted(set(prices) | set(totals)), 2):  # a saving between any two
        fs.money.add(_r(abs(a - b)))
    return fs


# ---- reading numbers out of text ------------------------------------------------------------
_MONEY = re.compile(r"£\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?")
_DATA = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s?(TB|GB|MB)\b", re.I)
_LENGTH = re.compile(r"(?<![\w.£])(\d+)[\s-]?(months?|days?)\b", re.I)
_SPEED = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s?(Gbps|Mbps)\b", re.I)
_SHORTCODE = re.compile(r"\{\{.*?\}\}", re.S)
_LINK_TARGET = re.compile(r"\]\([^)]*\)")
_URL = re.compile(r"<?https?://[^\s)>\]]+>?")


def strip_for_numbers(body: str) -> str:
    """Remove what is not our prose: shortcodes (live data) and link targets/URLs."""
    body = _SHORTCODE.sub(" ", body)
    body = _LINK_TARGET.sub("]", body)
    return _URL.sub(" ", body)


def find_numbers(body: str) -> list[tuple[str, str, float]]:
    """Return (kind, text as written, value). Only unit patterns count, so dates, years,
    ordinals and plain counts ("3 deals", "9 December 2026") are never matched."""
    text = strip_for_numbers(body)
    out = []
    for m in _MONEY.finditer(text):
        value = float((m.group(1).replace(",", "")) + ("." + m.group(2) if m.group(2) else ""))
        out.append(("money", m.group(0), value))
    for m in _DATA.finditer(text):
        gb = float(m.group(1)) * {"TB": 1000, "GB": 1, "MB": 0.001}[m.group(2).upper()]
        out.append(("data", m.group(0), gb))
    for m in _LENGTH.finditer(text):
        unit = "months" if m.group(2).lower().startswith("month") else "days"
        out.append((unit, m.group(0), float(m.group(1))))
    for m in _SPEED.finditer(text):
        out.append(("speed", m.group(0), float(m.group(1)) * (1000 if m.group(2).lower() == "gbps" else 1)))
    return out


def unsupported_numbers(body: str, fs: FactSet) -> list[str]:
    allowed = {
        "money": fs.money, "data": fs.data_gb, "months": {float(m) for m in fs.months},
        "days": {float(d) for d in fs.days}, "speed": fs.speed_mbps,
    }
    bad = []
    for kind, written, value in find_numbers(body):
        if not any(abs(value - a) < 0.005 for a in allowed[kind]):
            bad.append(f"{written.strip()!r}")
    return list(dict.fromkeys(bad))
