"""Weekly delivery: find paying subscribers, upload the file privately, email each a link.

No server needed. The CSV sits in a private bucket and each subscriber gets a
download link that stops working after a few days (a "presigned" URL).
"""

from __future__ import annotations

import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Callable, Iterable

import requests

LS_API = "https://api.lemonsqueezy.com/v1"
# A cancelled subscription keeps access until the end of the period already paid for.
LIVE_STATUSES = {"active", "on_trial", "past_due"}


@dataclass(frozen=True)
class Subscriber:
    email: str
    name: str


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def is_entitled(attrs: dict, now: datetime, variant_ids: set[str]) -> bool:
    if variant_ids and str(attrs.get("variant_id")) not in variant_ids:
        return False
    status = attrs.get("status")
    if status in LIVE_STATUSES:
        return True
    if status == "cancelled":
        ends_at = _parse_time(attrs.get("ends_at"))
        return ends_at is not None and ends_at > now
    return False


def fetch_subscribers(api_key: str, store_id: str, variant_ids: set[str],
                      session: requests.Session | None = None,
                      now: datetime | None = None) -> list[Subscriber]:
    session = session or requests.Session()
    now = now or datetime.now(timezone.utc)
    headers = {"Accept": "application/vnd.api+json", "Authorization": f"Bearer {api_key}"}
    url: str | None = f"{LS_API}/subscriptions"
    params: dict | None = {"filter[store_id]": store_id, "page[size]": 100}
    found: dict[str, Subscriber] = {}
    while url:
        resp = session.get(url, headers=headers, params=params, timeout=30)
        resp.raise_for_status()
        body = resp.json()
        for row in body.get("data", []):
            attrs = row.get("attributes", {})
            email = (attrs.get("user_email") or "").strip().lower()
            if email and is_entitled(attrs, now, variant_ids):
                found[email] = Subscriber(email=email, name=attrs.get("user_name") or "")
        url = (body.get("links") or {}).get("next")
        params = None  # the "next" link already carries the query string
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
columns to find companies in your patch.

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
