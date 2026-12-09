"""Save and load daily snapshots as data/snapshots/YYYY-MM-DD.json.

A snapshot file looks like:
  {"date": "2026-12-09", "deals": [ ... ], "esims": [ ... ], "broadband": [ ... ]}

Every item is a plain dict with an "id" and a "price". The store does not care what else
is in an item, so the same code works for SIM-only deals, travel eSIMs and broadband. The "broadband" list is
left out of the file when empty, so older files and SIM-only days look exactly as before.
Unlimited data is the string "unlimited" in the file (infinity is not valid JSON) and is
turned back into float("inf") when loaded.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

UNLIMITED = float("inf")
UNLIMITED_TEXT = "unlimited"

DEAL_FIELDS = ["id", "name", "merchant", "network", "price", "upfront", "data_gb", "contract_months", "url"]
BROADBAND_FIELDS = ["id", "name", "provider", "merchant", "package", "download_mbps", "upload_mbps", "technology",
                    "price", "upfront", "contract_months", "url", "source_url", "checked_on"]
KINDS = ("deals", "esims", "broadband")
ESIM_FIELDS = ["id", "name", "merchant", "destination", "price", "data_gb", "validity_days", "url"]


@dataclass
class Snapshot:
    date: str
    deals: list[dict] = field(default_factory=list)
    esims: list[dict] = field(default_factory=list)
    broadband: list[dict] = field(default_factory=list)

    def items(self, kind: str) -> list[dict]:
        return {"deals": self.deals, "esims": self.esims, "broadband": self.broadband}[kind]

    def by_id(self, kind: str) -> dict[str, dict]:
        return {item["id"]: item for item in self.items(kind)}


def _pick(obj, names: list[str]) -> dict:
    return {n: getattr(obj, n) for n in names}


def deal_records(deals) -> list[dict]:
    return [_pick(d, DEAL_FIELDS) for d in deals]


def esim_records(esims) -> list[dict]:
    return [_pick(e, ESIM_FIELDS) for e in esims]


def broadband_records(deals) -> list[dict]:
    """Snapshot records for BroadbandDeal objects. Dates are written as YYYY-MM-DD text."""
    out = []
    for d in deals:
        rec = _pick(d, BROADBAND_FIELDS)
        rec["checked_on"] = d.checked_on.isoformat()
        out.append(rec)
    return out


def _encode(item: dict) -> dict:
    out = dict(item)
    if out.get("data_gb") == UNLIMITED:
        out["data_gb"] = UNLIMITED_TEXT
    return out


def _decode(item: dict) -> dict:
    out = dict(item)
    if out.get("data_gb") == UNLIMITED_TEXT:
        out["data_gb"] = UNLIMITED
    return out


def snapshot_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "snapshots"


def snapshot_path(data_dir: Path, day: str) -> Path:
    return snapshot_dir(data_dir) / f"{day}.json"


def save_snapshot(data_dir: Path, snap: Snapshot) -> Path:
    path = snapshot_path(data_dir, snap.date)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "date": snap.date,
        "deals": sorted((_encode(i) for i in snap.deals), key=lambda i: str(i["id"])),
        "esims": sorted((_encode(i) for i in snap.esims), key=lambda i: str(i["id"])),
    }
    if snap.broadband:
        payload["broadband"] = sorted((_encode(i) for i in snap.broadband), key=lambda i: str(i["id"]))
    path.write_text(json.dumps(payload, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def load_snapshot(data_dir: Path, day: str) -> Snapshot | None:
    path = snapshot_path(data_dir, day)
    if not path.exists():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    return Snapshot(
        date=raw.get("date", day),
        deals=[_decode(i) for i in raw.get("deals") or []],
        esims=[_decode(i) for i in raw.get("esims") or []],
        broadband=[_decode(i) for i in raw.get("broadband") or []],
    )


def list_dates(data_dir: Path) -> list[str]:
    folder = snapshot_dir(data_dir)
    if not folder.exists():
        return []
    days = []
    for p in folder.glob("*.json"):
        try:
            date.fromisoformat(p.stem)
        except ValueError:
            continue
        days.append(p.stem)
    return sorted(days)


def latest_before(data_dir: Path, day: str) -> Snapshot | None:
    """The most recent saved snapshot dated strictly before `day`."""
    earlier = [d for d in list_dates(data_dir) if d < day]
    return load_snapshot(data_dir, earlier[-1]) if earlier else None


def load_history(data_dir: Path, before: str) -> list[Snapshot]:
    """Every saved snapshot dated strictly before `before`, oldest first."""
    return [s for s in (load_snapshot(data_dir, d) for d in list_dates(data_dir) if d < before) if s]
