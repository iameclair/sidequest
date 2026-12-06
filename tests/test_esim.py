from pathlib import Path

from snapinsight.config import SiteSettings
from snapinsight.deals.esim import UNLIMITED, group_by_destination, parse_days, parse_destination, parse_esims
from snapinsight.deals.feed import FeedConfig, parse_feed
from snapinsight.site.build import SiteBuilder

ROOT = Path(__file__).resolve().parents[1]
CFG = FeedConfig.load(ROOT / "config" / "deals.yml")
FEED = (ROOT / "sample" / "deals_feed_sample.csv").read_text()


def test_destination_and_days_parsing():
    assert parse_destination("Spain eSIM 5 GB 7 days") == "Spain"
    assert parse_destination("eSIM for Japan 10GB") == "Japan"
    assert parse_destination("USA Travel eSIM Unlimited 10 days") == "USA"
    assert parse_days("20GB 30 Days") == 30
    assert parse_days("no days here") is None


def test_esims_are_split_from_sim_only():
    sim_only = parse_feed(FEED, CFG)
    esims = parse_esims(FEED, CFG.columns, CFG.esim_config())
    assert esims and all("eSIM" in e.name for e in esims)
    assert not any("eSIM" in d.name for d in sim_only)


def test_merchant_rule_catches_simbye():
    feed = ("aw_product_id,product_name,merchant_name,search_price,aw_deep_link\n"
            "1,Japan 10 GB 15 days,Simbye,12.00,https://x/1\n"
            "2,Pebble 30GB SIM Only 30 Day,Pebble,6.00,https://x/2\n")
    esims = parse_esims(feed, CFG.columns, CFG.esim_config())
    assert [e.merchant for e in esims] == ["Simbye"] and esims[0].validity_days == 15
    assert [d.merchant for d in parse_feed(feed, CFG)] == ["Pebble"]


def test_grouping_and_pages(tmp_path):
    esims = parse_esims(FEED, CFG.columns, CFG.esim_config())
    groups = group_by_destination(esims)
    spain = next(g for g in groups if g["name"] == "Spain")
    assert spain["from_price"] == 6.5 and spain["esims"][0].price == 6.5
    assert any(e.data_gb == UNLIMITED for e in esims)
    s = SiteSettings("snapinsight.co.uk", "https://snapinsight.co.uk", "#", "£19/month", "hello@snapinsight.co.uk")
    out = SiteBuilder(tmp_path / "site", s).build(leads_summary=None, leads_sample=[], leads_week=None,
                                                  deals=parse_feed(FEED, CFG), feed_cfg=CFG, esims=esims)
    page = (out / "travel-esim" / "spain" / "index.html").read_text()
    assert "Travel eSIMs for Spain" in page and 'rel="sponsored nofollow noopener"' in page
    assert "https://snapinsight.co.uk/travel-esim/usa/" in (out / "sitemap.xml").read_text()


def test_guide_when_no_esims(tmp_path):
    s = SiteSettings("snapinsight.co.uk", "https://snapinsight.co.uk", "#", "£19/month", "hello@snapinsight.co.uk")
    out = SiteBuilder(tmp_path / "site", s).build(leads_summary=None, leads_sample=[], leads_week=None,
                                                  deals=None, feed_cfg=CFG)
    page = (out / "travel-esim" / "index.html").read_text()
    assert "stay connected abroad" in page
    assert "awinmid=107814" in page and 'rel="sponsored nofollow noopener"' in page and "How we make money" in page
