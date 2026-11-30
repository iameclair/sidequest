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
    leads_checkout_url: str
    leads_price: str
    contact_email: str

    @classmethod
    def load(cls) -> "SiteSettings":
        domain = env("SITE_DOMAIN", "snapinsight.co.uk")
        return cls(
            domain=domain,
            base_url=f"https://{domain}",
            leads_checkout_url=env("LEADS_CHECKOUT_URL", "#"),
            leads_price=env("LEADS_PRICE", "£19/month"),
            contact_email=env("CONTACT_EMAIL", f"hello@{domain}"),
        )


@dataclass
class DeliverySettings:
    lemonsqueezy_api_key: str
    lemonsqueezy_store_id: str
    lemonsqueezy_variant_ids: set[str]
    s3_endpoint: str
    s3_region: str
    s3_bucket: str
    s3_access_key_id: str
    s3_secret_access_key: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    mail_from: str
    link_days: int

    @classmethod
    def load(cls) -> "DeliverySettings":
        variants = {v.strip() for v in env("LEMONSQUEEZY_VARIANT_IDS").split(",") if v.strip()}
        return cls(
            lemonsqueezy_api_key=require("LEMONSQUEEZY_API_KEY"),
            lemonsqueezy_store_id=require("LEMONSQUEEZY_STORE_ID"),
            lemonsqueezy_variant_ids=variants,
            s3_endpoint=env("S3_ENDPOINT"),  # blank = AWS S3; set for Cloudflare R2 etc.
            s3_region=env("S3_REGION", "auto"),
            s3_bucket=require("S3_BUCKET"),
            s3_access_key_id=require("S3_ACCESS_KEY_ID"),
            s3_secret_access_key=require("S3_SECRET_ACCESS_KEY"),
            smtp_host=require("SMTP_HOST"),
            smtp_port=int(env("SMTP_PORT", "587")),
            smtp_user=require("SMTP_USER"),
            smtp_password=require("SMTP_PASSWORD"),
            mail_from=require("MAIL_FROM"),
            link_days=int(env("DOWNLOAD_LINK_DAYS", "7")),
        )
