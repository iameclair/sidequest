from pathlib import Path

from snapinsight.config import SiteSettings
from snapinsight.deals.feed import UNLIMITED, FeedConfig, apply_filters, parse_data, parse_feed, parse_months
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
                        contact_email="hello@snapinsight.co.uk")


def test_site_builds_with_deals(tmp_path):
    out = SiteBuilder(tmp_path / "site", _settings()).build(deals=parse_feed(FEED, CFG), feed_cfg=CFG)
    assert (out / "CNAME").read_text().strip() == "snapinsight.co.uk"
    deals_page = (out / "deals" / "unlimited-data-sim-only" / "index.html").read_text()
    assert 'rel="sponsored nofollow noopener"' in deals_page and "How we make money" in deals_page
    assert not (out / "leads").exists()
    sitemap = (out / "sitemap.xml").read_text()
    assert "https://snapinsight.co.uk/deals/network/bluebird/" in sitemap


def test_site_builds_without_any_data(tmp_path):
    out = SiteBuilder(tmp_path / "site", _settings()).build(deals=None, feed_cfg=CFG)
    assert "How to choose a SIM-only deal" in (out / "deals" / "index.html").read_text()
    assert (out / "index.html").exists()


def test_sim_provider_boxes_on_deals_guide_without_feed(tmp_path):
    from snapinsight.config import SiteSettings
    from snapinsight.site.build import SiteBuilder
    s = SiteSettings("snapinsight.co.uk", "https://snapinsight.co.uk", "hello@snapinsight.co.uk")
    out = SiteBuilder(tmp_path / "site", s).build(deals=None, feed_cfg=CFG)
    page = (out / "deals" / "index.html").read_text()
    assert "awinmid=128157" in page and "awinmid=30681" in page
    assert 'rel="sponsored nofollow noopener"' in page and "How we make money" in page


def test_chattr_and_fastr_boxes_without_feed(tmp_path):
    from snapinsight.config import SiteSettings
    from snapinsight.site.build import SiteBuilder
    s = SiteSettings("snapinsight.co.uk", "https://snapinsight.co.uk", "hello@snapinsight.co.uk")
    out = SiteBuilder(tmp_path / "site", s).build(deals=None, feed_cfg=CFG)
    assert "awinmid=115559" in (out / "deals" / "index.html").read_text()
    bb = (out / "broadband" / "index.html").read_text()
    assert "awinmid=131511" in bb and 'rel="sponsored nofollow noopener"' in bb and "How we make money" in bb
    assert "available at your address" not in bb.lower()


def test_partner_logo_shown_when_set_and_name_otherwise(tmp_path):
    from snapinsight.config import SiteSettings
    from snapinsight.site.build import SiteBuilder
    s = SiteSettings("snapinsight.co.uk", "https://snapinsight.co.uk", "hello@snapinsight.co.uk")
    out = SiteBuilder(tmp_path / "site", s).build(deals=None, feed_cfg=CFG)
    page = (out / "deals" / "index.html").read_text()
    # Chattr has an official logo: shown as an image with the brand name as its alt text.
    assert 'src="/static/brand/partners/chattr.png" alt="Chattr"' in page
    assert (out / "static" / "brand" / "partners" / "chattr.png").exists()
    # Fastr has no logo yet: its card shows the name as plain text.
    bb = (out / "broadband" / "index.html").read_text()
    assert '<h3 class="partner-name" style="color: #0099bf">Fastr</h3>' in bb
    # Every logo path in the config points at a real file.
    root = Path(__file__).resolve().parent.parent
    for path in CFG.partner_logos().values():
        assert (root / path).is_file(), path


def test_worldsim_and_gofibre_cards(tmp_path):
    from snapinsight.config import SiteSettings
    from snapinsight.site.build import SiteBuilder
    s = SiteSettings("snapinsight.co.uk", "https://snapinsight.co.uk", "hello@snapinsight.co.uk")
    out = SiteBuilder(tmp_path / "site", s).build(deals=None, feed_cfg=CFG)
    bb = (out / "broadband" / "index.html").read_text()
    assert "awinmid=112018&amp;awinaffid=3176487" in bb or "awinmid=112018&awinaffid=3176487" in bb
    assert 'src="/static/brand/partners/gofibre.png" alt="GoFibre"' in bb
    esim = (out / "travel-esim" / "index.html").read_text()
    assert "awinmid=104675" in esim
    assert '<h3 class="partner-name" style="color: #1a9e5c">WorldSIM</h3>' in esim
    assert "WorldSIM" in CFG.travel_esim["merchants"]
