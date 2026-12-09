"""The content checker: plain code that decides whether a guide or post may be published.

    python -m snapinsight check-content [paths...] [--data-dir data] [--today YYYY-MM-DD] [--site-dir DIR]

Every problem is a `Failure(path, rule, reason)`, printed as "path: rule: reason".
Rules: front-matter, shortcode, facts, numbers, links, claims, disclosure, expires, event, duplicate,
repeat, news-source, news-quote, affects, callout. See docs/build-plan.md (phase 4) and config/agent.yml.

Interpretations worth knowing:
- Shortcode output ({{ deal_table(...) }}) is live data from the build, so it is not text the
  checker reads and is not subject to the facts rule.
- Disclosure: it comes from templates/article.html, which every guide and post renders through.
  So the rule checks (once per run) that the article template still includes the disclosure
  partial, and that a page carries no affiliate link of its own that its `facts` do not cover.
- Internal links: checked against `--site-dir` (a built site) when given. Otherwise against the
  routes the builder generates: fixed pages, guide and news pages from the content being
  checked (and content/), deal pages from config/deals.yml and the cited snapshots' networks and
  destinations. Run with `--site-dir _site` for the exact answer.
- News callouts: `affects` (provider or network names) and `callout` (one or two plain sentences) are for
  news posts only. Every `affects` name must be a name the site knows (content/names.py: the config files and
  the newest snapshot), and an unknown name FAILS rather than warns, because a typo would otherwise make a
  callout that silently never shows. A `callout` may contain no figures at all (no £, GB, MB, Mbps, months,
  days or percentages): a computer cannot verify a figure in it, so none is allowed. The claims rule applies.
- published.json is the log of pages already live. A page is "the entry itself" when slug, title
  and published date all match, so re-running on published content passes; the same slug or title
  on a different page fails.
"""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse

import yaml

from ..deals.feed import FeedConfig, slugify
from ..history.store import load_snapshot
from ..pricing.true_cost import load_price_rises
from .facts import FactSet, build_factset, load_fact_records, unsupported_numbers
from .callouts import callout_problems
from .loader import ContentError, Page, load_page, split_front_matter
from .names import known_provider_names
from .shortcodes import _ALLOWED, _CALL_RE, _parse_args

ROOT = Path(__file__).resolve().parents[2]
REQUIRE_FACTS = {"price_alert", "roundup", "review", "comparison"}
STATIC_ROUTES = {"/", "/about/", "/privacy/", "/contact/", "/how-we-make-money/", "/how-we-check-prices/",
                 "/broadband/", "/tools/true-cost/", "/deals/", "/travel-esim/", "/guides/", "/news/"}
STATIC_FILES = {"/feed.xml", "/sitemap.xml", "/robots.txt"}
DEFAULT_DIRS = ("guides", "posts")
NEWS_QUOTE_MAX_WORDS = 15


@dataclass(frozen=True)
class Failure:
    path: str
    rule: str
    reason: str

    def __str__(self) -> str:
        return f"{self.path}: {self.rule}: {self.reason}"


@dataclass
class Settings:
    link_allowlist: list[str]
    banned_claims: list[str]
    repeat_window_days: int = 14

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        raw = yaml.safe_load(Path(path or ROOT / "config" / "agent.yml").read_text()) or {}
        return cls(link_allowlist=[str(d).lower() for d in raw.get("link_allowlist") or []],
                   banned_claims=[str(c) for c in raw.get("banned_claims") or []],
                   repeat_window_days=int(raw.get("repeat_window_days", 14)))


# ---- published log -----------------------------------------------------------------------
def load_published(data_dir: Path) -> list[dict]:
    path = Path(data_dir) / "published.json"
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8") or "[]")
    if not isinstance(raw, list):
        raise ContentError(f"{path}: must be a JSON list of {{slug, title, type, published, deal_ids, event}}")
    return raw


def _same_entry(entry: dict, page: Page) -> bool:
    return (entry.get("slug") == page.slug and str(entry.get("title", "")).strip().casefold() == page.title.strip().casefold()
            and str(entry.get("published")) == page.published.isoformat())


