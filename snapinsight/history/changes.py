"""The "Price changes this week" page: net changes over the last 7 days of stored snapshots.

Nothing here is worked out beyond what the snapshots say: every row is an old price and a new
price (or one price) that is written in two stored snapshot files, plus the date of the later one.

The window
  The last 7 calendar days up to and including the build date: with a build date of 9 Dec the
  window runs 3 Dec to 9 Dec. A change counts when the snapshot that shows it is dated inside the
  window. The snapshot just before the window is the starting point, so a change made on the first
  day of the window is seen. Snapshots dated after the build date are ignored. If the days between
  two snapshots are missing, the change is dated with the later snapshot.

One row per deal
  Each deal appears at most once, as its net change over the window, so nothing is counted twice:
    - gone and back again (removed, then re-added): not reported as removed or new. If its price
      differs from before it left, it is a price drop or rise, dated when it came back.
    - several price moves (10 -> 8 -> 7): one row, first price to last price, dated at the last move.
    - a price that went up and came back to where it started: no row.
    - new and then removed inside the window: no row.
  The broken-feed guard (history.diff.check_feed_sane) stops outage snapshots being saved, so a
  feed outage never reaches this page as a wave of removals.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from .diff import NEW_DEAL, PRICE_DROP, PRICE_RISE, REMOVED_DEAL, diff_items
from .store import KINDS, Snapshot, list_dates, load_snapshot

WINDOW_DAYS = 7
# Display order of the groups on the page.
TYPES = (PRICE_DROP, PRICE_RISE, NEW_DEAL, REMOVED_DEAL)


@dataclass
class NetChange:
    type: str  # price_drop, price_rise, new_deal or removed_deal
    kind: str  # deals, esims or broadband
    id: str
    name: str
    provider: str
    old_price: float | None
    new_price: float | None
    date: str  # YYYY-MM-DD of the snapshot that shows the change
    record: dict = field(default_factory=dict)  # the latest stored record of the deal


@dataclass
class WeeklyChanges:
    window_start: date
    today: date
    snapshot_count: int = 0  # every snapshot dated up to the build date
    first_date: str | None = None  # the oldest snapshot we hold
    latest_date: str | None = None  # the newest snapshot up to the build date
    changes: list[NetChange] = field(default_factory=list)

    def of_type(self, kind: str) -> list[NetChange]:
        rows = [c for c in self.changes if c.type == kind]
        return sorted(rows, key=lambda c: (c.date, c.name.casefold()), reverse=True)


def window_start(today: date, days: int = WINDOW_DAYS) -> date:
    return today - timedelta(days=days - 1)


def _provider(record: dict) -> str:
    return record.get("provider") or record.get("merchant") or ""


def net_changes(snaps: list[Snapshot], start: date) -> list[NetChange]:
    """Net changes from `snaps` (oldest first, all dated up to the build date) for steps dated >= `start`."""
    out: list[NetChange] = []
    for kind in KINDS:
        steps: dict[str, list] = {}  # item id -> events in date order
        for prev, cur in zip(snaps, snaps[1:]):
            if date.fromisoformat(cur.date) < start:
                continue
            for ev in diff_items(prev, cur, kind):
                steps.setdefault(ev.id, []).append((cur.date, ev))
        for item_id, evs in steps.items():
            first, last = evs[0][1], evs[-1][1]
            present_before = first.type != NEW_DEAL
            present_after = last.type != REMOVED_DEAL
            start_price = first.old_price if present_before else None
            end_price = last.new_price if present_after else None
            when = evs[-1][0]
            record = (last.new if present_after else last.old) or {}
            if not present_before and not present_after:
                continue  # new and gone again inside the window
            if present_before and present_after:
                if start_price == end_price:
                    continue  # price moved and came back, or removed and re-added at the same price
                kind_of_move = PRICE_DROP if end_price < start_price else PRICE_RISE
                # dated at the last event that moved the price, or the re-add
                moves = [d for d, e in evs if e.type in (PRICE_DROP, PRICE_RISE, NEW_DEAL)]
                out.append(NetChange(kind_of_move, kind, item_id, record.get("name", ""), _provider(record),
                                     start_price, end_price, moves[-1] if moves else when, record))
            elif present_after:
                added = [d for d, e in evs if e.type == NEW_DEAL]  # dated when it (last) appeared
                out.append(NetChange(NEW_DEAL, kind, item_id, record.get("name", ""), _provider(record),
                                     None, end_price, added[-1], record))
            else:
                out.append(NetChange(REMOVED_DEAL, kind, item_id, record.get("name", ""), _provider(record),
                                     start_price, None, when, record))
    return out


def weekly_changes(data_dir: Path, today: date, days: int = WINDOW_DAYS) -> WeeklyChanges:
    """Read the snapshots in `data_dir` and work out the changes for the 7 days up to `today`."""
    start = window_start(today, days)
    dates = [d for d in list_dates(data_dir) if d <= today.isoformat()]
    result = WeeklyChanges(window_start=start, today=today, snapshot_count=len(dates))
    if not dates:
        return result
    result.first_date, result.latest_date = dates[0], dates[-1]
    before = [d for d in dates if d < start.isoformat()]
    needed = ([before[-1]] if before else []) + [d for d in dates if d >= start.isoformat()]
    snaps = [s for s in (load_snapshot(data_dir, d) for d in needed) if s]
    result.changes = net_changes(snaps, start)
    return result
