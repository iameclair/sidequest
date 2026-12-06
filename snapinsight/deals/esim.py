"""Travel eSIMs: data plans for trips abroad, kept apart from UK SIM-only deals."""

from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from dataclasses import dataclass, field

from .feed import UNLIMITED, parse_data, parse_price, slugify


@dataclass
class TravelEsim:
    id: str
    name: str
    merchant: str
    destination: str
    price: float
    url: str
    data_gb: float | None = None
    validity_days: int | None = None

    @property
    def data_label(self) -> str:
        if self.data_gb is None:
            return "–"
        if self.data_gb == UNLIMITED:
            return "Unlimited"
        return f"{self.data_gb:g}GB"

    @property
    def validity_label(self) -> str:
        return f"{self.validity_days} days" if self.validity_days else "–"

    @property
    def price_per_gb(self) -> float | None:
        if not self.data_gb or self.data_gb == UNLIMITED:
            return None
        return self.price / self.data_gb


@dataclass
class EsimConfig:
    merchants: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    columns: dict[str, str] = field(default_factory=dict)
    providers: list[dict] = field(default_factory=list)

    @classmethod
    def from_raw(cls, raw: dict | None) -> "EsimConfig":
        raw = raw or {}
        return cls(
            merchants=[m.lower() for m in raw.get("merchants") or []],
            keywords=[k.lower() for k in raw.get("keywords") or []],
            columns={k: (v or "") for k, v in (raw.get("columns") or {}).items()},
            providers=[p for p in raw.get("providers") or [] if p.get("name") and p.get("url")],
        )

    def is_travel_esim(self, merchant: str, name: str) -> bool:
        if merchant.strip().lower() in self.merchants:
            return True
        text = name.lower()
        return any(k in text for k in self.keywords)


_DAYS_RE = re.compile(r"(\d{1,3})\s*-?\s*days?\b", re.I)
_BEFORE_ESIM_RE = re.compile(r"^\s*(.+?)\s+(?:travel\s+)?e-?sim\b", re.I)
_AFTER_ESIM_RE = re.compile(r"\be-?sim\s+(?:for\s+)?([A-Za-z][A-Za-z &'.-]+?)(?=\s+\d|\s*[-–|(,]|$)", re.I)


def parse_days(text: str | None) -> int | None:
    if not text:
        return None
    m = _DAYS_RE.search(text)
    if m:
        return int(m.group(1))
    return int(text) if text.strip().isdigit() else None


def parse_destination(name: str) -> str:
    for rx in (_BEFORE_ESIM_RE, _AFTER_ESIM_RE):
        m = rx.search(name)
        if m:
            dest = re.sub(r"\b(travel|data|plan|unlimited)\b", "", m.group(1), flags=re.I)
            dest = re.sub(r"\s+", " ", dest).strip(" -–|,")
            if dest and not dest[0].isdigit():
                return dest
    return "Other"


def parse_esims(text: str, columns: dict[str, str], cfg: EsimConfig) -> list[TravelEsim]:
    """`columns` is the main feed's column map; cfg.columns can override per field."""
    cols = {**columns, **{k: v for k, v in cfg.columns.items() if v}}

    def col(row: dict, key: str) -> str:
        c = cols.get(key, "")
        return (row.get(c) or "").strip() if c else ""

    found: dict[str, TravelEsim] = {}
    for row in csv.DictReader(io.StringIO(text)):
        name, merchant = col(row, "name"), col(row, "merchant")
        if not name or not cfg.is_travel_esim(merchant, name):
            continue
        price, url = parse_price(col(row, "price")), col(row, "url")
        if price is None or not url:
            continue
        desc = col(row, "description")
        item = TravelEsim(
            id=col(row, "id") or url,
            name=name,
            merchant=merchant,
            destination=col(row, "destination") or parse_destination(name),
            price=price,
            url=url,
            data_gb=parse_data(col(row, "data_gb")) or parse_data(f"{name} {desc}"),
            validity_days=parse_days(col(row, "validity_days")) or parse_days(f"{name} {desc}"),
        )
        found[item.id] = item
    return sorted(found.values(), key=lambda e: (e.destination, e.price))


def group_by_destination(esims: list[TravelEsim]) -> list[dict]:
    groups: dict[str, list[TravelEsim]] = defaultdict(list)
    for e in esims:
        groups[e.destination].append(e)
    out = [{"name": d, "path": slugify(d), "esims": sorted(items, key=lambda e: e.price),
            "from_price": min(i.price for i in items)} for d, items in groups.items()]
    # Most plans first (usually the popular destinations), then alphabetical.
    return sorted(out, key=lambda g: (-len(g["esims"]), g["name"]))
