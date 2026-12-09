"""All settings come from environment variables (GitHub Actions secrets/variables)."""

from __future__ import annotations

import os
from dataclasses import dataclass


def env(name: str, default: str = "") -> str:
    # GitHub passes unset secrets/variables as empty strings, so treat blank as unset.
    return (os.environ.get(name) or "").strip() or default


def require(name: str) -> str:
    value = env(name)
    if not value:
        raise SystemExit(f"Missing required setting: {name} (add it as a GitHub Actions secret)")
    return value


@dataclass
class SiteSettings:
    domain: str
    base_url: str
    contact_email: str

    @classmethod
    def load(cls) -> "SiteSettings":
        domain = env("SITE_DOMAIN", "snapinsight.co.uk")
        return cls(
            domain=domain,
            base_url=f"https://{domain}",
            contact_email=env("CONTACT_EMAIL", f"hello@{domain}"),
        )
