"""Run the agent once: editor -> writer -> checker (one retry) -> files.

`run_agent` never touches the network and never picks a writer itself, so tests drive it with a
FakeWriter. It writes nothing unless `dry_run` is False. A draft that fails the checker twice
produces status "blocked" and no files, so the workflow opens no pull request.
"""

from __future__ import annotations

import json
import logging
import tempfile
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from ..content.checker import Checker, Settings, load_published
from ..content.facts import find_numbers
from ..content.loader import load_content
from ..content.names import known_provider_names
from ..history.diff import PRICE_DROP, diff_snapshots
from ..history.stats import item_stats
from ..history.store import latest_before, load_history, load_snapshot
from ..pricing.true_cost import load_price_rises
from .autopublish import (DEAL_EXPIRY, ExpiryError, agent_paused, expire_deal_post, is_auto_publish_eligible,
                          warn_about_ineligible_switches)
from .config import AgentConfig
from .editor import ALERT_KINDS, NEWS, NOTHING as NOTHING_ACTION, REFRESH_PAGE, Job, choose_job
from .news import NewsItem, match_items
from .writer import DraftError, ModelError, assemble, build_facts

log = logging.getLogger("snapinsight")

NOTHING, DRAFTED, BLOCKED, REFRESH = "nothing", "drafted", "blocked", "refresh"
PAUSED, REFRESHED = "paused", "refreshed"  # paused: kill switch on. refreshed: a deal-expiry update was made.
# `refresh` means the editor asked for a refresh that could not be done (see the reasons).
MAX_ATTEMPTS = 2  # first draft plus one retry


@dataclass
class AgentResult:
    status: str  # nothing | paused | refresh | refreshed | drafted | blocked
    job: Job
    reasons: list[str] = field(default_factory=list)
    facts: dict | None = None
    slug: str = ""
    title: str = ""
    post_type: str = ""
    markdown: str = ""
    path: str = ""  # where the draft was written (not in a dry run)
    attempts: int = 0
    auto_publish: bool = False  # the PR may merge itself: eligible type, switched on, checker passed

    slug_date: str = ""

    @property
    def has_pr(self) -> bool:
        return self.status in (DRAFTED, REFRESHED)

    @property
    def branch(self) -> str:
        if not self.slug:
            return ""
        if self.status == REFRESHED:
            return f"agent/{self.slug_date}-expire-{self.slug}"
        base = self.slug.removesuffix(f"-{self.slug_date}")  # alert slugs already end with the date
        return f"agent/{self.slug_date}-{base}"

    def pr_title(self) -> str:
        if self.post_type == DEAL_EXPIRY:
            return f"{DEAL_EXPIRY}: {self.title} has ended"
        return f"{self.post_type}: {self.title}"

    def _publish_note(self) -> str:
        if self.auto_publish:
            return (f"Auto-publish is ON for `{self.post_type}`: the workflow merges this pull request itself now "
                    f"that the checker has passed.")
        return (f"Auto-publish is off for this post type, so nothing goes live until this pull request is merged.")

    def pr_body(self) -> str:
        if self.post_type == DEAL_EXPIRY:
            return (f"Deal-expiry update for `{self.slug}`.\n\n**Why now:** {self.job.reason}\n\n"
                    f"Code (no AI) set `expires` and `updated` in the post's front matter to {self.slug_date}. The page "
                    f"then shows the \"This deal has ended\" notice and drops the buy button. The body text is "
                    f"unchanged, and the checker has passed.\n\n{self._publish_note()}\n")
        facts_json = json.dumps((self.facts or {}), indent=2, ensure_ascii=False)
        note = ("News posts always need a human decision: check the source link and that the take does not go "
                "beyond it. If the front matter has `affects` and `callout`, the callout will show on those "
                "providers' deal pages as \"What this means for your bill\" for the number of days set by "
                "`callout_days`: read it too." if self.post_type == NEWS else
                "Check each number in the draft against the facts below. The checker has already confirmed that "
                "every price, allowance and contract length matches the stored snapshots.")
        return (f"Draft `{self.post_type}` written by the content agent.\n\n**Why now:** {self.job.reason}\n\n{note}\n\n"
                f"{self._publish_note()}\n\n"
                f"<details><summary>Facts the writer was given</summary>\n\n```json\n{facts_json}\n```\n\n</details>\n")

    def to_dict(self) -> dict:
        return {"status": self.status, "reasons": self.reasons, "job": self.job.to_dict(), "slug": self.slug,
                "branch": self.branch, "title": self.title, "post_type": self.post_type, "file": self.path,
                "pr_title": self.pr_title() if self.has_pr else "",
                "pr_body": self.pr_body() if self.has_pr else "", "attempts": self.attempts,
                "auto_publish": self.auto_publish}


