"""Facts about a provider that are not prices, read from config/providers.yml.

Examples: which mobile network a provider uses, its EU roaming rules, whether its plans need a
credit check. Every fact carries the page it came from (`source_url`) and the day someone read
that page (`checked_on`). A fact with no value, no source, or a `checked_on` older than 120
days (the same rule as price rises) is "not confirmed": pages say so in plain English and never
show it. Nothing is guessed, and a missing fact is never an error.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from ..pricing.true_cost import STALE_AFTER_DAYS

log = logging.getLogger("snapinsight")

# The facts a guide may ask for, with a plain-English name used in messages.
FIELDS = {
    "network": "which mobile network it uses",
    "eu_roaming": "EU roaming",
    "international_calls": "international calls",
    "credit_check": "credit check",
    "esim_supported": "eSIM support",
    "speed_cap": "speed cap",
    "five_g": "5G",
    "wifi_calling": "Wi-Fi calling",
}

# The facts shown in the "What you get" strip on a provider's deal pages, in display order, with the
# short label a visitor sees. Facts that are not confirmed are left out of the strip altogether.
STRIP_FIELDS = [
    ("network", "Network"),
    ("five_g", "5G"),
    ("wifi_calling", "Wi-Fi calling"),
    ("speed_cap", "Speed cap"),
    ("eu_roaming", "EU roaming"),
]


@dataclass
class ProviderFact:
    value: str
    source_url: str
    checked_on: date

    def is_stale(self, today: date) -> bool:
        return (today - self.checked_on).days > STALE_AFTER_DAYS


@dataclass
class Provider:
    name: str
    facts: dict[str, ProviderFact] = field(default_factory=dict)


def _fact(raw, provider: str, key: str) -> ProviderFact | None:
    """Return the fact, or None (with a warning) when it is empty or incomplete."""
    if not isinstance(raw, dict):
        return None
    value, url, checked = raw.get("value"), str(raw.get("source_url") or "").strip(), raw.get("checked_on")
    if value is None or str(value).strip() == "":
        return None  # an empty placeholder: the owner has not filled it in yet
    try:
        if not isinstance(checked, date):
            checked = date.fromisoformat(str(checked))
        if not url.startswith(("http://", "https://")):
            raise ValueError("source_url must start with http:// or https://")
    except ValueError as exc:
        log.warning("Ignoring provider fact %s.%s in providers.yml: %s", provider, key, exc)
        return None
    if isinstance(value, bool):
        value = "Yes" if value else "No"
    return ProviderFact(str(value).strip(), url, checked)


def load_providers(path: Path) -> dict[str, Provider]:
    """Read the config file into {lowercase provider name: Provider}. Missing file means none."""
    path = Path(path)
    if not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text()) or {}
    out: dict[str, Provider] = {}
    for item in raw.get("providers") or []:
        if not isinstance(item, dict) or not str(item.get("name") or "").strip():
            log.warning("Ignoring a providers.yml entry with no name")
            continue
        name = str(item["name"]).strip()
        facts = {}
        for key, body in (item.get("facts") or {}).items():
            if key not in FIELDS:
                log.warning("Ignoring unknown fact %r for %s in providers.yml (known: %s)",
                            key, name, ", ".join(FIELDS))
                continue
            fact = _fact(body, name, key)
            if fact:
                facts[key] = fact
        out[name.lower()] = Provider(name, facts)
    return out


def confirmed_fact(providers: dict[str, Provider], provider: str, field_name: str,
                   today: date) -> ProviderFact | None:
    """The fact if it exists and was checked within 120 days, otherwise None (not confirmed)."""
    entry = providers.get(provider.strip().lower())
    fact = entry.facts.get(field_name) if entry else None
    if fact is None:
        return None
    if fact.is_stale(today):
        log.warning("Provider fact %s.%s was last checked on %s (over %d days ago): treated as not confirmed",
                    entry.name, field_name, fact.checked_on, STALE_AFTER_DAYS)
        return None
    return fact


@dataclass
class StripFact:
    label: str
    value: str
    source_url: str
    checked_on: date


def find_provider(providers: dict[str, Provider], *names: str) -> Provider | None:
    """The first provider whose name matches one of `names`, ignoring capitals and spaces at the ends."""
    for name in names:
        entry = providers.get((name or "").strip().lower())
        if entry:
            return entry
    return None


def strip_facts(providers: dict[str, Provider], names: list[str], today: date) -> tuple[str, list[StripFact]]:
    """The confirmed facts for the "What you get" strip: (provider name, facts in display order).

    `names` are the merchant and/or network names of the deals on the page. Only confirmed facts
    (a value, a source and a `checked_on` within 120 days) are returned, so the strip never says
    "not confirmed": an empty list means the page shows no strip at all.
    """
    entry = find_provider(providers, *names)
    if entry is None:
        return "", []
    facts = []
    for key, label in STRIP_FIELDS:
        fact = confirmed_fact(providers, entry.name, key, today)
        if fact:
            facts.append(StripFact(label, fact.value, fact.source_url, fact.checked_on))
    return entry.name, facts
