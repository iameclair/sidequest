"""Command line entry point.

  python -m snapinsight build-site [--out _site] [--sample]
  python -m snapinsight export-leads [--out out/]     # write this week's CSV locally
  python -m snapinsight send-leads [--dry-run]        # weekly subscriber delivery
  python -m snapinsight send-leads --test-to you@x    # send only to one address (skips Stripe)
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date, timedelta
from pathlib import Path

from .config import DeliverySettings, SiteSettings, env
from .leads import export

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_COMPANIES = ROOT / "sample" / "companies_sample.json"
SAMPLE_FEED = ROOT / "sample" / "deals_feed_sample.csv"
DEALS_CONFIG = ROOT / "config" / "deals.yml"

log = logging.getLogger("snapinsight")


def _fetch_week(today: date, use_sample: bool) -> tuple[list[export.Lead], tuple[date, date]]:
    start, end = export.week_range(today)
    if use_sample:
        items = json.loads(SAMPLE_COMPANIES.read_text())
        # Shift sample dates into the current week so previews look realistic.
        for i, item in enumerate(items):
            item["date_of_creation"] = (end - timedelta(days=i % 7)).isoformat()
    else:
        from .leads.companies_house import CompaniesHouseClient
        client = CompaniesHouseClient(env("COMPANIES_HOUSE_API_KEY"))
        items = list(client.incorporated_between(start, end))
    leads = export.clean(items)
    log.info("Fetched %d companies incorporated %s to %s", len(leads), start, end)
    return leads, (start, end)


def cmd_build_site(args) -> int:
    from .deals.feed import FeedConfig, load_feed_text, parse_feed
    from .site.build import SiteBuilder

    settings = SiteSettings.load()
    use_sample = args.sample

    leads_summary, leads_sample, week = None, [], None
    if use_sample or env("COMPANIES_HOUSE_API_KEY"):
        try:
            leads, week = _fetch_week(date.today(), use_sample)
            leads_summary, leads_sample = export.summarise(leads), export.sample(leads)
            log.info("%d trading, %d at shared registration addresses; top areas: %s",
                     leads_summary["trading"], leads_summary["virtual_office"], leads_summary["top_areas"][:5])
        except Exception as exc:  # keep the site up even if Companies House has a bad day
            log.error("Leads preview skipped: %s", exc)
    else:
        log.warning("COMPANIES_HOUSE_API_KEY not set: leads preview will be empty")

    from .deals.esim import parse_esims

    deals, esims, feed_cfg = None, None, FeedConfig.load(DEALS_CONFIG)
    feed_source = str(SAMPLE_FEED) if use_sample else env("DEALS_FEED_URL")
    if feed_source:
        try:
            feed_text = load_feed_text(feed_source)
            deals = parse_feed(feed_text, feed_cfg)
            esims = parse_esims(feed_text, feed_cfg.columns, feed_cfg.esim_config())
            log.info("Parsed %d SIM-only deals and %d travel eSIMs", len(deals), len(esims))
        except Exception as exc:
            log.error("Deals skipped: %s", exc)
    else:
        log.info("DEALS_FEED_URL not set: deals section shows 'coming soon'")

    out = SiteBuilder(Path(args.out), settings).build(
        leads_summary=leads_summary, leads_sample=leads_sample, leads_week=week,
        deals=deals, feed_cfg=feed_cfg, esims=esims)
    log.info("Site written to %s", out)
    return 0


def cmd_export_leads(args) -> int:
    leads, (_start, end) = _fetch_week(date.today(), args.sample)
    path = export.write_csv(leads, Path(args.out) / f"snapinsight-new-companies-{export.week_label(end)}.csv")
    print(path)
    return 0


def cmd_send_leads(args) -> int:
    from .leads import delivery

    settings = SiteSettings.load()
    leads, (_start, end) = _fetch_week(date.today(), args.sample)
    if not leads:
        log.error("No companies returned; not emailing subscribers an empty file")
        return 1
    week = export.week_label(end)
    path = export.write_csv(leads, Path("out") / f"snapinsight-new-companies-{week}.csv")
    summary = export.summarise(leads)

    if args.dry_run:
        log.info("Dry run: would deliver %s (%d rows). Nothing uploaded or emailed.", path, len(leads))
        return 0

    cfg = DeliverySettings.load()
    if args.test_to:
        subscribers = [delivery.Subscriber(email=args.test_to.strip().lower(), name="")]
        log.info("Test send: emailing only %s (Stripe not checked)", args.test_to)
    else:
        subscribers = delivery.fetch_subscribers(cfg.stripe_secret_key, cfg.stripe_price_ids)
        log.info("%d active subscribers", len(subscribers))
    if not subscribers:
        return 0

    link = delivery.upload_and_sign(
        path, f"leads/{path.name}", bucket=cfg.s3_bucket, endpoint=cfg.s3_endpoint, region=cfg.s3_region,
        access_key_id=cfg.s3_access_key_id, secret_access_key=cfg.s3_secret_access_key,
        expires_days=cfg.link_days)
    messages = (delivery.compose_email(s, mail_from=cfg.mail_from, week=week, link=link, summary=summary,
                                       link_days=cfg.link_days, site_url=settings.base_url)
                for s in subscribers)
    sent = delivery.send_all(messages, host=cfg.smtp_host, port=cfg.smtp_port,
                             user=cfg.smtp_user, password=cfg.smtp_password)
    log.info("Emailed %d subscribers", sent)
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="snapinsight")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("build-site", help="render the static site")
    p.add_argument("--out", default="_site")
    p.add_argument("--sample", action="store_true", help="use bundled sample data (no API keys needed)")
    p.set_defaults(func=cmd_build_site)

    p = sub.add_parser("export-leads", help="write this week's lead CSV locally")
    p.add_argument("--out", default="out")
    p.add_argument("--sample", action="store_true")
    p.set_defaults(func=cmd_export_leads)

    p = sub.add_parser("send-leads", help="email this week's CSV to subscribers")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--sample", action="store_true")
    p.add_argument("--test-to", default="", help="send only to this address, skipping Stripe")
    p.set_defaults(func=cmd_send_leads)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