# ---- text helpers --------------------------------------------------------------------------
_SHORTCODE = re.compile(r"\{\{.*?\}\}", re.S)
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_MD_LINK = re.compile(r"\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'][^)]*[\"'])?\s*\)")
_RAW_URL = re.compile(r"https?://[^\s)>\]\"']+")


def prose(body: str) -> str:
    """The text a visitor can read: no shortcodes (live data) and no HTML comments (owner's notes)."""
    return _SHORTCODE.sub(" ", _COMMENT.sub(" ", body))


def extract_links(body: str) -> list[str]:
    text = prose(body)
    links = [m.group(1) for m in _MD_LINK.finditer(text)]
    links += [m.group(0).rstrip(".,;:") for m in _RAW_URL.finditer(_MD_LINK.sub(" ", text))]
    return list(dict.fromkeys(links))


def _phrase_regex(phrase: str) -> re.Pattern:
    return re.compile(r"(?<![\w-])" + r"\s+".join(re.escape(w) for w in phrase.split()) + r"(?![\w-])", re.I)


def find_quotes(body: str) -> list[str]:
    """Quoted text: “…”, "…" (straight quotes) and > blockquotes (adjacent > lines are one)."""
    text = prose(body)
    quotes = re.findall(r"“[^”]+”", text) + re.findall(r'"[^"\n]+"', text)
    block: list[str] = []
    for line in text.splitlines() + [""]:
        if line.lstrip().startswith(">"):
            block.append(line.lstrip()[1:].strip())
        elif block:
            quotes.append(" ".join(block))
            block = []
    return quotes


