"""Render the static site into a folder that GitHub Pages serves."""

from __future__ import annotations

import shutil

from datetime import datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from ..config import SiteSettings
from ..deals.esim import TravelEsim, group_by_destination
from ..deals.feed import Deal, FeedConfig, apply_filters, slugify

ROOT = Path(__file__).resolve().parents[2]


def _env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(ROOT / "templates"),
        autoescape=select_autoescape(["html", "xml"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["gbp"] = lambda v: f"£{v:,.2f}".replace(".00", "")
    env.filters["thousands"] = lambda v: f"{v:,}"
    env.filters["shortdate"] = lambda v: datetime.fromisoformat(v).strftime("%-d %b") if v else ""
    env.filters["nicedate"] = lambda v: datetime.fromisoformat(v).strftime("%a %-d %b") if v else ""
    return env


class SiteBuilder:
    def __init__(self, out_dir: Path, settings: SiteSettings, badges: dict | None = None,
                 costs: dict | None = None):
        self.out = out_dir
        self.settings = settings
        self.env = _env()
        self.env.globals["badges"] = badges or {}  # deal id -> price-history stats
        self.env.globals["costs"] = costs or {}  # deal id -> TrueCost
        self.urls: list[str] = []
        self.updated = datetime.now(timezone.utc)

    def _render(self, template: str, path: str, **ctx) -> None:
        """`path` is the URL path, e.g. 'deals/' -> deals/index.html."""
        target = self.out / path / "index.html" if path.endswith("/") or not path else self.out / path
        target.parent.mkdir(parents=True, exist_ok=True)
        html = self.env.get_template(template).render(
            site=self.settings, updated=self.updated, canonical=f"{self.settings.base_url}/{path}", **ctx
        )
        target.write_text(html, encoding="utf-8")
        if target.name == "index.html":
            self.urls.append(f"{self.settings.base_url}/{path}")

    def build(self, *, deals: list[Deal] | None, feed_cfg: FeedConfig | None, esims: list[TravelEsim] | None = None) -> Path:
        if self.out.exists():
            shutil.rmtree(self.out)
        self.out.mkdir(parents=True)
        shutil.copytree(ROOT / "static", self.out / "static")

        deal_pages = self._deal_pages(deals or [], feed_cfg) if deals else []

        self._render("home.html", "", deal_pages=deal_pages[:6],
                     deal_count=len(deals or []), esim_count=len(esims or []))
        self._render("about.html", "about/")
        self._render("privacy.html", "privacy/")
        self._render("contact.html", "contact/")
        self._render("how_we_make_money.html", "how-we-make-money/")
        self._render("how_we_check_prices.html", "how-we-check-prices/")
        self._render("broadband.html", "broadband/")
        self._render("true_cost_tool.html", "tools/true-cost/")

        if deals:
            self._render("deals_index.html", "deals/", pages=deal_pages, deals=deals[:10], total=len(deals))
            for page in deal_pages:
                self._render("deals_page.html", f"deals/{page['path']}/", page=page,
                             related=[p for p in deal_pages if p is not page][:8])
        else:
            self._render("deals_soon.html", "deals/")

        if esims:
            groups = group_by_destination(esims)
            self._render("esim_index.html", "travel-esim/", groups=groups, total=len(esims))
            for g in groups:
                self._render("esim_page.html", f"travel-esim/{g['path']}/", group=g,
                             others=[o for o in groups if o is not g][:12])
        else:
            providers = feed_cfg.esim_config().providers if feed_cfg else []
            self._render("esim_soon.html", "travel-esim/", providers=providers)

        self._write_seo_files()
        return self.out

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
        today = self.updated.date().isoformat()
        entries = "\n".join(f"  <url><loc>{u}</loc><lastmod>{today}</lastmod></url>" for u in self.urls)
        (self.out / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"{entries}\n</urlset>\n")
