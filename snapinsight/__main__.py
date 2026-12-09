"""Command line entry point.

  python -m snapinsight build-site [--out _site] [--sample] [--include-drafts]
  python -m snapinsight snapshot [--sample] [--feed PATH] [--date YYYY-MM-DD] [--data-dir data]
  python -m snapinsight check-content [paths...] [--data-dir data] [--today YYYY-MM-DD] [--site-dir DIR]
  python -m snapinsight agent-summary [--result FILE] [--merge-outcome merged|failed]
  python -m snapinsight agent [--dry-run] [--sample] [--today YYYY-MM-DD] [--data-dir data] [--fake-writer]
                              [--content-dir content] [--result-out FILE] [--no-news]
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
CONFIG_DIR = ROOT / "config"
DEALS_CONFIG = ROOT / "config" / "deals.yml"
PRICE_RISES_CONFIG = ROOT / "config" / "price_rises.yml"
PROVIDERS_CONFIG = ROOT / "config" / "providers.yml"
SAMPLE_PROVIDERS = ROOT / "sample" / "providers.yml"
BROADBAND_CONFIG = ROOT / "config" / "broadband.yml"
BROADBAND_AREAS_CONFIG = ROOT / "config" / "broadband_areas.yml"
SAMPLE_BROADBAND = ROOT / "sample" / "broadband.yml"
SAMPLE_BROADBAND_AREAS = ROOT / "sample" / "broadband_areas.yml"
SAMPLE_PRICE_RISES = ROOT / "sample" / "price_rises.yml"
# The sample files are fixed in time (like sample/data), so broadband staleness in a sample build is
# judged on this day, not on the real date. Otherwise the sample would go stale 120 days after it was written.
SAMPLE_TODAY = "2026-12-09"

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

    from datetime import date, datetime, timezone
    from .deals.broadband import load_broadband
    from .history.stats import build_badges
    from .history.store import load_history
    from .pricing.true_cost import find_entry, load_price_rises, total_contract_cost

    today = datetime.now(timezone.utc).date()
    broadband = load_broadband(SAMPLE_BROADBAND if use_sample else BROADBAND_CONFIG,
                               date.fromisoformat(SAMPLE_TODAY) if use_sample else today,
                               SAMPLE_BROADBAND_AREAS if use_sample else BROADBAND_AREAS_CONFIG)
    log.info("Broadband: %d confirmed deals, %d left out as too old, %d areas with Ofcom figures",
             len(broadband.deals), len(broadband.stale), len(broadband.areas))

    # Price-history badges and true-cost totals work the same way for SIM-only and broadband deals
    # (both are keyed by deal id and read the same snapshot history and price-rise file).
    # Snapshots: data/ for a live build; a sample build reads the bundled sample snapshots instead
    # (unless --data-dir says otherwise) and judges dates on the fixed sample day.
    data_dir = Path(args.data_dir or (ROOT / "sample" / "data" if use_sample else ROOT / "data"))
    history = load_history(data_dir, today.isoformat())
    badges = {}
    if deals:
        badges.update(build_badges(deals, today, history))
    badges.update(build_badges(broadband.deals, today, history, "broadband"))
    if badges:
        log.info("Price history badges for %d deals", len(badges))

    rises = load_price_rises(PRICE_RISES_CONFIG)
    if use_sample:  # a made-up rise for a made-up broadband provider, so the sample shows a total
        rises = {**rises, **load_price_rises(SAMPLE_PRICE_RISES)}
    costs = {}
    if deals:
        costs = {d.id: total_contract_cost(d, today, find_entry(d, rises), today) for d in deals}
        log.info("True cost confirmed for %d of %d deals (%d price rise entries loaded)",
                 sum(1 for c in costs.values() if c.status == "confirmed"), len(deals), len(rises))
    bb_day = date.fromisoformat(SAMPLE_TODAY) if use_sample else today
    costs.update({d.id: total_contract_cost(d, bb_day, find_entry(d, rises), bb_day) for d in broadband.deals})

    from .content import load_content
    # Drafts (`draft: true`) are left out unless --include-drafts is given, which is for local
    # preview only. A sample preview also reads content/ so the real drafts can be looked at.
    include_drafts = args.include_drafts
    roots = [SAMPLE_CONTENT_DIR] if use_sample else [CONTENT_DIR]
    if use_sample and include_drafts:
        roots.append(CONTENT_DIR)
    content = load_content(roots, include_drafts=include_drafts)
    drafts = sum(1 for p in content.pages if p.draft)
    log.info("Loaded %d guides and %d posts%s", len(content.guides), len(content.posts),
             f" ({drafts} of them drafts, preview only: do not deploy this build)" if drafts else "")

    from .content.providers import load_providers
    providers = load_providers(SAMPLE_PROVIDERS if use_sample else PROVIDERS_CONFIG)
    log.info("Loaded %d providers from %s", len(providers), "sample/providers.yml" if use_sample else "providers.yml")

    from .history.changes import weekly_changes
    changes_day = date.fromisoformat(SAMPLE_TODAY) if use_sample else today
    price_changes = weekly_changes(data_dir, changes_day)
    log.info("Price changes: %d in the 7 days to %s (%d snapshots)", len(price_changes.changes), changes_day,
             price_changes.snapshot_count)

    out = SiteBuilder(Path(args.out), settings, badges=badges, costs=costs, providers=providers,
                      today=changes_day).build(
        deals=deals, feed_cfg=feed_cfg, esims=esims, content=content, broadband=broadband,
        price_changes=price_changes)
    log.info("Site written to %s", out)
    return 0


def cmd_snapshot(args) -> int:
    """Save today's feed as a snapshot and report what changed since the last one."""
    import json
    from datetime import date, datetime, timezone

    from .deals.esim import parse_esims
    from .deals.feed import FeedConfig, load_feed_text, parse_feed
    from .history.diff import BrokenFeedError, check_feed_sane, diff_snapshots
    from .deals.broadband import load_broadband
    from .history.store import (Snapshot, broadband_records, deal_records, esim_records, latest_before,
                                save_snapshot)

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
        broadband = load_broadband(SAMPLE_BROADBAND if args.sample else BROADBAND_CONFIG,
                                   date.fromisoformat(SAMPLE_TODAY if args.sample else day))
        snap = Snapshot(day, deal_records(parse_feed(text, cfg)),
                        esim_records(parse_esims(text, cfg.columns, cfg.esim_config())),
                        broadband_records(broadband.deals))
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
    log.info("Saved %d SIM-only deals, %d travel eSIMs and %d broadband deals to %s",
             len(snap.deals), len(snap.esims), len(snap.broadband), path)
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
    sample_paths = any("sample" in p.parts for p in paths)
    checker = Checker(data_dir=Path(args.data_dir), today=today, settings=Settings.load(),
                      price_rises=PRICE_RISES_CONFIG, site_dir=Path(args.site_dir) if args.site_dir else None,
                      content_roots=roots,
                      name_config_dirs=[CONFIG_DIR] + ([ROOT / "sample"] if sample_paths else []),
                      name_data_dirs=[ROOT / "sample" / "data"] if sample_paths else [])
    failures = checker.check_paths(paths)
    for f in failures:
        print(f)
    if failures:
        print(f"{len(failures)} problem(s) found: content is blocked.", file=sys.stderr)
        return 1
    print("Content checks passed.")
    return 0


