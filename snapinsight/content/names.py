"""The provider and network names the site knows about.

A news post's `affects` list may only use names from this set, so a typo cannot quietly make a callout
that never shows. The names come from files a person or the daily feed already keeps up to date:

- config/providers.yml and sample/providers.yml: provider names
- config/broadband.yml and sample/broadband.yml: broadband provider names
- config/price_rises.yml and sample/price_rises.yml: provider names
- config/deals.yml: the travel eSIM merchants and providers
- the newest snapshot in each data folder: the merchant and network of every SIM-only deal, the merchant
  of every travel eSIM and the provider of every broadband deal (so "what is in the current feed")

Matching ignores capitals and spaces at the ends. A missing file or folder simply adds nothing.
"""

from __future__ import annotations

import logging
from pathlib import Path

import yaml

from ..history.store import list_dates, load_snapshot

log = logging.getLogger("snapinsight")

ROOT = Path(__file__).resolve().parents[2]
CONFIG_FILES = ("providers.yml", "broadband.yml", "price_rises.yml", "deals.yml")


def _yaml(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        log.warning("Could not read %s while collecting provider names: %s", path, exc)
        return {}
    return raw if isinstance(raw, dict) else {}


def _names_in_config(folder: Path) -> list[str]:
    names: list[str] = []
    for filename in CONFIG_FILES:
        raw = _yaml(Path(folder) / filename)
        for entry in raw.get("providers") or []:
            if isinstance(entry, dict):
                names.append(entry.get("name"))
        for entry in raw.get("deals") or []:  # broadband.yml
            if isinstance(entry, dict):
                names.append(entry.get("provider"))
        esim = raw.get("travel_esim") or {}  # deals.yml
        if isinstance(esim, dict):
            names += list(esim.get("merchants") or [])
            names += [p.get("name") for p in esim.get("providers") or [] if isinstance(p, dict)]
    return names


def _names_in_latest_snapshot(data_dir: Path) -> list[str]:
    days = list_dates(Path(data_dir))
    snap = load_snapshot(Path(data_dir), days[-1]) if days else None
    if snap is None:
        return []
    names = []
    for kind in ("deals", "esims", "broadband"):
        for rec in snap.items(kind):
            names += [rec.get("merchant"), rec.get("network"), rec.get("provider")]
    return names


def known_provider_names(*, config_dirs: list[Path] | None = None, data_dirs: list[Path] | None = None) -> dict[str, str]:
    """{lowercase name: name as first written}, from the config folders and the newest snapshots."""
    names: list = []
    for folder in config_dirs if config_dirs is not None else [ROOT / "config"]:
        names += _names_in_config(Path(folder))
    for folder in data_dirs or []:
        names += _names_in_latest_snapshot(Path(folder))
    out: dict[str, str] = {}
    for name in names:
        text = str(name or "").strip()
        if text and text.casefold() not in out:
            out[text.casefold()] = text
    return out
