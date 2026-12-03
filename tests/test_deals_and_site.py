from pathlib import Path

from snapinsight.config import SiteSettings
from snapinsight.deals.feed import UNLIMITED, FeedConfig, apply_filters, parse_data, parse_feed, parse_months
from snapinsight.leads import export
from snapinsight.site.build import SiteBuilder

ROOT = Path(__file__).resolve().parents[1]
CFG = FeedConfig.load(ROOT / "config" / "deals.yml")
FEED = (ROOT / "sample" / "deals_feed_sample.csv").read_text()


def test_parsers():
    assert parse_data("Unlimited 5G data") == UNLIMITED
    assert parse_data("100GB SIM") == 100
    assert parse_data("500MB basic") == 0.5
    assert parse_data("30GB data with unlimited calls and texts") == 30
    assert parse_data("Unlimited SIM 30 Day") == UNLIMITED
    assert parse_months("12 Months") == 12
    assert parse_months("Rolling 30 day plan") == 1
    assert parse_months("24") == 24


def test_feed_excludes_handsets_and_sorts_by_price():
    deals = parse_feed(FEED, CFG)
    assert all("Handset" not in d.name for d in deals)
    assert [d.price for d in deals] == sorted(d.price for d in deals)
    assert deals[0].price == 3.0


def test_filters():
    deals = parse_feed(FEED, CFG)
    assert all(d.data_gb == UNLIMITED for d in apply_filters(deals, {"unlimited": True}))
    big_cheap = apply_filters(deals, {"min_data_gb": 100, "max_price": 15})
    # Unlimited counts as 100GB+, so the £15 unlimited plan qualifies too.
    assert {d.name for d in big_cheap} == {"Bluebird 100GB SIM Only 24 Months", "Northwind Mobile 150GB SIM 12 Months",
                                           "Pebble Mobile Unlimited Data SIM 12 Months"}
    assert all(d.contract_months == 1 for d in apply_filters(deals, {"max_contract_months": 1}))


def test_gzipped_feed(tmp_path):
    import gzip
    from snapinsight.deals.feed import load_feed_text
    p = tmp_path / "feed.csv.gz"
    p.write_bytes(gzip.compress(FEED.encode()))
    assert load_feed_text(str(p)) == FEED


def _settings():
    return SiteSettings(domain="snapinsight.co.uk", base_url="https://snapinsight.co.uk",
                        leads_checkout_url="https://checkout.example", leads_price="£19/month",
                        contact_email="hello@snapinsight.co.uk")


def test_site_builds_with_deals(tmp_path):
    leads = export.clean([{"company_number": "1", "company_name": "A LTD", "date_of_creation": "2026-11-25",
                           "sic_codes": ["62012"], "registered_office_address": {"postal_code": "RG1 1AA"}}])
    out = SiteBuilder(tmp_path / "site", _settings()).build(
        leads_summary=export.summarise(leads), leads_sample=export.sample(leads), leads_week=None,
        deals=parse_feed(FEED, CFG), feed_cfg=CFG)
    assert (out / "CNAME").read_text().strip() == "snapinsight.co.uk"
    deals_page = (out / "deals" / "unlimited-data-sim-only" / "index.html").read_text()
    assert 'rel="sponsored nofollow noopener"' in deals_page and "How we make money" in deals_page
    assert "https://checkout.example" in (out / "leads" / "index.html").read_text()
    sitemap = (out / "sitemap.xml").read_text()
    assert "https://snapinsight.co.uk/deals/network/bluebird/" in sitemap


def test_site_builds_without_any_data(tmp_path):
    out = SiteBuilder(tmp_path / "site", _settings()).build(
        leads_summary=None, leads_sample=[], leads_week=None, deals=None, feed_cfg=CFG)
    assert "How to choose a SIM-only deal" in (out / "deals" / "index.html").read_text()
    assert (out / "index.html").exists()
