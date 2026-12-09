"""Render the static site into a folder that GitHub Pages serves."""

from __future__ import annotations

import json
import re
import shutil
import xml.etree.ElementTree as ET
from email.utils import format_datetime

import markdown

from datetime import datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from ..config import SiteSettings
from ..content import ContentSet, Page
from ..content.callouts import DEFAULT_CALLOUT_DAYS, callouts_for
from ..content.providers import strip_facts
from ..content.shortcodes import ShortcodeRenderer
from ..deals.broadband import BroadbandData
from ..deals.esim import TravelEsim, group_by_destination
from ..history.changes import TYPES, WeeklyChanges
from ..history.diff import NEW_DEAL, PRICE_DROP, PRICE_RISE, REMOVED_DEAL
from .table_badges import table_badges
from ..deals.feed import Deal, FeedConfig, apply_filters, slugify

ROOT = Path(__file__).resolve().parents[2]
PUBLISHER_LOGO = "static/brand/logo-mark-512.png"


def _env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(ROOT / "templates"),
        autoescape=select_autoescape(["html", "xml"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["gbp"] = lambda v: f"£{v:,.2f}".replace(".00", "")
    env.filters["pct"] = lambda v: f"{v:.1f}".removesuffix(".0") + "%"
    env.filters["thousands"] = lambda v: f"{v:,}"
    env.filters["shortdate"] = lambda v: datetime.fromisoformat(v).strftime("%-d %b") if v else ""
    env.filters["nicedate"] = lambda v: datetime.fromisoformat(v).strftime("%a %-d %b") if v else ""
    env.globals["table_badges"] = table_badges
    return env


# The affiliate button the agent writes into price alerts (raw HTML so it carries rel="sponsored").
# Expired alerts drop it, like the shortcode buttons.
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
DEAL_CTA_RE = re.compile(r'<p class="deal-cta">.*?</p>\s*', re.S)


class SiteBuilder:
    def __init__(self, out_dir: Path, settings: SiteSettings, badges: dict | None = None,
                 costs: dict | None = None, providers: dict | None = None, today=None,
                 callout_days: int = DEFAULT_CALLOUT_DAYS):
        self.out = out_dir
        self.callout_days = callout_days  # news callouts older than this many days are not shown
        self._posts: list[Page] = []
        # The day provider facts are judged against (120-day rule). A sample build passes its fixed
        # sample day, so the made-up sample facts never go stale.
        self.fact_day = today
        self.providers = providers or {}  # lowercase provider name -> Provider (config/providers.yml)
        self.settings = settings
        self.env = _env()
        self.env.globals["badges"] = badges or {}  # deal id -> price-history stats
        self.env.globals["costs"] = costs or {}  # deal id -> TrueCost
        self.urls: list[tuple[str, str | None]] = []  # (absolute url, lastmod or None)
        self.updated = datetime.now(timezone.utc)

    def _render(self, template: str, path: str, lastmod: str | None | bool = True, sitemap: bool = True,
                **ctx) -> None:
        """`path` is the URL path, e.g. 'deals/' -> deals/index.html.

        `lastmod` goes in the sitemap: True means the build date (right for pages
        built from today's feed), a date string is that date, None leaves it out.
        """
        target = self.out / path / "index.html" if path.endswith("/") or not path else self.out / path
        target.parent.mkdir(parents=True, exist_ok=True)
        html = self.env.get_template(template).render(
            site=self.settings, updated=self.updated, canonical=f"{self.settings.base_url}/{path}", **ctx
        )
        target.write_text(html, encoding="utf-8")
        if target.name == "index.html" and sitemap:
            if lastmod is True:
                lastmod = self.updated.date().isoformat()
            self.urls.append((f"{self.settings.base_url}/{path}", lastmod or None))

    def build(self, *, deals: list[Deal] | None, feed_cfg: FeedConfig | None,
              esims: list[TravelEsim] | None = None, content: ContentSet | None = None,
              broadband: BroadbandData | None = None, price_changes: WeeklyChanges | None = None) -> Path:
        content = content or ContentSet()
        self._posts = content.posts
        self.env.globals["has_guides"] = bool(content.guides)
        self.env.globals["has_news"] = bool(content.posts)
        logos = feed_cfg.partner_logos() if feed_cfg else {}
        self.env.globals["partner_logo"] = lambda name: logos.get(str(name or "").strip().lower())
        colours = feed_cfg.partner_name_colours() if feed_cfg else {}
        self.env.globals["partner_colour"] = lambda name: colours.get(str(name or "").strip().lower())
        if self.out.exists():
            shutil.rmtree(self.out)
        self.out.mkdir(parents=True)
        shutil.copytree(ROOT / "static", self.out / "static")

        deal_pages = self._deal_pages(deals or [], feed_cfg) if deals else []

        self._render("home.html", "", deal_pages=deal_pages[:6],
                     deal_count=len(deals or []), esim_count=len(esims or []))
        self._render("about.html", "about/", lastmod=None)
        self._render("privacy.html", "privacy/", lastmod=None)
        self._render("contact.html", "contact/", lastmod=None)
        self._render("how_we_make_money.html", "how-we-make-money/", lastmod=None)
        self._render("how_we_check_prices.html", "how-we-check-prices/", lastmod=None)
        broadband_urls = self._broadband_pages(broadband or BroadbandData(), feed_cfg)
        self._render("true_cost_tool.html", "tools/true-cost/", lastmod=None)

        if deals:
            self._render("deals_index.html", "deals/", pages=deal_pages, deals=deals[:10], total=len(deals))
            for page in deal_pages:
                self._render("deals_page.html", f"deals/{page['path']}/", page=page,
                             strip=self._facts_strip(page["deals"]),
                             callouts=self._callouts(self._page_names(page["deals"])),
                             related=[p for p in deal_pages if p is not page][:8],
                             guides=self._guides_for(content, f"/deals/{page['path']}/"))
        else:
            self._render("deals_soon.html", "deals/", providers=feed_cfg.sim_providers if feed_cfg else [])

        if esims:
            groups = group_by_destination(esims)
            self._render("esim_index.html", "travel-esim/", groups=groups, total=len(esims))
            for g in groups:
                self._render("esim_page.html", f"travel-esim/{g['path']}/", group=g,
                             callouts=self._callouts({e.merchant for e in g["esims"]}),
                             others=[o for o in groups if o is not g][:12],
                             guides=self._guides_for(content, f"/travel-esim/{g['path']}/"))
        else:
            providers = feed_cfg.esim_config().providers if feed_cfg else []
            self._render("esim_soon.html", "travel-esim/", providers=providers)

        deal_urls = {f"/deals/{p['path']}/": p["title"] for p in deal_pages}
        esim_urls = {f"/travel-esim/{g['path']}/": f"Travel eSIMs for {g['name']}"
                     for g in (group_by_destination(esims) if esims else [])}
        self._price_changes_page(price_changes, deals or [], esims or [], broadband or BroadbandData(),
                                 {*deal_urls, *esim_urls, *broadband_urls})
        self._content_pages(content, deals or [], esims or [], {**deal_urls, **esim_urls, **broadband_urls})
        self._write_seo_files()
        return self.out

    # -- provider facts strip ----------------------------------------------------
    @staticmethod
    def _page_names(deals: list[Deal]) -> list[str]:
        """The provider and network names of a page that shows one provider's deals (else none).

        A page counts as one provider's when all its deals share one network name and/or one merchant name.
        Pages that mix providers (such as "cheapest SIM-only deals") have no names, so they get no strip and
        no news callout.
        """
        names = []
        for field in ("network", "merchant"):
            values = {getattr(d, field).strip().casefold() for d in deals if getattr(d, field)}
            if len(values) == 1:
                names.append(next(getattr(d, field) for d in deals if getattr(d, field)))
        return names

    def _callouts(self, names) -> list[dict]:
        """News callouts for a page about `names`: at most 2, newest first, last `callout_days` days only."""
        today = self.fact_day or self.updated.date()
        wanted = {n for n in names if n}
        return [{"text": p.callout, "date": p.published, "title": p.title, "url": f"/{p.path}",
                 "names": [a for a in p.affects if a.strip().casefold() in {w.strip().casefold() for w in wanted}]}
                for p in callouts_for(self._posts, wanted, today, self.callout_days)]

    def _facts_strip(self, deals: list[Deal]) -> dict | None:
        """The "What you get" strip for a page that shows one provider's deals, or None.

        A page counts as one provider's when all its deals share one network name, or failing that
        one merchant name (matched to config/providers.yml ignoring capitals). Only confirmed facts
        go in; with none confirmed there is no strip.
        """
        names = self._page_names(deals)
        if not names or not self.providers:
            return None
        provider, facts = strip_facts(self.providers, names, self.fact_day or self.updated.date())
        return {"provider": provider, "facts": facts} if facts else None

    # -- price changes -----------------------------------------------------------
    def _price_changes_page(self, wc: WeeklyChanges | None, deals, esims, bb, paths: set[str]) -> None:
        """/price-changes/ always exists: a populated page, or an honest empty state."""
        live = {"deals": {d.id: d.url for d in deals}, "esims": {e.id: e.url for e in esims},
                "broadband": {d.id: d.url for d in bb.deals}}
        labels = {"deals": "SIM-only", "esims": "Travel eSIM", "broadband": "Broadband"}

        def page_for(c) -> str:
            rec = c.record
            if c.kind == "deals":
                guess, fallback = f"/deals/network/{slugify(rec.get('network') or '')}/", "/deals/"
            elif c.kind == "esims":
                guess, fallback = f"/travel-esim/{slugify(rec.get('destination') or '')}/", "/travel-esim/"
            else:
                guess, fallback = f"/broadband/provider/{slugify(rec.get('provider') or '')}/", "/broadband/"
            return guess if guess in paths else fallback

        titles = {PRICE_DROP: "Price drops", PRICE_RISE: "Price rises", NEW_DEAL: "New deals",
                  REMOVED_DEAL: "Deals removed"}
        groups = []
        for kind in TYPES:
            rows = [{"c": c, "kind_label": labels[c.kind], "page": page_for(c),
                     # the button only for a deal still in today's feed, using today's link
                     "buy": live[c.kind].get(c.id) if c.type != REMOVED_DEAL else None}
                    for c in (wc.of_type(kind) if wc else [])]
            if rows:
                groups.append({"type": kind, "title": titles[kind], "rows": rows})
        self._render("price_changes.html", "price-changes/", lastmod=(wc.latest_date if wc else None),
                     wc=wc, groups=groups, total=sum(len(g["rows"]) for g in groups),
                     start=wc.window_start.isoformat() if wc else "", end=wc.today.isoformat() if wc else "")

    # -- broadband ---------------------------------------------------------------
    def _broadband_pages(self, bb: BroadbandData, feed_cfg: FeedConfig | None = None) -> dict[str, str]:
        """/broadband/ always exists ("coming soon" while there are no confirmed deals). The other pages
        are made only when there is real data for them. Returns {url: title} for the pages made."""
        groups = bb.provider_groups()
        towns = bb.town_pages()
        town_links = [{"slug": t.slug, "name": t.name} for t in towns]
        urls: dict[str, str] = {}
        self._render("broadband.html", "broadband/", lastmod=True if bb.deals else None, bb=bb, groups=groups,
                     towns=town_links, providers=(feed_cfg.broadband_providers if feed_cfg and not bb.deals else []))
        if bb.deals:
            urls["/broadband/"] = "All broadband deals"
            specs = []
            if bb.full_fibre:
                specs.append(("full-fibre", "Full fibre broadband deals", bb.full_fibre,
                              "Full fibre means the fibre cable runs all the way to your home. Cheapest first.", "", ""))
            if bb.no_contract:
                specs.append(("no-contract", "No-contract broadband deals", bb.no_contract,
                              "Rolling monthly plans with no minimum term. Cheapest first.", "", ""))
            for g in groups:
                prov = bb.providers.get(g["slug"])
                specs.append((f"provider/{g['slug']}", f"{g['name']} broadband deals", g["deals"],
                              f"Every {g['name']} package we track, cheapest first.",
                              prov.address_checker_url if prov else "", g["name"]))
            for slug, title, *_ in specs:
                urls[f"/broadband/{slug}/"] = title
            for slug, title, deals, intro, checker, provider in specs:
                me = f"/broadband/{slug}/"
                prov = bb.providers.get(slug.split("/", 1)[1]) if slug.startswith("provider/") else None
                facts = prov.strip_facts() if prov else []
                self._render("broadband_page.html", f"broadband/{slug}/",
                             page={"title": title, "intro": intro, "deals": deals, "checker_url": checker,
                                   "provider": provider, "explain": slug == "full-fibre"},
                             # "What you get": confirmed facts only, none at all if nothing is confirmed
                             strip={"provider": prov.name, "facts": facts} if facts else None,
                             strip_note="/broadband/#network-and-cgnat",
                             callouts=self._callouts([provider]) if provider else [],
                             related=[{"url": u, "title": t} for u, t in urls.items() if u not in (me, "/broadband/")][:12])
        for t in towns:
            self._render("broadband_town.html", f"broadband/{t.slug}/", town=t)
        return urls

    def _guides_for(self, content: ContentSet, url: str) -> list[Page]:
        return [g for g in content.guides if url in self.related_paths(g)]

    # -- guides and posts --------------------------------------------------
    @staticmethod
    def related_paths(page: Page) -> list[str]:
        """Front matter `related` as site paths. A bare name is a network, e.g. "Lebara"."""
        out = []
        for item in page.related:
            item = item.strip()
            if not item.startswith("/"):
                item = f"/deals/network/{slugify(item)}"
            out.append(item.rstrip("/") + "/")
        return out

    def _article_html(self, page: Page, renderer: ShortcodeRenderer, expired: bool) -> str:
        # HTML comments hold the owner's notes in drafts: never send them to visitors, not even in the page source.
        body = HTML_COMMENT_RE.sub("", page.body)
        text, blocks = renderer.expand(body, page.source, no_links=expired)
        html = markdown.markdown(text, extensions=["tables", "sane_lists"], output_format="html")
        if expired:
            html = DEAL_CTA_RE.sub("", html)
        return renderer.restore(html, blocks)

    def _json_ld(self, page: Page) -> str:
        org = {"@type": "Organization", "name": "SnapInsight", "url": self.settings.base_url,
               "logo": {"@type": "ImageObject", "url": f"{self.settings.base_url}/{PUBLISHER_LOGO}"}}
        data = {
            "@context": "https://schema.org", "@type": "Article",
            "headline": page.title, "description": page.description,
            "datePublished": page.published.isoformat(), "dateModified": page.updated.isoformat(),
            "author": {"@type": "Organization" if page.author == "SnapInsight team" else "Person",
                       "name": page.author},
            "publisher": org,
            "mainEntityOfPage": f"{self.settings.base_url}/{page.path}",
        }
        return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")

    def _content_pages(self, content: ContentSet, deals, esims, targets: dict[str, str]) -> None:
        today = self.updated.date()
        renderer = ShortcodeRenderer(self.env, deals, esims, self.providers, today)
        for page in content.pages:
            expired = page.is_expired(today)
            related = [{"url": u, "title": targets[u]} for u in self.related_paths(page) if u in targets]
            # A draft only gets built for local preview (--include-drafts): keep it out of the sitemap.
            self._render("article.html", page.path, lastmod=page.updated.isoformat(),
                         sitemap=not page.draft, page=page,
                         body_html=self._article_html(page, renderer, expired), expired=expired,
                         related=related, json_ld=self._json_ld(page))
        live_guides = [g for g in content.guides if not g.draft]
        live_posts = [p for p in content.posts if not p.draft]
        if content.guides:  # in a preview with only drafts, the index itself stays out of the sitemap
            self._render("guides_index.html", "guides/", sitemap=bool(live_guides),
                         lastmod=max((g.updated for g in live_guides), default=today).isoformat(),
                         guides=content.guides)
        if content.posts:
            self._render("news_index.html", "news/", sitemap=bool(live_posts),
                         lastmod=max((p.updated for p in live_posts), default=today).isoformat(),
                         posts=content.posts, today=today)
            if live_posts:
                self._write_feed(live_posts)

    def _write_feed(self, posts: list[Page]) -> None:
        base = self.settings.base_url
        ET.register_namespace("atom", "http://www.w3.org/2005/Atom")
        rss = ET.Element("rss", version="2.0")
        ch = ET.SubElement(rss, "channel")
        for tag, text in (("title", "SnapInsight news and price alerts"), ("link", f"{base}/news/"),
                          ("description", "UK SIM-only and travel eSIM deal news, price alerts and round-ups."),
                          ("language", "en-gb")):
            ET.SubElement(ch, tag).text = text
        ET.SubElement(ch, "{http://www.w3.org/2005/Atom}link", href=f"{base}/feed.xml", rel="self",
                      type="application/rss+xml")
        newest = max(p.updated for p in posts)
        ET.SubElement(ch, "lastBuildDate").text = _rfc822(newest)
        for p in posts[:30]:
            item = ET.SubElement(ch, "item")
            ET.SubElement(item, "title").text = p.title
            ET.SubElement(item, "link").text = f"{base}/{p.path}"
            ET.SubElement(item, "guid", isPermaLink="true").text = f"{base}/{p.path}"
            ET.SubElement(item, "pubDate").text = _rfc822(p.published)
            ET.SubElement(item, "description").text = p.description
        ET.indent(rss)
        ET.ElementTree(rss).write(self.out / "feed.xml", encoding="utf-8", xml_declaration=True)

    def _deal_pages(self, deals: list[Deal], cfg: FeedConfig | None) -> list[dict]:
        pages = []
        for spec in (cfg.pages if cfg else []):
            matched = apply_filters(deals, spec.get("filters") or {})
            if matched:
                pages.append({"path": spec["slug"], "title": spec["title"],
                              "intro": spec.get("intro", ""), "deals": matched})
        if cfg is None or cfg.network_pages:
            networks = sorted({d.network for d in deals if d.network})
            for network in networks:
                matched = [d for d in deals if d.network == network]
                pages.append({"path": f"network/{slugify(network)}", "title": f"{network} SIM-only deals",
                              "intro": f"Every {network} SIM-only plan we track, cheapest first.",
                              "deals": matched})
        return pages

    def _write_seo_files(self) -> None:
        (self.out / "CNAME").write_text(self.settings.domain + "\n")
        (self.out / ".nojekyll").write_text("")
        (self.out / "robots.txt").write_text(
            f"User-agent: *\nAllow: /\nSitemap: {self.settings.base_url}/sitemap.xml\n")
        entries = "\n".join(
            f"  <url><loc>{u}</loc>" + (f"<lastmod>{m}</lastmod>" if m else "") + "</url>" for u, m in self.urls)
        (self.out / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"{entries}\n</urlset>\n")


def _rfc822(day) -> str:
    """RSS dates: midnight UTC on the given day, in RFC 822 form."""
    return format_datetime(datetime(day.year, day.month, day.day, tzinfo=timezone.utc))
