"""Read an affiliate product feed (CSV, optionally gzipped) into tidy Deal records."""

from __future__ import annotations

import csv
import gzip
import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import requests
import yaml

UNLIMITED = float("inf")


@dataclass
class Deal:
    id: str
    name: str
    merchant: str
    network: str
    price: float
    url: str
    image: str = ""
    description: str = ""
    data_gb: float | None = None  # UNLIMITED for unlimited plans, None if unknown
    contract_months: int | None = None
    upfront: float = 0.0

    @property
    def data_label(self) -> str:
        if self.data_gb is None:
            return "–"
        if self.data_gb == UNLIMITED:
            return "Unlimited"
        return f"{self.data_gb:g}GB"

    @property
    def contract_label(self) -> str:
        if self.contract_months is None:
            return "–"
        if self.contract_months <= 1:
            return "30-day rolling"
        return f"{self.contract_months} months"


@dataclass
class FeedConfig:
    columns: dict[str, str]
    include_keywords: list[str] = field(default_factory=list)
    exclude_keywords: list[str] = field(default_factory=list)
    pages: list[dict] = field(default_factory=list)
    network_pages: bool = True
    sim_providers: list = field(default_factory=list)
    broadband_providers: list = field(default_factory=list)
    travel_esim: dict = field(default_factory=dict)

    def partner_logos(self) -> dict:
        """Lowercase provider name -> logo path (under static/) for every provider entry that has one.

        Logos are the official files each brand supplies on Awin; a provider without one shows its name.
        """
        entries = [*self.sim_providers, *self.broadband_providers, *(self.travel_esim.get("providers") or [])]
        return {str(e["name"]).strip().lower(): str(e["logo"]).strip()
                for e in entries if e.get("name") and e.get("logo")}

    def partner_name_colours(self) -> dict:
        """Lowercase provider name -> text colour for its name, used only when it has no logo."""
        entries = [*self.sim_providers, *self.broadband_providers, *(self.travel_esim.get("providers") or [])]
        out = {}
        for e in entries:
            colour = str(e.get("name_colour") or "").strip()
            if e.get("name") and re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
                out[str(e["name"]).strip().lower()] = colour
        return out

    def esim_config(self):
        from .esim import EsimConfig  # local import: esim.py imports this module
        return EsimConfig.from_raw(self.travel_esim)

    @classmethod
    def load(cls, path: Path) -> "FeedConfig":
        raw = yaml.safe_load(path.read_text()) or {}
        return cls(
            columns={k: (v or "") for k, v in (raw.get("columns") or {}).items()},
            include_keywords=[k.lower() for k in raw.get("include_keywords") or []],
            exclude_keywords=[k.lower() for k in raw.get("exclude_keywords") or []],
            pages=raw.get("pages") or [],
            network_pages=bool(raw.get("network_pages", True)),
            travel_esim=raw.get("travel_esim") or {},
            sim_providers=[p for p in raw.get("sim_providers") or [] if p.get("name") and p.get("url")],
            broadband_providers=[p for p in raw.get("broadband_providers") or [] if p.get("name") and p.get("url")],
        )


_PRICE_RE = re.compile(r"-?\d+(?:\.\d+)?")
_DATA_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(GB|MB|TB)\b", re.I)
_MONTHS_RE = re.compile(r"(\d{1,2})\s*-?\s*(?:month|mth|mo)s?\b", re.I)
_ROLLING_RE = re.compile(r"\b(30[\s-]?day|1[\s-]?month|rolling|no contract)\b", re.I)


def parse_price(value: str | None) -> float | None:
    if not value:
        return None
    match = _PRICE_RE.search(value.replace(",", ""))
    return float(match.group()) if match else None


