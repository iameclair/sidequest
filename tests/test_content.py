"""Guides and posts: loading, shortcodes, routes, RSS, expiry, sitemap and structured data."""

import json
import re
import xml.etree.ElementTree as ET
from datetime import date
from email.utils import parsedate_to_datetime
from pathlib import Path

import pytest

from snapinsight.config import SiteSettings
from snapinsight.content import ContentError, load_content, load_page
from snapinsight.deals.esim import parse_esims
from snapinsight.deals.feed import FeedConfig, parse_feed
from snapinsight.site.build import SiteBuilder

ROOT = Path(__file__).resolve().parents[1]
CFG = FeedConfig.load(ROOT / "config" / "deals.yml")
FEED = (ROOT / "sample" / "deals_feed_sample.csv").read_text()
SAMPLE = ROOT / "sample" / "content"
SETTINGS = SiteSettings("snapinsight.co.uk", "https://snapinsight.co.uk", "hello@snapinsight.co.uk")


def build(tmp_path, content=None, feed=True):
    content = content if content is not None else load_content(SAMPLE)
    return SiteBuilder(tmp_path / "site", SETTINGS).build(
        deals=parse_feed(FEED, CFG) if feed else None, feed_cfg=CFG,
        esims=parse_esims(FEED, CFG.columns, CFG.esim_config()) if feed else None, content=content)


def read(site, path):
    return (site / path / "index.html").read_text(encoding="utf-8")


def test_sample_guide_and_post_render(tmp_path):
    site = build(tmp_path)
    guide = read(site, "guides/choosing-a-sim-only-deal")
    assert "<h1>How to choose a SIM-only deal</h1>" in guide
    assert "By SnapInsight team" in guide and "Last updated" in guide and "1 December 2026" in guide
    assert "How we make money" in guide  # disclosure
    post = read(site, "news/sample-price-alert")
    assert "Sample price alert from a provider" in post and "This deal has ended" not in post
    assert "choosing-a-sim-only-deal" in read(site, "guides")
    assert "sample-price-alert" in read(site, "news")


def test_shortcodes_show_sample_feed_data(tmp_path):
    guide = read(build(tmp_path), "guides/choosing-a-sim-only-deal")
    assert "SNAPSHORTCODE" not in guide and "{{" not in guide
    assert "Pebble Mobile 500MB Basic SIM 1 Month" in guide  # cheapest, matched case-insensitively
    assert "£3" in guide and "Total over contract" in guide  # shared table partial, true-cost column
    assert "Spain Travel eSIM 5GB 7 days" in guide and "USA Travel eSIM" not in guide
    assert "<table" in guide and "<p><div" not in guide and "<p><table" not in guide
    assert "No live deals to show right now" in guide  # unknown network: message, no error


def test_shortcodes_without_feed_say_so_and_show_no_price(tmp_path):
    guide = read(build(tmp_path, feed=False), "guides/choosing-a-sim-only-deal")
    assert guide.count("No live deals to show right now") == 4
    assert "£" not in re.sub(r"<script.*?</script>", "", guide, flags=re.S)


def test_expired_alert_has_banner_and_no_affiliate_links(tmp_path):
    site = build(tmp_path)
    expired = read(site, "news/sample-expired-alert")
    assert "This deal has ended" in expired
    assert "sponsored" not in expired and "See deal" not in expired and "example.com/aff" not in expired
    assert "<a class=\"btn" not in expired
    assert "Northwind Mobile" in expired  # table still shows, without buttons
    live = read(site, "news/sample-price-alert")
    assert 'rel="sponsored nofollow noopener"' in live
    assert "This deal has ended" in read(site, "news")  # flagged in the index too


def test_rss_is_valid_with_absolute_links(tmp_path):
    site = build(tmp_path)
    root = ET.parse(site / "feed.xml").getroot()
    assert root.tag == "rss" and root.get("version") == "2.0"
    items = root.findall("./channel/item")
    assert len(items) == 3  # the expired alert, the live alert and the news post with a callout
    for item in items:
        assert item.findtext("link").startswith("https://snapinsight.co.uk/news/")
        assert parsedate_to_datetime(item.findtext("pubDate")).year >= 2020
        assert item.findtext("title") and item.findtext("description")