def _news_number_problems(body: str, item: NewsItem) -> list[str]:
    """News posts have no `facts` for the checker, so any figure must at least appear in the source text."""
    source = f"{item.title} {item.summary}"
    return [f"numbers: {written.strip()!r} is not in the news headline or summary"
            for _, written, _ in find_numbers(body) if written.strip() not in source]


def _gather(data_dir: Path, today: date, cfg: AgentConfig):
    snap = load_snapshot(data_dir, today.isoformat())
    prev = latest_before(data_dir, today.isoformat())
    events, week_events = [], []
    if snap and prev:
        events = diff_snapshots(prev, snap)
        base = latest_before(data_dir, (today - timedelta(days=6)).isoformat())  # latest snapshot 7+ days old
        if base:
            week_events = diff_snapshots(base, snap)
    history = load_history(data_dir, today.isoformat())
    stats = {e.id: item_stats(e.id, e.new_price, today, history, e.kind) for e in events + week_events
             if e.type == PRICE_DROP and e.kind in ALERT_KINDS}
    return snap, events, week_events, stats


def _expire_deal(job: Job, *, data_dir: Path, content_dir: Path, today: date, cfg: AgentConfig, published: list[dict],
                 price_rises: Path, checker_settings: Settings | None, content_roots: list[Path] | None,
                 dry_run: bool) -> AgentResult:
    """Deal-expiry update: set the price alert's `expires` and `updated` to today. Code only, no AI."""
    slug = job.page_slug or ""
    result = AgentResult(REFRESH, job, slug=slug, slug_date=today.isoformat(), post_type=DEAL_EXPIRY)

    def skip(reason: str) -> AgentResult:
        result.reasons, result.slug = [f"{job.reason}: {slug} ({reason})"], ""
        return result

    path = content_dir / "posts" / f"{slug}.md"
    if not path.is_file():
        return skip("the post is not in content/posts yet, probably because its pull request is not merged")
    original = path.read_text(encoding="utf-8")
    try:
        text = expire_deal_post(original, today)
    except ExpiryError as exc:
        return skip(str(exc))
    content = load_content(content_dir)
    current = next((p for p in content.posts if p.slug == slug), None)
    if current is None:
        return skip("the post could not be loaded")
    if current.expires is not None and current.expires <= today:
        return skip(f"it already ended on {current.expires.isoformat()}")

    checker = Checker(data_dir=data_dir, today=today, settings=checker_settings or Settings.load(),
                      price_rises=price_rises, content_roots=content_roots or [content_dir])
    with tempfile.TemporaryDirectory(prefix="snapinsight-agent-") as tmp:
        staged = Path(tmp) / "posts" / f"{slug}.md"
        staged.parent.mkdir(parents=True)
        staged.write_text(text, encoding="utf-8")
        fails, _ = checker.check_file(staged, peers=[p for p in content.posts if p.slug != slug])
    if fails:
        result.status = BLOCKED
        result.reasons = ["the checker blocked the expiry update; no pull request will be opened"] + \
                         [f"{f.rule}: {f.reason}" for f in fails]
        result.slug = ""
        return result

    result.status, result.title, result.markdown = REFRESHED, current.title, text
    result.auto_publish = is_auto_publish_eligible(DEAL_EXPIRY, cfg)
    if not dry_run:
        path.write_text(text, encoding="utf-8")
        result.path = str(path)
        marked = [dict(e, expired=today.isoformat()) if e.get("slug") == slug else e for e in published]
        (data_dir / "published.json").write_text(json.dumps(marked, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


def run_agent(*, data_dir: Path, content_dir: Path, today: date, cfg: AgentConfig, writer,
              price_rises: Path, news_items: list[NewsItem] | None = None, dry_run: bool = True,
              checker_settings: Settings | None = None, content_roots: list[Path] | None = None,
              provider_names: list[str] | None = None) -> AgentResult:
    """`provider_names`: the names a news post's `affects` may use (default: config/ plus the newest snapshot)."""
    data_dir, content_dir = Path(data_dir), Path(content_dir)
    if agent_paused():  # the kill switch: no editor, no model, no files
        log.warning("AGENT_PAUSED is set: the agent does nothing")
        return AgentResult(PAUSED, Job(NOTHING_ACTION, "paused by AGENT_PAUSED"), ["paused: AGENT_PAUSED is set to true"])
    warn_about_ineligible_switches(cfg)
    snap, events, week_events, stats = _gather(data_dir, today, cfg)
    published = load_published(data_dir)
    used_links = {str(p.get("source_url")) for p in published if p.get("source_url")}
    matched = match_items(news_items or [], cfg.news_keywords, used_links)
    job = choose_job(today=today, events=events, stats=stats, published=published, cfg=cfg,
                     week_events=week_events, news_items=matched)
    log.info("Editor: %s (%s)", job.action, job.reason)
    if job.action == "nothing":
        return AgentResult(NOTHING, job, [job.reason])
    if job.action == REFRESH_PAGE:
        return _expire_deal(job, data_dir=data_dir, content_dir=content_dir, today=today, cfg=cfg, published=published,
                            price_rises=price_rises, checker_settings=checker_settings, content_roots=content_roots,
                            dry_run=dry_run)

    rises = load_price_rises(price_rises)
    content = load_content(content_dir) if content_dir.is_dir() else None
    if provider_names is None:
        provider_names = sorted(known_provider_names(data_dirs=[data_dir]).values(), key=str.casefold)
    facts = build_facts(job, today=today, stats=stats, rises=rises, guides=content.guides if content else [],
                        provider_names=provider_names)
    checker = Checker(data_dir=data_dir, today=today, settings=checker_settings or Settings.load(),
                      price_rises=price_rises, content_roots=content_roots or [content_dir],
                      known_names=set(provider_names))
    peers = content.posts if content else []

    result = AgentResult(BLOCKED, job, facts=facts, post_type=job.post_type, slug_date=today.isoformat())
    failures: list[str] | None = None
    with tempfile.TemporaryDirectory(prefix="snapinsight-agent-") as tmp:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            result.attempts = attempt
            try:
                draft = writer.write(facts, failures)
            except ModelError as exc:
                result.reasons = [f"model error on attempt {attempt}: {exc}"]
                return result
            except DraftError as exc:
                failures = [str(exc)]
                result.reasons = [f"attempt {attempt}: {exc}"]
                continue
            slug, text = assemble(job, draft, facts, today, cfg)
            staged = Path(tmp) / "posts" / f"{slug}.md"
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_text(text, encoding="utf-8")
            fails, _ = checker.check_file(staged, peers=peers)
            problems = [f"{f.rule}: {f.reason}" for f in fails]
            if job.post_type == NEWS:
                problems += _news_number_problems(draft.body, job.news)
            if (content_dir / "posts" / f"{slug}.md").exists():
                problems.append(f"duplicate: content/posts/{slug}.md already exists")
            if not problems:
                result.status, result.reasons = DRAFTED, []
                result.slug, result.title, result.markdown = slug, draft.title, text
                result.auto_publish = is_auto_publish_eligible(job.post_type, cfg)
                break
            log.warning("Checker blocked attempt %d: %s", attempt, "; ".join(problems))
            failures = problems
            result.reasons = [f"attempt {attempt}: {p}" for p in problems]
            result.slug, result.title = slug, draft.title

    if result.status != DRAFTED:
        result.reasons.insert(0, f"the checker blocked the draft {result.attempts} time(s); no pull request will be opened")
        result.slug = ""  # no branch for a blocked draft
        return result
    if not dry_run:
        out = content_dir / "posts" / f"{result.slug}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(result.markdown, encoding="utf-8")
        result.path = str(out)
        entry = {"slug": result.slug, "title": result.title, "type": job.post_type, "published": today.isoformat(),
                 "deal_ids": [str(e.id) for e in job.events], "event": job.event_name}
        if job.news:
            entry["source_url"] = job.news.link
        (data_dir / "published.json").write_text(json.dumps(published + [entry], indent=2, ensure_ascii=False) + "\n",
                                                 encoding="utf-8")
    return result