def parse_data(text: str | None) -> float | None:
    if not text:
        return None
    # "Unlimited data" is unambiguous. A plain "unlimited" often means calls and texts
    # ("30GB data with unlimited calls"), so a GB figure wins over it.
    if re.search(r"\bunlimited\s+(?:[45]g\s+)?data\b", text, re.I):
        return UNLIMITED
    match = _DATA_RE.search(text)
    if match:
        amount, unit = float(match.group(1)), match.group(2).upper()
        return {"MB": amount / 1000, "GB": amount, "TB": amount * 1000}[unit]
    if re.search(r"\bunlimited\b(?!\s+(?:uk\s+)?(?:calls|texts|minutes|mins))", text, re.I):
        return UNLIMITED
    try:  # a bare number in a dedicated data column means GB
        return float(text)
    except ValueError:
        return None


def parse_months(text: str | None) -> int | None:
    if not text:
        return None
    if _ROLLING_RE.search(text):
        return 1
    match = _MONTHS_RE.search(text)
    if match:
        return int(match.group(1))
    return int(text) if text.strip().isdigit() else None


def _decode(raw: bytes) -> str:
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    elif raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            raw = zf.read(zf.namelist()[0])
    return raw.decode("utf-8-sig", errors="replace")


def load_feed_text(source: str) -> str:
    """`source` is a URL (from the DEALS_FEED_URL secret) or a local file path."""
    if source.startswith(("http://", "https://")):
        resp = requests.get(source, timeout=120)
        resp.raise_for_status()
        return _decode(resp.content)
    return _decode(Path(source).read_bytes())


def _col(row: dict, cfg: FeedConfig, key: str) -> str:
    column = cfg.columns.get(key, "")
    return (row.get(column) or "").strip() if column else ""


def parse_feed(text: str, cfg: FeedConfig) -> list[Deal]:
    """UK SIM-only deals. Travel eSIMs in the same feed are left out (see esim.py)."""
    esim_cfg = cfg.esim_config()
    deals: dict[str, Deal] = {}
    for row in csv.DictReader(io.StringIO(text)):
        name = _col(row, cfg, "name")
        if esim_cfg.is_travel_esim(_col(row, cfg, "merchant"), name):
            continue
        price = parse_price(_col(row, cfg, "price"))
        url = _col(row, cfg, "url")
        if not name or price is None or not url:
            continue
        haystack = f"{name} {row.get('merchant_category', '')} {row.get('category_name', '')}".lower()
        if cfg.include_keywords and not any(k in haystack for k in cfg.include_keywords):
            continue
        if any(k in haystack for k in cfg.exclude_keywords):
            continue
        description = _col(row, cfg, "description")
        merchant = _col(row, cfg, "merchant")
        deal = Deal(
            id=_col(row, cfg, "id") or url,
            name=name,
            merchant=merchant,
            network=_col(row, cfg, "network") or merchant,
            price=price,
            url=url,
            image=_col(row, cfg, "image"),
            description=description,
            data_gb=parse_data(_col(row, cfg, "data_gb")) or parse_data(f"{name} {description}"),
            contract_months=parse_months(_col(row, cfg, "contract_months")) or parse_months(f"{name} {description}"),
            upfront=parse_price(_col(row, cfg, "upfront")) or 0.0,
        )
        deals[deal.id] = deal  # last row wins if the feed repeats a product
    return sorted(deals.values(), key=lambda d: (d.price, d.name))


def apply_filters(deals: list[Deal], filters: dict) -> list[Deal]:
    out = []
    for d in deals:
        if "max_price" in filters and d.price > float(filters["max_price"]):
            continue
        if filters.get("unlimited") and d.data_gb != UNLIMITED:
            continue
        if "min_data_gb" in filters and (d.data_gb is None or d.data_gb < float(filters["min_data_gb"])):
            continue
        if "max_contract_months" in filters and (d.contract_months is None or d.contract_months > int(filters["max_contract_months"])):
            continue
        if "min_contract_months" in filters and (d.contract_months is None or d.contract_months < int(filters["min_contract_months"])):
            continue
        if "network" in filters and d.network.lower() != str(filters["network"]).lower():
            continue
        out.append(d)
    return out


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "other"
