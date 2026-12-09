"""Broadband deals, read from the hand-maintained file config/broadband.yml.

Why a file and not a feed: no broadband advertiser on Awin is confirmed to provide a product
feed (see docs/broadband-data.md), and headline broadband prices change rarely. So the owner
copies each approved provider's headline packages from the provider's own site into
config/broadband.yml, with the page they read and the day they read it.

Rules (the same honesty rules as the rest of the site):
- Nothing is guessed. An entry missing any required field is ignored and logged.
- An entry last checked more than 120 days ago counts as "not confirmed": it is left out of every
  table and logged as a warning. The same goes for a provider's "we cover this town" record.
- A provider may carry sourced facts about its network, CGNAT and router (`facts` in the providers list). Each
  has a value, a `source_url` and a `checked_on`; one that is empty, unsourced or over 120 days old is "not
  confirmed" and is never shown. The "Symmetrical" label is worked out from a deal's own two speeds, not stored.
- Availability depends on the exact address. Nothing here says a deal is available anywhere.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Protocol

import yaml

from ..content.providers import ProviderFact, StripFact, _fact
from .broadband_areas import AreaFigures, load_areas
from .feed import slugify

log = logging.getLogger("snapinsight")

STALE_AFTER_DAYS = 120  # same rule as config/price_rises.yml and config/providers.yml

FULL_FIBRE, PART_FIBRE, CABLE = "full fibre", "part fibre", "cable"
TECHNOLOGIES = (FULL_FIBRE, PART_FIBRE, CABLE)

# The provider facts shown in the "What you get" strip on /broadband/provider/<slug>/, in display order, with the
# short label a visitor sees. `network` is who owns the cables ("Openreach", "CityFibre", "own network"), `cgnat`
# says whether the provider shares one internet address between many customers and whether a public one is
# offered, `router` summarises the router supplied. Unconfirmed facts are left out of the strip altogether.
FACT_FIELDS = [("network", "Network"), ("cgnat", "CGNAT"), ("router", "Router")]

# /broadband/<word>/ pages that already mean something else: a town with one of these names
# would clash with them, so it is skipped (and logged).
RESERVED_TOWN_SLUGS = {"full-fibre", "no-contract", "provider"}


@dataclass
class BroadbandDeal:
    """One package from one provider. Shares the field names the SIM code uses (id, price, upfront,
    contract_months, url, merchant, network, name), so price history, badges and the total-cost
    calculation work on it without being copied."""

    provider: str
    package: str
    download_mbps: float
    upload_mbps: float
    technology: str  # one of TECHNOLOGIES
    price: float  # monthly price in pounds (the file calls it monthly_price)
    upfront: float  # one-off cost in pounds (the file calls it upfront_cost), 0 if the provider says none
    contract_months: int  # 1 or less means no contract (rolling monthly)
    url: str  # your tracked affiliate link
    source_url: str  # the provider's own page the figures were read from
    checked_on: date
    id: str = ""

    def __post_init__(self) -> None:
        if not self.id:
            self.id = slugify(f"{self.provider} {self.package}")

    kind = "broadband"

    @property
    def name(self) -> str:
        return f"{self.provider} {self.package}"

    @property
    def merchant(self) -> str:  # lets price-rise lookups (config/price_rises.yml) find the provider
        return self.provider

    @property
    def network(self) -> str:
        return self.provider

    @property
    def monthly_price(self) -> float:
        return self.price

    @property
    def upfront_cost(self) -> float:
        return self.upfront

    @property
    def provider_slug(self) -> str:
        return slugify(self.provider)

    @property
    def is_symmetrical(self) -> bool:
        """Upload speed equals download speed. Worked out from the deal's own stored speeds, never stored."""
        return self.upload_mbps == self.download_mbps

    @property
    def is_full_fibre(self) -> bool:
        return self.technology == FULL_FIBRE

    @property
    def no_contract(self) -> bool:
        return self.contract_months <= 1

    @property
    def contract_label(self) -> str:
        return "No contract (rolling monthly)" if self.no_contract else f"{self.contract_months} months"

    @property
    def download_label(self) -> str:
        return _mbps_label(self.download_mbps)

    @property
    def upload_label(self) -> str:
        return _mbps_label(self.upload_mbps)

    def is_stale(self, today: date) -> bool:
        return (today - self.checked_on).days > STALE_AFTER_DAYS


def _mbps_label(mbps: float) -> str:
    return f"{mbps:g}Mbps"


@dataclass
class ProviderTown:
    """A provider's own coverage page names this town. We link to that page; we never infer coverage."""

    town: str
    source_url: str
    checked_on: date

    @property
    def slug(self) -> str:
        return slugify(self.town)


@dataclass
class BroadbandProvider:
    name: str
    address_checker_url: str = ""  # the provider's own "check your address" page
    towns: list[ProviderTown] = field(default_factory=list)
    facts: dict[str, ProviderFact] = field(default_factory=dict)  # confirmed only (see FACT_FIELDS)

    @property
    def slug(self) -> str:
        return slugify(self.name)

    def strip_facts(self) -> list[StripFact]:
        """Confirmed facts for the "What you get" strip, in display order. Empty means no strip at all."""
        return [StripFact(label, self.facts[key].value, self.facts[key].source_url, self.facts[key].checked_on)
                for key, label in FACT_FIELDS if key in self.facts]


