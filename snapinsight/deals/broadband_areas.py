"""Ofcom area figures for town pages, read from the hand-maintained config/broadband_areas.yml.

Source: Ofcom's Connected Nations open data (Open Government Licence v3.0), which gives, for a
local authority, the share of homes and businesses that can get gigabit-capable and full fibre
broadband. It never splits by provider. See docs/broadband-data.md.

An entry needs the figures AND where they came from (dataset, data date, source link, licence and
attribution text). An entry missing any of that is ignored and logged: no figure is shown without
its source.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from .feed import slugify

log = logging.getLogger("snapinsight")


@dataclass
class AreaFigures:
    town: str  # the name shown on the page, e.g. "Reading"
    local_authority: str  # the area the figures are for, e.g. "Reading"
    gigabit_pct: float | None  # % of homes and businesses that can get gigabit-capable broadband
    full_fibre_pct: float | None  # % that can get full fibre
    dataset: str  # e.g. "Ofcom Connected Nations Spring 2026: fixed broadband coverage"
    snapshot_date: str  # the date of the data (not the date we read it), as written in the dataset notes
    source_url: str
    licence: str  # e.g. "Open Government Licence v3.0"
    attribution: str  # the credit line shown under the figures

    @property
    def slug(self) -> str:
        return slugify(self.town)


def _text(item: dict, key: str) -> str:
    value = item.get(key)
    if value is None or not str(value).strip():
        raise ValueError(f"{key} is missing")
    return str(value).strip()


def _pct(item: dict, key: str) -> float | None:
    value = item.get(key)
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100:
        raise ValueError(f"{key} must be a number from 0 to 100")
    return float(value)


def parse_area(item: dict) -> AreaFigures:
    if not isinstance(item, dict):
        raise ValueError("entry is not a list of fields")
    source = _text(item, "source_url")
    if not re.match(r"https?://\S+$", source):
        raise ValueError("source_url must be a web address starting http:// or https://")
    snapshot = item.get("snapshot_date")
    if isinstance(snapshot, date):
        snapshot = snapshot.isoformat()
    if snapshot is None or not str(snapshot).strip():
        raise ValueError("snapshot_date is missing")
    area = AreaFigures(
        town=_text(item, "town"),
        local_authority=_text(item, "local_authority"),
        gigabit_pct=_pct(item, "gigabit_pct"),
        full_fibre_pct=_pct(item, "full_fibre_pct"),
        dataset=_text(item, "dataset"),
        snapshot_date=str(snapshot).strip(),
        source_url=source,
        licence=_text(item, "licence"),
        attribution=_text(item, "attribution"),
    )
    if area.gigabit_pct is None and area.full_fibre_pct is None:
        raise ValueError("give at least one of gigabit_pct and full_fibre_pct")
    return area


def load_areas(path: Path) -> list[AreaFigures]:
    path = Path(path)
    if not path.exists():
        return []
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: dict[str, AreaFigures] = {}
    for item in raw.get("areas") or []:
        try:
            area = parse_area(item)
        except ValueError as exc:
            name = item.get("town") if isinstance(item, dict) else item
            log.warning("Ignoring incomplete area entry %r in %s: %s", name, path.name, exc)
            continue
        out[area.slug] = area  # one entry per town; the last one wins
    return sorted(out.values(), key=lambda a: a.town)
