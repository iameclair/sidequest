"""Weekly delivery: find paying subscribers, upload the file privately, email each a link.

No server needed. The CSV sits in a private bucket and each subscriber gets a
download link that stops working after a few days (a "presigned" URL).
"""

from __future__ import annotations

import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from typing import Callable, Iterable

import requests

STRIPE_API = "https://api.stripe.com/v1"
# In Stripe a cancelled subscription stays "active" until the paid period ends,
# so these statuses are exactly the people who should get this week's file.
LIVE_STATUSES = {"active", "trialing", "past_due"}


@dataclass(frozen=True)
class Subscriber:
    email: str
    name: str


def subscription_prices(sub: dict) -> set[str]:
    return {item["price"]["id"] for item in (sub.get("items") or {}).get("data", []) if item.get("price")}


def is_entitled(sub: dict, price_ids: set[str]) -> bool:
    if sub.get("status") not in LIVE_STATUSES:
        return False
    return not price_ids or bool(subscription_prices(sub) & price_ids)


def fetch_subscribers(secret_key: str, price_ids: set[str],
                      session: requests.Session | None = None) -> list[Subscriber]:
    """Everyone with a live subscription to one of `price_ids` (all prices if empty)."""
    session = session or requests.Session()
    found: dict[str, Subscriber] = {}
    params: dict = {"status": "all", "limit": 100, "expand[]": "data.customer"}
    while True:
        resp = session.get(f"{STRIPE_API}/subscriptions", params=params,
                           auth=(secret_key, ""), timeout=30)
        resp.raise_for_status()
        body = resp.json()
        rows = body.get("data", [])
        for sub in rows:
            customer = sub.get("customer") if isinstance(sub.get("customer"), dict) else {}
            email = (customer.get("email") or "").strip().lower()
            if email and is_entitled(sub, price_ids):
                found[email] = Subscriber(email=email, name=customer.get("name") or "")
        if not body.get("has_more") or not rows:
            break
        params["starting_after"] = rows[-1]["id"]
    return sorted(found.values(), key=lambda s: s.email)


def upload_and_sign(path: Path, key: str, *, bucket: str, endpoint: str, region: str,
                    access_key_id: str, secret_access_key: str, expires_days: int) -> str:
    import boto3  # imported here so the site build doesn't need it

    client = boto3.client(
        "s3",
        endpoint_url=endpoint or None,
        region_name=region if endpoint else (region if region != "auto" else "eu-west-2"),
        aws_access_key_id=access_key_id,
        aws_secret_access_key=secret_access_key,
    )
    client.upload_file(str(path), bucket, key, ExtraArgs={"ContentType": "text/csv"})
    return client.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket, "Key": key,
                "ResponseContentDisposition": f'attachment; filename="{path.name}"'},
        ExpiresIn=min(expires_days, 7) * 24 * 3600,  # S3 caps presigned links at 7 days
    )


def compose_email(sub: Subscriber, *, mail_from: str, week: str, link: str,
                  summary: dict, link_days: int, site_url: str) -> EmailMessage:
    greeting = f"Hi {sub.name.split()[0]}," if sub.name.strip() else "Hi,"
    sectors = "\n".join(f"  - {name}: {n}" for name, n in summary["top_sectors"][:5])
    msg = EmailMessage()
    msg["Subject"] = f"SnapInsight new UK companies – {week} ({summary['trading']:,} trading companies)"
    msg["From"] = mail_from
    msg["To"] = sub.email
    msg.set_content(
        f"""{greeting}

This week's list of newly registered UK companies is ready.

{summary['total']:,} new companies, {summary['trading']:,} of them trading (not dormant).

Biggest sectors this week:
{sectors}

Download (CSV, opens in Excel or Google Sheets):
{link}

The link works for {min(link_days, 7)} days. Filter by the postcode_area or sector
columns to find companies in your patch. {summary.get('virtual_office', 0):,} trading companies
this week are registered at shared addresses (formation agents, virtual offices):
filter likely_virtual_office = False to see only businesses at their own address.

Source: Companies House, reused under the Open Government Licence.

SnapInsight
{site_url}
"""
    )
    return msg


def send_all(messages: Iterable[EmailMessage], *, host: str, port: int, user: str, password: str,
             smtp_factory: Callable[..., smtplib.SMTP] | None = None) -> int:
    context = ssl.create_default_context()
    if smtp_factory is None:
        smtp_factory = smtplib.SMTP_SSL if port == 465 else smtplib.SMTP
    sent = 0
    if port == 465:
        server = smtp_factory(host, port, context=context, timeout=60)
    else:
        server = smtp_factory(host, port, timeout=60)
        server.starttls(context=context)
    with server:
        server.login(user, password)
        for msg in messages:
            server.send_message(msg)
            sent += 1
    return sent
