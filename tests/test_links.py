"""Crawl the sample build and check that every internal link points at a real file."""

import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urldefrag, urljoin, urlparse

from snapinsight.config import SiteSettings
from snapinsight.deals.esim import parse_esims
from snapinsight.deals.feed import FeedConfig, parse_feed
from snapinsight.site.build import SiteBuilder

ROOT = Path(__file__).resolve().parents[1]
CFG = FeedConfig.load(ROOT / "config" / "deals.yml")
FEED = (ROOT / "sample" / "deals_feed_sample.csv").read_text()


class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("a", "link") and a.get("href"):
            self.found.append(a["href"])
        elif tag in ("img", "script") and a.get("src"):
            self.found.append(a["src"])


def _target_exists(site: Path, page: Path, href: str) -> bool:
    href, _ = urldefrag(href.strip())
    if not href:
        return True  # pure #anchor
    parsed = urlparse(href)
    if parsed.scheme or parsed.netloc:  # http(s), mailto, tel, protocol-relative
        return True
    page_url = "/" + page.relative_to(site).as_posix()
    path = unquote(urlparse(urljoin(page_url, href)).path)
    target = site / path.lstrip("/")
    if path.endswith("/"):
        target = target / "index.html"
    return target.is_file() or (target.is_dir() and (target / "index.html").is_file())


def test_no_broken_internal_links(tmp_path):
    settings = SiteSettings("snapinsight.co.uk", "https://snapinsight.co.uk", "hello@snapinsight.co.uk")
    site = SiteBuilder(tmp_path / "site", settings).build(
        deals=parse_feed(FEED, CFG), feed_cfg=CFG, esims=parse_esims(FEED, CFG.columns, CFG.esim_config()))

    pages = sorted(site.rglob("*.html"))
    assert len(pages) > 10
    broken, checked = [], 0
    for page in pages:
        parser = _Links()
        parser.feed(page.read_text(encoding="utf-8"))
        for href in parser.found:
            checked += 1
            if not _target_exists(site, page, href):
                broken.append(f"{page.relative_to(site)} -> {href}")
    assert checked > 50
    assert not broken, "Broken internal links:\n" + "\n".join(broken)


def test_expected_pages_and_no_leads(tmp_path):
    settings = SiteSettings("snapinsight.co.uk", "https://snapinsight.co.uk", "hello@snapinsight.co.uk")
    site = SiteBuilder(tmp_path / "site", settings).build(deals=parse_feed(FEED, CFG), feed_cfg=CFG)
    for path in ("contact", "how-we-make-money", "how-we-check-prices", "privacy", "about", "broadband"):
        assert (site / path / "index.html").is_file()
    assert not (site / "leads").exists()
    home = (site / "index.html").read_text()
    assert "SnapInsight compares UK SIM-only, travel eSIM and broadband deals." in home
    assert not re.search(r"leads|companies house|stripe", home, re.I)
