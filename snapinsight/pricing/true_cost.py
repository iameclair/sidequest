"""Total cost of a SIM-only deal over its whole contract, including in-contract price rises.

Rules (kept deliberately simple and honest):
- The contract starts in the month of `start_date` (we use today's date on the site).
- A yearly rise adds `yearly_rise_gbp` to the monthly price from its month
  (`applies_month`) each year AFTER the start month. A rise in the start month itself
  is not counted: that month's price is the one stated at sign-up.
- Rises stack: after two rises the monthly price is the base price plus two rises.
  A 24-month contract can therefore cross two rises.
- Plans of one month or less (30-day / rolling) show a one-month figure only.
- Nothing is guessed: no entry, or an entry not checked in the last 120 days, means no total.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

log = logging.getLogger("snapinsight")

STALE_AFTER_DAYS = 120

CONFIRMED = "confirmed"          # full contract total, rise included
NOT_CONFIRMED = "not_confirmed"  # no usable rise entry: no total shown
ROLLING = "rolling"              # 30-day plan: one-month figure only


@dataclass
class RiseEntry:
    name: str
    yearly_rise_gbp: float
    applies_month: int
    rolling_30_day_exempt: bool
    source_url: str
    checked_on: date

    def is_stale(self, today: date) -> bool:
        return (today - self.checked_on).days > STALE_AFTER_DAYS


@dataclass
class TrueCost:
    status: str
    total: float | None = None
    months: int | None = None
    rises: int = 0            # how many rises land inside the contract
    rise_extra: float = 0.0   # extra paid because of those rises
    exempt: bool | None = None  # rolling plans only: provider says 30-day plans are exempt
    note: str = ""


def load_price_rises(path: Path) -> dict[str, RiseEntry]:
    """Read the config file into {lowercase provider name: entry}. Missing file means no entries."""
    path = Path(path)
    if not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text()) or {}
    entries: dict[str, RiseEntry] = {}
    for item in raw.get("providers") or []:
        try:
            checked = item["checked_on"]
            if not isinstance(checked, date):
                checked = date.fromisoformat(str(checked))
            month = int(item["applies_month"])
            if not 1 <= month <= 12:
                raise ValueError("applies_month must be 1 to 12")
            entry = RiseEntry(
                name=str(item["name"]).strip(),
                yearly_rise_gbp=float(item["yearly_rise_gbp"]),
                applies_month=month,
                rolling_30_day_exempt=bool(item["rolling_30_day_exempt"]),
                source_url=str(item["source_url"]),
                checked_on=checked,
            )
        except (KeyError, TypeError, ValueError) as exc:
            log.warning("Ignoring incomplete price rise entry %r in %s: %s", item.get("name"), path, exc)
            continue
        entries[entry.name.lower()] = entry
    return entries


def find_entry(deal, rises: dict[str, RiseEntry]) -> RiseEntry | None:
    for name in (deal.merchant, deal.network):
        entry = rises.get((name or "").strip().lower())
        if entry:
            return entry
    return None


def rises_in_contract(start: date, months: int, applies_month: int) -> tuple[int, int]:
    """Return (number of rises inside the contract, sum over months of rises already applied)."""
    rises = 0
    rise_months = 0  # each month paid after a rise adds one "rise" of extra cost per rise so far
    for i in range(months):
        month_number = (start.month - 1 + i) % 12 + 1
        if i > 0 and month_number == applies_month:
            rises += 1
        rise_months += rises
    return rises, rise_months


def total_contract_cost(deal, start_date: date, rise_entry: RiseEntry | None, today: date | None = None) -> TrueCost:
    today = today or start_date
    entry = rise_entry
    if entry is not None and entry.is_stale(today):
        log.warning("Price rise entry for %s was last checked on %s (over %d days ago): treated as not confirmed",
                    entry.name, entry.checked_on, STALE_AFTER_DAYS)
        entry = None

    months = deal.contract_months
    if months is None:
        return TrueCost(NOT_CONFIRMED, note="Contract length unknown")

    if months <= 1:
        one_month = round(deal.upfront + deal.price, 2)
        exempt = entry.rolling_30_day_exempt if entry else None
        if exempt:
            note = "Rolling plan: no in-contract rise"
        elif entry:
            note = "First month only: this provider's rise may apply later"
        else:
            note = "First month only: price rise not confirmed"
        return TrueCost(ROLLING, total=one_month, months=1, exempt=exempt, note=note)

    if entry is None:
        return TrueCost(NOT_CONFIRMED, months=months)

    rises, rise_months = rises_in_contract(start_date, months, entry.applies_month)
    extra = round(entry.yearly_rise_gbp * rise_months, 2)
    total = round(deal.upfront + deal.price * months + extra, 2)
    return TrueCost(CONFIRMED, total=total, months=months, rises=rises, rise_extra=extra)