# ---- checker ---------------------------------------------------------------------------------
class Checker:
    def __init__(self, *, data_dir: Path, today: date, settings: Settings | None = None,
                 price_rises: Path | None = None, site_dir: Path | None = None,
                 content_roots: list[Path] | None = None, template_dir: Path | None = None,
                 known_names: dict[str, str] | set[str] | None = None,
                 name_config_dirs: list[Path] | None = None, name_data_dirs: list[Path] | None = None):
        self.data_dir = Path(data_dir)
        self.today = today
        self.settings = settings or Settings.load()
        self.rises = load_price_rises(price_rises or ROOT / "config" / "price_rises.yml")
        self.site_dir = Path(site_dir) if site_dir else None
        self.content_roots = content_roots or [ROOT / "content"]
        self.template_dir = Path(template_dir or ROOT / "templates")
        self.published = load_published(self.data_dir)
        self._deal_routes: set[str] | None = None
        # Names `affects` may use. Pass `known_names` directly, or let them be read from the config folders
        # (default: config/) and from the newest snapshot in the data folder.
        self._known_names = known_names
        self.name_config_dirs = name_config_dirs
        self.name_data_dirs = name_data_dirs or []

    def known_names(self) -> set[str]:
        if self._known_names is None:
            self._known_names = known_provider_names(config_dirs=self.name_config_dirs, data_dirs=[self.data_dir, *self.name_data_dirs])
        return {str(n).strip().casefold() for n in self._known_names}

    # -- routes ----------------------------------------------------------------------------
    def _route_exists(self, path: str, extra: set[str]) -> bool:
        path = unquote(path)
        if self.site_dir:
            target = self.site_dir / path.lstrip("/")
            return target.is_file() or (target / "index.html").is_file()
        if path in STATIC_FILES or path.startswith("/static/"):
            return True
        route = path if path.endswith("/") else path + "/"
        return route in STATIC_ROUTES or route in self._content_routes() or route in extra

    def _content_routes(self) -> set[str]:
        if self._deal_routes is None:
            routes: set[str] = set()
            for root in self.content_roots:
                for sub, prefix in (("guides", "guides"), ("posts", "news")):
                    for p in sorted((root / sub).glob("*.md")) if (root / sub).is_dir() else []:
                        if p.name.lower() == "readme.md":
                            continue
                        try:
                            meta, _ = split_front_matter(p.read_text(encoding="utf-8"), str(p))
                        except ContentError:
                            continue
                        routes.add(f"/{prefix}/{meta.get('slug') or p.stem}/")
            try:
                for spec in FeedConfig.load(ROOT / "config" / "deals.yml").pages:
                    routes.add(f"/deals/{spec['slug']}/")
            except Exception:
                pass
            self._deal_routes = routes
        return self._deal_routes

    def _snapshot_routes(self, fs: FactSet) -> set[str]:
        out = set()
        for rec in fs.records:
            if rec.get("network"):
                out.add(f"/deals/network/{slugify(rec['network'])}/")
            if rec.get("destination"):
                out.add(f"/travel-esim/{slugify(rec['destination'])}/")
            if rec.get("provider"):  # broadband record
                out.add(f"/broadband/provider/{slugify(rec['provider'])}/")
        return out

    # -- one-off checks --------------------------------------------------------------------
    def check_template(self) -> list[Failure]:
        article = self.template_dir / "article.html"
        if not article.exists():
            return [Failure(str(article), "disclosure", "article template is missing")]
        text = article.read_text(encoding="utf-8")
        if not re.search(r"block\s+disclosure.*include\s+[\"']_disclosure\.html[\"']", text, re.S):
            return [Failure(str(article), "disclosure", "article template no longer includes _disclosure.html")]
        return []

    # -- per file ----------------------------------------------------------------------------
    def check_file(self, path: Path, peers: list[Page] | None = None) -> tuple[list[Failure], Page | None]:
        name = str(path)
        fails: list[Failure] = []

        def fail(rule: str, reason: str) -> None:
            fails.append(Failure(name, rule, reason))

        try:
            meta, body = split_front_matter(path.read_text(encoding="utf-8"), name)
        except ContentError as exc:
            return [Failure(name, "front-matter", str(exc).removeprefix(name + ": "))], None
        if meta.get("type") == "price_alert" and not meta.get("expires"):
            fail("expires", "a price_alert needs an 'expires' date")
        try:
            page = load_page(path, "guide" if path.parent.name == "guides" else "post")
        except ContentError as exc:
            if not fails:
                fail("front-matter", str(exc).removeprefix(name + ": "))
            return fails, None
        if page.expires and page.expires < page.published:
            fail("expires", "'expires' is earlier than 'published'")

        # shortcodes: a typo here would otherwise only show up when the site is built
        for m in _CALL_RE.finditer(page.body):
            if m.group(1) not in _ALLOWED:
                fail("shortcode", f"unknown shortcode {m.group(1)}()")
                continue
            try:
                _parse_args(m.group(1), m.group(2), name)
            except ContentError as exc:
                fail("shortcode", str(exc).removeprefix(name + ": "))

        # facts
        fs = FactSet()
        if page.type in REQUIRE_FACTS and not page.facts:
            fail("facts", f"a {page.type} needs a 'facts' list (deal id + snapshot date)")
        if page.facts:
            records, problems = load_fact_records(page.facts, self.data_dir)
            for p in problems:
                fail("facts", p)
            fs = build_factset(records, self.rises, self.today)
            if not problems:
                for written in unsupported_numbers(page.body, fs):
                    fail("numbers", f"{written} is not in the cited facts or derivable from them")

        # claims
        text = "\n".join([page.title, page.description, page.callout, prose(page.body)])
        for phrase in self.settings.banned_claims:
            if _phrase_regex(phrase).search(text):
                fail("claims", f"banned claim {phrase!r}")

        # links
        source_url = str(meta.get("source_url") or "").strip()
        extra = self._snapshot_routes(fs)
        for link in extract_links(page.body):
            reason = self._link_problem(link, fs, extra, source_url)
            if reason:
                fail("links", f"{link}: {reason}")

        # housekeeping
        if page.type == "price_alert" and not meta.get("event"):
            fail("event", "a price_alert needs an 'event' (for example price_drop)")
        fails += self._duplicates(page, name, peers or [], meta)

        # news impact callout
        self._callout(page, fail)

        # news
        if page.type == "news":
            self._news(page, source_url, body, fail)
        return fails, page

    def _link_problem(self, link: str, fs: FactSet, extra: set[str], source_url: str) -> str:
        if link.startswith("#"):
            return ""
        if link.strip() in fs.urls or (source_url and link.rstrip("/") == source_url.rstrip("/")):
            return ""
        parsed = urlparse(link)
        if parsed.scheme in ("http", "https"):
            host = (parsed.hostname or "").lower()
            if any(host == d or host.endswith("." + d) for d in self.settings.link_allowlist):
                return ""
            return "not an affiliate link from the cited facts, and the domain is not on the allowlist"
        if parsed.scheme or parsed.netloc:
            return f"{parsed.scheme or 'protocol-relative'} links are not allowed"
        if not link.startswith("/"):
            return "internal links must start with /"
        if not self._route_exists(parsed.path, extra):
            return "internal page does not exist"
        return ""

    def _duplicates(self, page: Page, name: str, peers: list[Page], meta: dict) -> list[Failure]:
        out = []
        others = [e for e in self.published if not _same_entry(e, page)]
        for e in others:
            if e.get("slug") == page.slug:
                out.append(Failure(name, "duplicate", f"slug {page.slug!r} is already in data/published.json for a different page"))
            if str(e.get("title", "")).strip().casefold() == page.title.strip().casefold():
                out.append(Failure(name, "duplicate", f"title {page.title!r} is already in data/published.json"))
        for p in peers:
            if p.slug == page.slug or p.title.strip().casefold() == page.title.strip().casefold():
                out.append(Failure(name, "duplicate", f"slug or title is already used by {p.source}"))
        event = str(meta.get("event") or "")
        if event:
            ids = {str(f.get("deal")) for f in page.facts if isinstance(f, dict)}
            window = timedelta(days=self.settings.repeat_window_days)
            history = [(set(map(str, e.get("deal_ids") or [])), e.get("event"), e.get("published"), e.get("slug"))
                       for e in others]
            history += [({str(f.get("deal")) for f in p.facts if isinstance(f, dict)}, p.event,
                         p.published.isoformat(), p.slug) for p in peers]
            for e_ids, e_event, e_pub, e_slug in history:
                try:
                    gap = abs(page.published - date.fromisoformat(str(e_pub)))
                except ValueError:
                    continue
                shared = ids & e_ids
                if e_event == event and shared and gap < window:
                    out.append(Failure(name, "repeat", f"deal {sorted(shared)[0]} already had a {event} post "
                                       f"({e_slug}) within {self.settings.repeat_window_days} days"))
                    break
        return out

    def _callout(self, page: Page, fail) -> None:
        if not (page.affects or page.callout):
            return
        if page.type != "news":
            fail("affects", "'affects' and 'callout' are only for news posts")
            return
        if page.callout and not page.affects:
            fail("affects", "a 'callout' needs an 'affects' list, or it is never shown")
        known = self.known_names()
        for entry in page.affects:
            if entry.strip().casefold() not in known:
                close = difflib.get_close_matches(entry.strip().casefold(), sorted(known), n=1)
                hint = f" (did you mean {close[0]!r}?)" if close else ""
                fail("affects", f"{entry!r} is not a provider or network name the site knows{hint}; use a name "
                                f"from the feed, config/providers.yml or config/broadband.yml")
        if page.callout:
            for problem in callout_problems(page.callout):
                fail("callout", problem)

    def _news(self, page: Page, source_url: str, body: str, fail) -> None:
        if not source_url.startswith(("http://", "https://")):
            fail("news-source", "a news post needs a 'source_url' (http or https) in its front matter")
        elif source_url.rstrip("/") not in {l.rstrip("/") for l in extract_links(body)}:
            fail("news-source", f"the body must link to the source ({source_url})")
        quotes = find_quotes(body)
        if len(quotes) > 1:
            fail("news-quote", f"{len(quotes)} quotes found; a news post may quote one short phrase at most")
        for q in quotes:
            words = len(re.sub(r"[“”\"]", "", q).split())
            if words > NEWS_QUOTE_MAX_WORDS:
                fail("news-quote", f"a quote is {words} words long; the limit is {NEWS_QUOTE_MAX_WORDS}")

    # -- many files --------------------------------------------------------------------------
    def check_paths(self, paths: list[Path]) -> list[Failure]:
        files = collect_files(paths)
        failures = self.check_template() if files else []
        seen: list[Page] = []
        for f in files:
            fails, page = self.check_file(f, peers=seen)
            failures += fails
            if page:
                seen.append(page)
        return failures


def collect_files(paths: list[Path]) -> list[Path]:
    files: list[Path] = []
    for p in paths:
        p = Path(p)
        found = sorted(p.rglob("*.md")) if p.is_dir() else [p]
        files += [f for f in found if f.name.lower() != "readme.md"]
    return list(dict.fromkeys(files))
