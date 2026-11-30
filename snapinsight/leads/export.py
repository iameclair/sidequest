"""Turn raw Companies House records into a clean lead list plus summary stats."""

from __future__ import annotations

import csv
from collections import Counter
from dataclasses import asdict, dataclass, fields
from datetime import date, timedelta
from pathlib import Path
from typing import Iterable

from .postcodes import area_name, postcode_area
from .sic import is_dormant, primary_sector

COMPANY_TYPES = {
    "ltd": "Private limited company",
    "plc": "Public limited company",
    "llp": "Limited liability partnership",
    "private-limited-guarant-nsc": "Limited by guarantee",
    "private-limited-guarant-nsc-limited-exemption": "Limited by guarantee",
    "private-unlimited": "Private unlimited company",
    "limited-partnership": "Limited partnership",
    "scottish-partnership": "Scottish partnership",
    "charitable-incorporated-organisation": "Charitable incorporated organisation",
    "scottish-charitable-incorporated-organisation": "Charitable incorporated organisation",
    "registered-society-non-jurisdictional": "Registered society",
}


@dataclass
class Lead:
    company_number: str
    company_name: str
    incorporated_on: str
    company_type: str
    sector: str
    sic_codes: str
    is_dormant: bool
    address_line_1: str
    address_line_2: str
    locality: str
    postcode: str
    postcode_area: str
    area_name: str
    companies_house_url: str


CSV_COLUMNS = [f.name for f in fields(Lead)]


def to_lead(item: dict) -> Lead:
    address = item.get("registered_office_address") or {}
    codes = item.get("sic_codes") or []
    postcode = (address.get("postal_code") or "").strip().upper()
    area = postcode_area(postcode)
    number = item.get("company_number", "")
    raw_type = item.get("company_type", "")
    return Lead(
        company_number=number,
        company_name=(item.get("company_name") or "").strip(),
        incorporated_on=item.get("date_of_creation", ""),
        company_type=COMPANY_TYPES.get(raw_type, raw_type.replace("-", " ").capitalize()),
        sector=primary_sector(codes),
        sic_codes=";".join(codes),
        is_dormant=is_dormant(codes),
        address_line_1=(address.get("address_line_1") or "").strip(),
        address_line_2=(address.get("address_line_2") or "").strip(),
        locality=(address.get("locality") or "").strip(),
        postcode=postcode,
        postcode_area=area,
        area_name=area_name(area),
        companies_house_url=f"https://find-and-update.company-information.service.gov.uk/company/{number}",
    )


def clean(items: Iterable[dict]) -> list[Lead]:
    """Convert, drop duplicates (pages can overlap) and sort newest first."""
    seen: set[str] = set()
    leads: list[Lead] = []
    for item in items:
        number = item.get("company_number")
        if not number or number in seen:
            continue
        seen.add(number)
        leads.append(to_lead(item))
    leads.sort(key=lambda l: (l.incorporated_on, l.company_name), reverse=True)
    return leads


def write_csv(leads: list[Lead], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    # utf-8-sig so Excel opens names with accents correctly.
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for lead in leads:
            writer.writerow(asdict(lead))
    return path


def week_range(today: date) -> tuple[date, date]:
    """The seven full days before `today` (yesterday back six more days).

    Companies House can take a day to publish, so yesterday is the newest day we ask for.
    """
    end = today - timedelta(days=1)
    return end - timedelta(days=6), end


def week_label(end: date) -> str:
    year, week, _ = end.isocalendar()
    return f"{year}-W{week:02d}"


def summarise(leads: list[Lead], top_n: int = 10) -> dict:
    trading = [l for l in leads if not l.is_dormant]
    by_day = Counter(l.incorporated_on for l in leads)
    return {
        "total": len(leads),
        "trading": len(trading),
        "by_day": sorted(by_day.items()),
        "top_sectors": Counter(l.sector for l in trading).most_common(top_n),
        "top_areas": [
            (f"{area} ({area_name(area)})" if area_name(area) else area, n)
            for area, n in Counter(l.postcode_area for l in trading if l.postcode_area).most_common(top_n)
        ],
    }


def sample(leads: list[Lead], n: int = 10) -> list[Lead]:
    """A spread of trading companies for the public preview (one per sector where possible)."""
    picked: list[Lead] = []
    sectors_used: set[str] = set()
    for lead in leads:
        if lead.is_dormant or lead.sector in sectors_used:
            continue
        picked.append(lead)
        sectors_used.add(lead.sector)
        if len(picked) == n:
            break
    return picked