class BroadbandFeedLoader(Protocol):
    """OPTIONAL HOOK for a future feed loader. Nothing implements this today.

    If a provider ever shows up in Awin's Create-a-feed (see docs/broadband-data.md), write a class
    with this one method, turn the feed rows into BroadbandDeal records (each with the provider's
    own `source_url` and a `checked_on` date) and pass it to `load_broadband(feed_loaders=[...])`.
    Deals from a loader go through the same checks as the file's: incomplete or stale ones are
    dropped. A deal in config/broadband.yml wins over a loader's deal with the same id.
    """

    def load(self, today: date) -> list[BroadbandDeal]:
        ...


@dataclass
class TownPage:
    slug: str
    name: str
    area: AreaFigures | None
    providers: list["TownProvider"]


@dataclass
class TownProvider:
    provider: BroadbandProvider
    coverage: ProviderTown
    cheapest: BroadbandDeal | None  # cheapest confirmed deal, None if we have none for this provider


@dataclass
class BroadbandData:
    deals: list[BroadbandDeal] = field(default_factory=list)  # confirmed only, cheapest first
    providers: dict[str, BroadbandProvider] = field(default_factory=dict)  # slug -> provider
    areas: list[AreaFigures] = field(default_factory=list)
    stale: list[BroadbandDeal] = field(default_factory=list)  # left out because they are too old
    ignored: list[str] = field(default_factory=list)  # reasons for entries that were incomplete

    @property
    def full_fibre(self) -> list[BroadbandDeal]:
        return [d for d in self.deals if d.is_full_fibre]

    @property
    def no_contract(self) -> list[BroadbandDeal]:
        return [d for d in self.deals if d.no_contract]

    def provider_groups(self) -> list[dict]:
        """One entry per provider that has at least one confirmed deal, cheapest provider first."""
        groups: dict[str, list[BroadbandDeal]] = {}
        for d in self.deals:
            groups.setdefault(d.provider_slug, []).append(d)
        out = [{"slug": slug, "name": deals[0].provider, "deals": deals, "from_price": deals[0].price}
               for slug, deals in groups.items()]
        return sorted(out, key=lambda g: (g["from_price"], g["name"]))

    def town_pages(self) -> list[TownPage]:
        """A town page needs real data: Ofcom area figures, or a provider whose own page names the town."""
        names: dict[str, str] = {}
        for area in self.areas:
            names[area.slug] = area.town
        by_town: dict[str, list[TownProvider]] = {}
        for prov in self.providers.values():
            mine = [d for d in self.deals if d.provider_slug == prov.slug]
            cheapest = mine[0] if mine else None  # self.deals is sorted cheapest first
            for t in prov.towns:
                names.setdefault(t.slug, t.town)
                by_town.setdefault(t.slug, []).append(TownProvider(prov, t, cheapest))
        areas = {a.slug: a for a in self.areas}
        pages = []
        for slug in sorted(names):
            if slug in RESERVED_TOWN_SLUGS:
                log.warning("Town %r would clash with a broadband page of the same name: skipped", names[slug])
                continue
            provs = sorted(by_town.get(slug, []), key=lambda p: (p.cheapest is None,
                                                                   p.cheapest.price if p.cheapest else 0,
                                                                   p.provider.name))
            pages.append(TownPage(slug, names[slug], areas.get(slug), provs))
        return pages


# ---- reading the file -----------------------------------------------------------------------

def _as_date(value) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _number(value, label: str, minimum: float = 0.0) -> float:
    if isinstance(value, bool) or value is None or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number")
    if value < minimum:
        raise ValueError(f"{label} must be at least {minimum:g}")
    return float(value)


def _text(item: dict, key: str) -> str:
    value = item.get(key)
    if value is None or not str(value).strip():
        raise ValueError(f"{key} is missing")
    return str(value).strip()


def _web_address(item: dict, key: str) -> str:
    value = _text(item, key)
    if not re.match(r"https?://\S+$", value):
        raise ValueError(f"{key} must be a web address starting http:// or https://")
    return value


def normalise_technology(value) -> str:
    text = re.sub(r"[\s_-]+", " ", str(value or "")).strip().lower()
    if text not in TECHNOLOGIES:
        raise ValueError(f"technology must be one of: {', '.join(TECHNOLOGIES)}")
    return text