def test_sitemap_lastmod_uses_updated_date(tmp_path):
    site = build(tmp_path)
    sitemap = (site / "sitemap.xml").read_text()
    assert ("<loc>https://snapinsight.co.uk/guides/choosing-a-sim-only-deal/</loc>"
            "<lastmod>2026-12-01</lastmod>") in sitemap
    # no 'updated' set: published date is used
    assert "<loc>https://snapinsight.co.uk/news/sample-expired-alert/</loc><lastmod>2020-01-02</lastmod>" in sitemap
    assert "<loc>https://snapinsight.co.uk/about/</loc></url>" in sitemap  # static page: no invented date


def test_json_ld_is_valid_article(tmp_path):
    html = read(build(tmp_path), "guides/choosing-a-sim-only-deal")
    raw = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1)
    data = json.loads(raw)
    assert data["@type"] == "Article"
    assert data["headline"] == "How to choose a SIM-only deal"
    assert data["datePublished"] == "2026-11-01" and data["dateModified"] == "2026-12-01"
    assert data["author"]["name"] == "SnapInsight team"
    assert data["publisher"]["name"] == "SnapInsight"
    assert data["publisher"]["logo"]["url"] == "https://snapinsight.co.uk/static/brand/logo-mark-512.png"


def test_related_links_both_ways(tmp_path):
    site = build(tmp_path)
    assert "/guides/choosing-a-sim-only-deal/" in read(site, "deals/network/pebble-mobile")
    assert "/guides/choosing-a-sim-only-deal/" in read(site, "travel-esim/spain")
    assert "/guides/choosing-a-sim-only-deal/" not in read(site, "deals/network/bluebird")
    guide = read(site, "guides/choosing-a-sim-only-deal")
    assert 'href="/deals/network/pebble-mobile/"' in guide and 'href="/travel-esim/spain/"' in guide


def test_no_content_means_no_guide_pages_or_footer_links(tmp_path):
    site = build(tmp_path, content=load_content(tmp_path / "nothing-here"))
    assert not (site / "guides").exists() and not (site / "news").exists() and not (site / "feed.xml").exists()
    assert 'href="/guides/"' not in read(site, "deals")


def _write(tmp_path, front, body="Hello.\n"):
    f = tmp_path / "p.md"
    f.write_text(f"---\n{front}\n---\n{body}")
    return f


def test_front_matter_errors_name_the_file(tmp_path):
    base = "title: T\ndescription: D\npublished: 2026-01-01"
    with pytest.raises(ContentError, match="expires"):
        load_page(_write(tmp_path, base + "\ntype: price_alert"), "post")
    with pytest.raises(ContentError, match="type must be"):
        load_page(_write(tmp_path, base + "\ntype: gossip"), "post")
    with pytest.raises(ContentError, match="front matter"):
        (tmp_path / "q.md").write_text("no front matter")
        load_page(tmp_path / "q.md", "post")
    page = load_page(_write(tmp_path, base + "\ntype: guide"), "guide")
    assert page.author == "SnapInsight team" and page.updated == date(2026, 1, 1) and page.slug == "p"


def test_unknown_shortcode_fails_loudly(tmp_path):
    guides = tmp_path / "content" / "guides"
    guides.mkdir(parents=True)
    (guides / "g.md").write_text("---\ntitle: T\ndescription: D\npublished: 2026-01-01\ntype: guide\n---\n"
                                 "{{ price_of(network=\"x\") }}\n")
    with pytest.raises(ContentError, match="unknown shortcode"):
        build(tmp_path, content=load_content(tmp_path / "content"))


def test_real_content_folders_exist():
    assert (ROOT / "content" / "guides").is_dir() and (ROOT / "content" / "posts").is_dir()
    load_content(ROOT / "content")  # whatever is there must load
