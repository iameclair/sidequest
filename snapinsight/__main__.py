"""Command line entry point.

  python -m snapinsight build-site [--out _site] [--sample]
  python -m snapinsight snapshot [--sample] [--feed PATH] [--date YYYY-MM-DD] [--data-dir data]
  python -m snapinsight check-content [paths...] [--data-dir data] [--today YYYY-MM-DD] [--site-dir DIR]
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .config import SiteSettings, env

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_FEED = ROOT / "sample" / "deals_feed_sample.csv"
CONTENT_DIR = ROOT / "content"
SAMPLE_CONTENT_DIR = ROOT / "sample" / "content"
DEALS_CONFIG = ROOT / "config" / "deals.yml"
PRICE_RISES_CONFIG = ROOT / "config" / "price_rises.yml"

log = logging.getLogger("snapinsight")


def cmd_build_site(args) -> int:
    from .deals.feed import FeedConfig, load_feed_text, parse_feed
    from .site.build import SiteBuilder

    settings = SiteSettings.load()
    use_sample = args.sample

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

    badges = {}
    if deals:
        from datetime import datetime, timezone
        from .history.stats import build_badges
        from .history.store import load_history
        today = datetime.now(timezone.utc).date()
        history = load_history(Path(args.data_dir), today.isoformat())
        badges = build_badges(deals, today, history)
        if badges:
            log.info("Price history badges for %d deals", len(badges))

    costs = {}
    if deals:
        from datetime import datetime, timezone
        from .pricing.true_cost import find_entry, load_price_rises, total_contract_cost
        today = datetime.now(timezone.utc).date()
        rises = load_price_rises(PRICE_RISES_CONFIG)
        costs = {d.id: total_contract_cost(d, today, find_entry(d, rises), today) for d in deals}
        log.info("True cost confirmed for %d of %d deals (%d price rise entries loaded)",
                 sum(1 for c in costs.values() if c.status == "confirmed"), len(deals), len(rises))

    from .content import load_content
    content = load_content(SAMPLE_CONTENT_DIR if use_sample else CONTENT_DIR)
    log.info("Loaded %d guides and %d posts", len(content.guides), len(content.posts))

    out = SiteBuilder(Path(args.out), settings, badges=badges, costs=costs).build(
        deals=deals, feed_cfg=feed_cfg, esims=esims, content=content)
    log.info("Site written to %s", out)
    return 0


def cmd_snapshot(args) -> int:
    """Save today's feed as a snapshot and report what changed since the last one."""
    import json
    from datetime import date, datetime, timezone

    from .deals.esim import parse_esims
    from .deals.feed import FeedConfig, load_feed_text, parse_feed
    from .history.diff import BrokenFeedError, check_feed_sane, diff_snapshots
    from .history.store import Snapshot, deal_records, esim_records, latest_before, save_snapshot

    feed_source = args.feed or (str(SAMPLE_FEED) if args.sample else env("DEALS_FEED_URL"))
    if not feed_source:
        log.error("No feed to snapshot. Set DEALS_FEED_URL, or use --sample or --feed PATH.")
        return 2
    day = args.date or datetime.now(timezone.utc).date().isoformat()
    try:
        date.fromisoformat(day)
    except ValueError:
        log.error("--date must look like 2026-12-09, got %r", day)
        return 2

    cfg = FeedConfig.load(DEALS_CONFIG)
    try:
        text = load_feed_text(feed_source)
        snap = Snapshot(day, deal_records(parse_feed(text, cfg)),
                        esim_records(parse_esims(text, cfg.columns, cfg.esim_config())))
    except Exception as exc:
        log.error("Could not read the feed, snapshot not saved: %s", exc)
        return 1

    data_dir = Path(args.data_dir)
    previous = latest_before(data_dir, day)
    try:
        check_feed_sane(previous, snap)
    except BrokenFeedError as exc:
        log.error("%s", exc)
        return 1

    events = diff_snapshots(previous, snap) if previous else []
    path = save_snapshot(data_dir, snap)
    log.info("Saved %d SIM-only deals and %d travel eSIMs to %s", len(snap.deals), len(snap.esims), path)
    if previous is None:
        log.info("No earlier snapshot, so no changes to report")
    else:
        log.info("Compared with %s: %d changes", previous.date, len(events))
        for e in events:
            log.info("  %s %s %s: %s -> %s", e.type, e.kind, e.name, e.old_price, e.new_price)
    if args.events_out:
        Path(args.events_out).write_text(json.dumps([e.to_dict() for e in events], indent=1) + "\n")
    return 0


def cmd_check_content(args) -> int:
    """Run the content checker. Exit 1 if any page fails, printing 'path: rule: reason' lines."""
    from datetime import date, datetime, timezone

    from .content.checker import DEFAULT_DIRS, Checker, Settings

    try:
        today = date.fromisoformat(args.today) if args.today else datetime.now(timezone.utc).date()
    except ValueError:
        log.error("--today must look like 2026-12-09, got %r", args.today)
        return 2
    paths = [Path(p) for p in args.paths] or [CONTENT_DIR / d for d in DEFAULT_DIRS]
    roots = [CONTENT_DIR] + ([SAMPLE_CONTENT_DIR] if any("sample" in p.parts for p in paths) else [])
    checker = Checker(data_dir=Path(args.data_dir), today=today, settings=Settings.load(),
                      price_rises=PRICE_RISES_CONFIG, site_dir=Path(args.site_dir) if args.site_dir else None,
                      content_roots=roots)
    failures = checker.check_paths(paths)
    for f in failures:
        print(f)
    if failures:
        print(f"{len(failures)} problem(s) found: content is blocked.", file=sys.stderr)
        return 1
    print("Content checks passed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="snapinsight")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("build-site", help="render the static site")
    p.add_argument("--out", default="_site")
    p.add_argument("--sample", action="store_true", help="use bundled sample data (no API keys needed)")
    p.add_argument("--data-dir", default=str(ROOT / "data"), help="where snapshots live (price history badges)")
    p.set_defaults(func=cmd_build_site)

    p = sub.add_parser("snapshot", help="save today's feed and list what changed since the last snapshot")
    p.add_argument("--sample", action="store_true", help="read the bundled sample feed")
    p.add_argument("--feed", help="read this feed file instead (for tests and backfills)")
    p.add_argument("--date", help="snapshot date, YYYY-MM-DD (default: today, UTC)")
    p.add_argument("--data-dir", default="data")
    p.add_argument("--events-out", help="also write the list of changes to this JSON file")
    p.set_defaults(func=cmd_snapshot)

    p = sub.add_parser("check-content", help="check guides and posts: facts, links, claims, housekeeping")
    p.add_argument("paths", nargs="*", help="files or folders (default: content/guides and content/posts)")
    p.add_argument("--data-dir", default=str(ROOT / "data"), help="where snapshots and published.json live")
    p.add_argument("--today", help="treat this as today, YYYY-MM-DD (default: today, UTC)")
    p.add_argument("--site-dir", help="a built site folder: internal links must exist there")
    p.set_defaults(func=cmd_check_content)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