def cmd_agent(args) -> int:
    """Decide whether today needs a post and, if so, draft it. See snapinsight/agent/."""
    import json
    from datetime import date, datetime, timezone

    from .agent.config import AgentConfig
    from .agent.news import fetch_feeds
    from .agent.pipeline import DRAFTED, REFRESHED, run_agent
    from .agent.writer import AnthropicClient, FakeWriter, ModelWriter
    from .history.store import list_dates

    from .agent.autopublish import agent_paused

    if agent_paused():  # the kill switch, checked before anything else (also for a local run)
        print("Result: paused")
        print("AGENT_PAUSED is true, so the agent did nothing. Unset it to run the agent.")
        if args.result_out:
            Path(args.result_out).write_text(json.dumps({"status": "paused", "reasons": ["paused: AGENT_PAUSED is set to true"]},
                                                        indent=2) + "\n", encoding="utf-8")
        return 0

    cfg = AgentConfig.load()
    data_dir = Path(args.data_dir or (ROOT / "sample" / "data" if args.sample else "data"))
    content_dir = Path(args.content_dir or (SAMPLE_CONTENT_DIR if args.sample else CONTENT_DIR))
    try:
        if args.today:
            today = date.fromisoformat(args.today)
        elif args.sample and list_dates(data_dir):
            today = date.fromisoformat(list_dates(data_dir)[-1])  # sample data is fixed in time
        else:
            today = datetime.now(timezone.utc).date()
    except ValueError:
        log.error("--today must look like 2026-12-09, got %r", args.today)
        return 2

    api_key = env("ANTHROPIC_API_KEY")
    if args.fake_writer or (args.sample and not api_key):
        writer = FakeWriter()
        log.info("Using the fake writer (no model is called)")
    elif not api_key:
        log.error("ANTHROPIC_API_KEY is not set. Add it as a repository secret, or use --fake-writer.")
        return 2
    else:
        writer = ModelWriter(AnthropicClient(api_key, cfg.model), cfg.max_model_calls_per_day)

    news = [] if (args.sample or args.no_news) else fetch_feeds(cfg.news_feeds)
    roots = [content_dir] + ([CONTENT_DIR] if content_dir != CONTENT_DIR else [])
    from .content.names import known_provider_names
    names = known_provider_names(config_dirs=[CONFIG_DIR] + ([ROOT / "sample"] if args.sample else []),
                                 data_dirs=[data_dir])
    result = run_agent(data_dir=data_dir, content_dir=content_dir, today=today, cfg=cfg, writer=writer,
                       price_rises=PRICE_RISES_CONFIG, news_items=news, dry_run=args.dry_run, content_roots=roots,
                       provider_names=sorted(names.values(), key=str.casefold))

    if args.dry_run:
        print("DRY RUN: nothing is written.")
    print(f"Date: {today}")
    print(f"Result: {result.status}")
    print("Job:")
    print(json.dumps(result.job.to_dict(brief=True), indent=2, ensure_ascii=False))
    for reason in result.reasons:
        print(f"  note: {reason}")
    if result.facts:
        print("Facts:")
        print(json.dumps(result.facts, indent=2, ensure_ascii=False))
    if result.status == DRAFTED:
        print(f"Draft ({result.attempts} attempt(s)), passes the content checker: {result.slug}.md")
        print(result.markdown)
        if args.dry_run:
            print("Would open a pull request:", result.pr_title(), "on branch", result.branch)
        else:
            print("Wrote", result.path, "and added it to", data_dir / "published.json")
    if result.status == REFRESHED:
        print(f"Deal-expiry update for {result.slug}.md, passes the content checker.")
        if args.dry_run:
            print("Would open a pull request:", result.pr_title(), "on branch", result.branch)
        else:
            print("Wrote", result.path)
    if result.has_pr:
        print(f"Auto-publish for {result.post_type}: {'ON, the workflow will merge it' if result.auto_publish else 'off, a person merges it'}")
    if args.result_out:
        Path(args.result_out).write_text(json.dumps(result.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


def cmd_agent_summary(args) -> int:
    """Print the daily job summary as Markdown (the workflow appends it to $GITHUB_STEP_SUMMARY)."""
    import json

    from .agent.autopublish import agent_paused
    from .agent.summary import render_summary

    result = None
    if args.result and Path(args.result).is_file():
        result = json.loads(Path(args.result).read_text(encoding="utf-8"))
    print(render_summary(result, merge_outcome=args.merge_outcome or "", paused=agent_paused()), end="")
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="snapinsight")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("build-site", help="render the static site")
    p.add_argument("--out", default="_site")
    p.add_argument("--sample", action="store_true", help="use bundled sample data (no API keys needed)")
    p.add_argument("--data-dir", default=None,
                   help="where snapshots live (default: data, or sample/data with --sample)")
    p.add_argument("--include-drafts", action="store_true",
                   help="also build pages marked `draft: true` (local preview only, never for deploy)")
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

    p = sub.add_parser("agent", help="the content agent: decide, draft, check (opens no pull request itself)")
    p.add_argument("--dry-run", action="store_true", help="print the job, facts and draft; write nothing")
    p.add_argument("--sample", action="store_true", help="use bundled sample snapshots (fake writer unless a key is set)")
    p.add_argument("--today", help="treat this as today, YYYY-MM-DD (default: today, UTC; with --sample, the last sample day)")
    p.add_argument("--data-dir", help="where snapshots and published.json live (default: data, or sample/data)")
    p.add_argument("--content-dir", help="where the draft is written (default: content, or sample/content)")
    p.add_argument("--fake-writer", action="store_true", help="never call a model; use fixed text")
    p.add_argument("--result-out", help="write the outcome (status, branch, PR title and body) to this JSON file")
    p.add_argument("--no-news", action="store_true", help="skip the news feeds")
    p.set_defaults(func=cmd_agent)

    p = sub.add_parser("agent-summary", help="print the daily agent job summary (Markdown) from a result file")
    p.add_argument("--result", help="the file written by `agent --result-out`")
    p.add_argument("--merge-outcome", choices=["merged", "failed", ""], help="what the auto-merge step did, if it ran")
    p.set_defaults(func=cmd_agent_summary)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
