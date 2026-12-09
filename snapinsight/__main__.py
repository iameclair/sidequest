"""Command line entry point.

  python -m snapinsight build-site [--out _site] [--sample]
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .config import SiteSettings, env

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_FEED = ROOT / "sample" / "deals_feed_sample.csv"
DEALS_CONFIG = ROOT / "config" / "deals.yml"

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

    out = SiteBuilder(Path(args.out), settings).build(
        deals=deals, feed_cfg=feed_cfg, esims=esims)
    log.info("Site written to %s", out)
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="snapinsight")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("build-site", help="render the static site")
    p.add_argument("--out", default="_site")
    p.add_argument("--sample", action="store_true", help="use bundled sample data (no API keys needed)")
    p.set_defaults(func=cmd_build_site)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
