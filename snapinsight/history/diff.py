"""Compare two snapshots and list what changed."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .store import Snapshot

PRICE_DROP = "price_drop"
PRICE_RISE = "price_rise"
NEW_DEAL = "new_deal"
REMOVED_DEAL = "removed_deal"


class BrokenFeedError(Exception):
    """Today's feed looks broken (empty, or lost over half of yesterday's items)."""


@dataclass
class Event:
    type: str
    kind: str  # "deals", "esims" or "broadband"
    id: str
    name: str
    old_price: float | None
    new_price: float | None
    old_date: str | None  # date of the snapshot the old value came from
    new_date: str | None
    old: dict | None = None  # full old record (None for new_deal)
    new: dict | None = None  # full new record (None for removed_deal)

    def to_dict(self) -> dict:
        d = asdict(self)
        for key in ("old", "new"):
            if d[key] and d[key].get("data_gb") == float("inf"):
                d[key]["data_gb"] = "unlimited"
        return d


def diff_items(old: Snapshot, new: Snapshot, kind: str = "deals") -> list[Event]:
    """Events for one kind of item ("deals", "esims" or "broadband"), in a stable order."""
    before, after = old.by_id(kind), new.by_id(kind)
    events: list[Event] = []
    for item_id in sorted(after, key=str):
        cur = after[item_id]
        prev = before.get(item_id)
        if prev is None:
            events.append(Event(NEW_DEAL, kind, item_id, cur["name"], None, cur["price"],
                                None, new.date, None, cur))
        elif cur["price"] != prev["price"]:
            kind_of_move = PRICE_DROP if cur["price"] < prev["price"] else PRICE_RISE
            events.append(Event(kind_of_move, kind, item_id, cur["name"], prev["price"], cur["price"],
                                old.date, new.date, prev, cur))
    for item_id in sorted(before, key=str):
        if item_id not in after:
            prev = before[item_id]
            events.append(Event(REMOVED_DEAL, kind, item_id, prev["name"], prev["price"], None,
                                old.date, new.date, prev, None))
    return events


def diff_snapshots(old: Snapshot, new: Snapshot) -> list[Event]:
    return diff_items(old, new, "deals") + diff_items(old, new, "esims") + diff_items(old, new, "broadband")


def check_feed_sane(old: Snapshot | None, new: Snapshot) -> None:
    """Raise BrokenFeedError if `new` looks like a feed outage rather than real change.

    Rules: a snapshot with nothing in it is always rejected. If there is a previous snapshot,
    each kind (SIM-only deals, travel eSIMs) is checked on its own: if it had items yesterday
    and today has fewer than half of them, reject. Checking separately stops a healthy
    section hiding a collapsed one.

    Broadband is not checked this way. It comes from a hand-kept file, not a feed, so it cannot
    suffer a feed outage; its entries simply drop out together when they go stale (120 days), and
    that must not stop the SIM snapshot from being saved.
    """
    if not new.deals and not new.esims:
        raise BrokenFeedError("Today's feed has no deals and no eSIMs at all. Snapshot not saved.")
    if old is None:
        return
    for kind, label in (("deals", "SIM-only deals"), ("esims", "travel eSIMs")):
        was, now = len(old.items(kind)), len(new.items(kind))
        if was and now * 2 < was:
            raise BrokenFeedError(
                f"Feed looks broken: {now} {label} today against {was} on {old.date} "
                f"(fewer than half). Snapshot not saved and no events produced.")