def parse_deal(item: dict, today: date) -> BroadbandDeal:
    """Raise ValueError (saying what is wrong) if the entry is not complete and sensible."""
    if not isinstance(item, dict):
        raise ValueError("entry is not a list of fields")
    try:
        checked = _as_date(item.get("checked_on"))
    except (TypeError, ValueError):
        raise ValueError("checked_on must be a date like 2026-12-09") from None
    if checked > today:
        raise ValueError("checked_on is in the future")
    months = item.get("contract_months")
    if isinstance(months, bool) or not isinstance(months, int) or months < 0:
        raise ValueError("contract_months must be a whole number (1 means no contract)")
    deal = BroadbandDeal(
        provider=_text(item, "provider"),
        package=_text(item, "package"),
        download_mbps=_number(item.get("download_mbps"), "download_mbps", 1),
        upload_mbps=_number(item.get("upload_mbps"), "upload_mbps", 1),
        technology=normalise_technology(item.get("technology")),
        price=_number(item.get("monthly_price"), "monthly_price"),
        upfront=_number(item.get("upfront_cost"), "upfront_cost"),
        contract_months=months,
        url=_web_address(item, "url"),
        source_url=_web_address(item, "source_url"),
        checked_on=checked,
        id=str(item.get("id") or "").strip(),
    )
    return deal


def _parse_provider(item: dict, today: date) -> BroadbandProvider:
    if not isinstance(item, dict):
        raise ValueError("entry is not a list of fields")
    name = _text(item, "name")
    checker = ""
    if item.get("address_checker_url"):
        checker = _web_address(item, "address_checker_url")
    towns = []
    for t in item.get("towns") or []:
        try:
            if not isinstance(t, dict):
                raise ValueError("entry is not a list of fields")
            checked = _as_date(t.get("checked_on"))
            if checked > today:
                raise ValueError("checked_on is in the future")
            town = ProviderTown(_text(t, "town"), _web_address(t, "source_url"), checked)
        except (TypeError, ValueError) as exc:
            log.warning("Ignoring town %r for %s in broadband.yml: %s", (t or {}).get("town") if isinstance(t, dict) else t,
                        name, exc)
            continue
        if (today - town.checked_on).days > STALE_AFTER_DAYS:
            log.warning("Coverage record for %s in %s was last checked on %s (over %d days ago): not confirmed, left out",
                        name, town.town, town.checked_on, STALE_AFTER_DAYS)
            continue
        towns.append(town)
    facts: dict[str, ProviderFact] = {}
    raw_facts = item.get("facts") or {}
    if not isinstance(raw_facts, dict):
        log.warning("Ignoring facts for %s in broadband.yml: must be a list of name: value lines", name)
        raw_facts = {}
    known = dict(FACT_FIELDS)
    for key, body in raw_facts.items():
        if key not in known:
            log.warning("Ignoring unknown fact %r for %s in broadband.yml (known: %s)", key, name, ", ".join(known))
            continue
        fact = _fact(body, name, key)  # None for an empty placeholder or an incomplete entry
        if fact is None:
            continue
        if fact.checked_on > today:
            log.warning("Ignoring fact %s.%s in broadband.yml: checked_on is in the future", name, key)
            continue
        if fact.is_stale(today):
            log.warning("Broadband fact %s.%s was last checked on %s (over %d days ago): not confirmed, left out",
                        name, key, fact.checked_on, STALE_AFTER_DAYS)
            continue
        facts[key] = fact
    return BroadbandProvider(name=name, address_checker_url=checker, towns=towns, facts=facts)


def load_broadband(path: Path, today: date, areas_path: Path | None = None,
                   feed_loaders: list[BroadbandFeedLoader] | None = None) -> BroadbandData:
    """Read config/broadband.yml (and config/broadband_areas.yml). Missing or empty files give empty data."""
    data = BroadbandData()
    path = Path(path)
    raw = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.exists() else {}

    candidates: list[BroadbandDeal] = []
    for item in raw.get("deals") or []:
        label = f"{item.get('provider')} {item.get('package')}" if isinstance(item, dict) else repr(item)
        try:
            candidates.append(parse_deal(item, today))
        except ValueError as exc:
            msg = f"Ignoring incomplete broadband entry {label!r} in {path.name}: {exc}"
            log.warning(msg)
            data.ignored.append(msg)

    # -- optional feed loaders: the hook for later. Config entries win on a clash. -------------
    seen = {d.id for d in candidates}
    for loader in feed_loaders or []:
        for d in loader.load(today):
            if d.id in seen:
                continue
            seen.add(d.id)
            candidates.append(d)

    confirmed, ids = [], set()
    for d in candidates:
        if d.id in ids:
            msg = f"Ignoring duplicate broadband entry {d.name!r} (id {d.id})"
            log.warning(msg)
            data.ignored.append(msg)
            continue
        ids.add(d.id)
        if d.is_stale(today):
            log.warning("Broadband entry %s was last checked on %s (over %d days ago): treated as not confirmed",
                        d.name, d.checked_on, STALE_AFTER_DAYS)
            data.stale.append(d)
            continue
        confirmed.append(d)
    data.deals = sorted(confirmed, key=lambda d: (d.price, d.upfront, d.name))

    for item in raw.get("providers") or []:
        try:
            prov = _parse_provider(item, today)
        except ValueError as exc:
            log.warning("Ignoring incomplete broadband provider entry in %s: %s", path.name, exc)
            continue
        data.providers[prov.slug] = prov

    if areas_path is not None:
        data.areas = load_areas(Path(areas_path))
    return data
