"""The "What you get" provider facts strip and the /price-changes/ page. Offline: sample files and tmp folders."""

import re
from datetime import date
from pathlib import Path

import yaml

from snapinsight.__main__ import main
from snapinsight.config import SiteSettings
from snapinsight.content.providers import FIELDS, load_providers
from snapinsight.deals.esim import parse_esims
from snapinsight.deals.feed import FeedConfig, parse_feed
from snapinsight.history.changes import net_changes, weekly_changes, window_start
from snapinsight.history.diff import NEW_DEAL, PRICE_DROP, PRICE_RISE, REMOVED_DEAL
from snapinsight.history.store import Snapshot, save_snapshot
from snapinsight.site.build import SiteBuilder

ROOT = Path(__file__).resolve().parents[1]
CFG = FeedConfig.load(ROOT / "config" / "deals.yml")
FEED = (ROOT / "sample" / "deals_feed_sample.csv").read_text()
SETTINGS = SiteSettings("snapinsight.co.uk", "https://snapinsight.co.uk", "hello@snapinsight.co.uk")
TODAY = date(2026, 12, 9)


def feed():
    return parse_feed(FEED, CFG), parse_esims(FEED, CFG.columns, CFG.esim_config())


def build(tmp_path, providers=None, changes=None, name="site"):
    deals, esims = feed()
    return SiteBuilder(tmp_path / name, SETTINGS, providers=providers or {}, today=TODAY).build(
        deals=deals, feed_cfg=CFG, esims=esims, price_changes=changes)


def fact(value, checked="2026-12-01", url="https://example.com/src"):
    return {"value": value, "source_url": url, "checked_on": checked}


def providers_file(tmp_path, entries):
    path = tmp_path / "providers.yml"
    path.write_text(yaml.safe_dump({"providers": entries}))
    return load_providers(path)


# ---- facts strip ---------------------------------------------------------------------------------
def test_new_fact_fields_are_known_and_shortcode_accepts_them(tmp_path):
    from snapinsight.content.shortcodes import NOT_CONFIRMED_HTML, ShortcodeRenderer
    from snapinsight.site.build import _env
    assert {"speed_cap", "five_g", "wifi_calling"} <= set(FIELDS)
    providers = providers_file(tmp_path, [{"name": "Test Mobile", "facts": {
        "speed_cap": fact("No cap stated"), "five_g": {**fact(True)}, "wifi_calling": fact("Yes")}}])
    r = ShortcodeRenderer(_env(), None, None, providers, TODAY)
    for field, text in (("speed_cap", "No cap stated"), ("five_g", "Yes"), ("wifi_calling", "Yes")):
        _, blocks = r.expand(f'{{{{ provider_fact(provider="test mobile", field="{field}") }}}}', "x.md")
        html = next(iter(blocks.values()))
        assert text in html and "https://example.com/src" in html and html != NOT_CONFIRMED_HTML


def test_checker_accepts_new_shortcode_fields(tmp_path):
    from snapinsight.content.shortcodes import ShortcodeRenderer, _parse_args
    for field in ("speed_cap", "five_g", "wifi_calling"):
        assert _parse_args("provider_fact", f'provider="X", field="{field}"', "x.md")["field"] == field


def test_strip_shows_only_confirmed_facts_each_with_a_source(tmp_path):
    providers = providers_file(tmp_path, [{"name": "pebble MOBILE", "facts": {  # capitals do not matter
        "network": fact("Sample Net", url="https://example.com/n"),
        "five_g": fact(True, url="https://example.com/g"),
        "wifi_calling": fact("Yes", checked="2026-06-01", url="https://example.com/w"),  # stale: left out
        "speed_cap": {"value": None, "source_url": None, "checked_on": None},  # empty: left out
        "eu_roaming": fact("Included", url="https://example.com/e"),
        "credit_check": fact("No check", url="https://example.com/c"),  # not a strip fact
    }}])
    html = (build(tmp_path, providers) / "deals" / "network" / "pebble-mobile" / "index.html").read_text()
    strip = re.search(r'<dl class="facts-strip">.*?</dl>', html, re.S).group(0)
    assert "What you get with pebble MOBILE" in html
    for label, url in (("Network", "https://example.com/n"), ("5G", "https://example.com/g"),
                       ("EU roaming", "https://example.com/e")):
        assert f"<dt>{label}</dt>" in strip and f'href="{url}"' in strip
    assert "Sample Net" in strip and ">Yes</span>" in strip
    assert strip.count('<div class="fact">') == 3
    for left_out in ("Wi-Fi calling", "Speed cap", "Credit check", "Not confirmed", "not confirmed"):
        assert left_out not in strip
    assert "checked 1 Dec 2026" in strip


def test_no_strip_with_empty_config_or_other_provider(tmp_path):
    out = build(tmp_path, {})
    for page in (out / "deals" / "network").glob("*/index.html"):
        assert "facts-strip" not in page.read_text() and "What you get" not in page.read_text()
    other = providers_file(tmp_path, [{"name": "Bluebird", "facts": {"network": fact("Sample Net")}}])
    out = build(tmp_path, other, name="b")
    assert "facts-strip" in (out / "deals" / "network" / "bluebird" / "index.html").read_text()
    assert "facts-strip" not in (out / "deals" / "network" / "pebble-mobile" / "index.html").read_text()


def test_provider_with_only_stale_facts_shows_no_strip(tmp_path):
    providers = providers_file(tmp_path, [{"name": "Pebble Mobile", "facts": {
        "network": fact("Sample Net", checked="2026-01-01")}}])
    html = (build(tmp_path, providers) / "deals" / "network" / "pebble-mobile" / "index.html").read_text()
    assert "facts-strip" not in html and "What you get" not in html


def test_strip_not_on_pages_that_mix_providers(tmp_path):
    providers = providers_file(tmp_path, [{"name": "Pebble Mobile", "facts": {"network": fact("Sample Net")}}])
    out = build(tmp_path, providers)
    assert "facts-strip" not in (out / "deals" / "index.html").read_text()


def test_shipped_providers_file_has_no_values_for_new_fields():
    assert load_providers(ROOT / "config" / "providers.yml") == {}


def test_sample_providers_build_shows_strips(tmp_path):
    assert main(["build-site", "--sample", "--out", str(tmp_path / "s")]) == 0
    pebble = (tmp_path / "s" / "deals" / "network" / "pebble-mobile" / "index.html").read_text()
    bluebird = (tmp_path / "s" / "deals" / "network" / "bluebird" / "index.html").read_text()
    northwind = (tmp_path / "s" / "deals" / "network" / "northwind-mobile" / "index.html").read_text()
    assert pebble.count('<div class="fact">') == 5
    assert bluebird.count('<div class="fact">') == 2 and "Wi-Fi calling" not in bluebird  # stale one left out
    assert "facts-strip" not in northwind


# ---- price changes: net change logic ------------------------------------------------------------
def item(i, price, name=None):
    return {"id": i, "name": name or f"Plan {i}", "merchant": "M", "network": "N", "price": price,
            "upfront": 0.0, "data_gb": 10, "contract_months": 12, "url": f"https://example.com/{i}"}


def snaps(*days):
    """days: (date, {id: price}) pairs, oldest first."""
    return [Snapshot(d, [item(i, p) for i, p in items.items()]) for d, items in days]


def by_id(changes):
    return {c.id: c for c in changes}


def test_window_is_seven_calendar_days_ending_today():
    assert window_start(date(2026, 12, 9)) == date(2026, 12, 3)


def test_all_four_event_types_and_dates():
    s = snaps(("2026-12-02", {"a": 10, "b": 10, "c": 10}),
              ("2026-12-05", {"a": 8, "b": 12, "c": 10, "d": 5}),
              ("2026-12-09", {"a": 8, "b": 12, "d": 5}))
    got = by_id(net_changes(s, window_start(TODAY)))
    assert (got["a"].type, got["a"].old_price, got["a"].new_price, got["a"].date) == (PRICE_DROP, 10, 8, "2026-12-05")
    assert (got["b"].type, got["b"].old_price, got["b"].new_price) == (PRICE_RISE, 10, 12)
    assert (got["c"].type, got["c"].old_price, got["c"].new_price, got["c"].date) == (REMOVED_DEAL, 10, None, "2026-12-09")
    assert (got["d"].type, got["d"].new_price, got["d"].date) == (NEW_DEAL, 5, "2026-12-05")


def test_change_on_first_day_of_window_counts_but_the_day_before_does_not():
    # snapshots 1 Dec -> 2 Dec (change dated 2 Dec, outside) -> 3 Dec (unchanged) ... window starts 3 Dec
    outside = snaps(("2026-12-01", {"a": 10}), ("2026-12-02", {"a": 8}), ("2026-12-09", {"a": 8}))
    assert net_changes(outside, window_start(TODAY)) == []
    inside = snaps(("2026-12-02", {"a": 10}), ("2026-12-03", {"a": 8}), ("2026-12-09", {"a": 8}))
    got = net_changes(inside, window_start(TODAY))
    assert [(c.type, c.date) for c in got] == [(PRICE_DROP, "2026-12-03")]


def test_removed_then_readded_is_not_double_counted():
    same = snaps(("2026-12-03", {"a": 10}), ("2026-12-05", {}), ("2026-12-07", {"a": 10}))
    assert net_changes(same, window_start(TODAY)) == []
    cheaper = snaps(("2026-12-03", {"a": 10}), ("2026-12-05", {}), ("2026-12-07", {"a": 9}))
    got = net_changes(cheaper, window_start(TODAY))
    assert [(c.type, c.old_price, c.new_price, c.date) for c in got] == [(PRICE_DROP, 10, 9, "2026-12-07")]


def test_several_moves_become_one_row_and_round_trips_vanish():
    s = snaps(("2026-12-03", {"a": 10, "b": 10, "c": 4}), ("2026-12-05", {"a": 8, "b": 12, "c": 4, "n": 3}),
              ("2026-12-07", {"a": 7, "b": 10, "c": 4}))
    got = by_id(net_changes(s, window_start(TODAY)))
    assert (got["a"].old_price, got["a"].new_price, got["a"].date) == (10, 7, "2026-12-07")
    assert "b" not in got and "c" not in got and "n" not in got  # b back to 10; n appeared and left


def test_first_ever_snapshot_is_the_baseline_not_a_wave_of_new_deals(tmp_path):
    save_snapshot(tmp_path, snaps(("2026-12-08", {"a": 10, "b": 5}))[0])
    wc = weekly_changes(tmp_path, TODAY)
    assert wc.snapshot_count == 1 and wc.changes == [] and wc.first_date == "2026-12-08"


def test_snapshots_after_the_build_date_are_ignored(tmp_path):
    for s in snaps(("2026-12-05", {"a": 10}), ("2026-12-08", {"a": 9}), ("2026-12-12", {"a": 1})):
        save_snapshot(tmp_path, s)
    wc = weekly_changes(tmp_path, TODAY)
    assert wc.latest_date == "2026-12-08" and [(c.old_price, c.new_price) for c in wc.changes] == [(10, 9)]


# ---- price changes: the page ---------------------------------------------------------------------
def test_sample_snapshots_show_the_drop_with_a_working_button(tmp_path):
    assert main(["build-site", "--sample", "--out", str(tmp_path / "s")]) == 0
    html = (tmp_path / "s" / "price-changes" / "index.html").read_text()
    assert "Price drops" in html and "Northwind Mobile Unlimited SIM 30 Day" in html
    assert '<span class="was">£22</span> → £18' in html
    assert 'href="/deals/network/northwind-mobile/"' in html
    assert 'href="https://example.com/aff/1006" rel="sponsored nofollow noopener"' in html
    assert "Price rises" not in html and "No price changes" not in html
    # linked from home, SIM deals index, footer and the sitemap, with the latest snapshot date as lastmod
    for page in ("index.html", "deals/index.html"):
        assert 'href="/price-changes/"' in (tmp_path / "s" / page).read_text()
    assert "Price changes this week" in html
    sitemap = (tmp_path / "s" / "sitemap.xml").read_text()
    assert "<loc>https://snapinsight.co.uk/price-changes/</loc><lastmod>2026-12-09</lastmod>" in sitemap


def test_removed_deals_have_no_button_and_new_deals_in_the_feed_do(tmp_path):
    save_snapshot(tmp_path, Snapshot("2026-12-06", [item("gone", 10, "Gone Plan"), item("1001", 7, "Pebble old")]))
    save_snapshot(tmp_path, Snapshot("2026-12-08", [item("1001", 6, "Pebble Mobile 30GB SIM Only 30 Day"),
                                                    item("9999", 4, "Not in feed")]))
    html = (build(tmp_path, changes=weekly_changes(tmp_path, TODAY)) / "price-changes" / "index.html").read_text()
    removed = html[html.index("Deals removed"):].split("</section>")[0]
    assert "Gone Plan" in removed and "See deal" not in removed and "<a class=\"btn" not in removed
    drop = html[html.index("Price drops"):html.index("New deals")]
    assert 'href="https://example.com/aff/1001"' in drop  # still in today's feed: button with today's link
    new = html[html.index("New deals"):html.index("Deals removed")]
    assert "Not in feed" in new and "See deal" not in new  # not in today's feed: no button


def test_empty_states(tmp_path):
    none = (build(tmp_path, changes=weekly_changes(tmp_path / "missing", TODAY)) / "price-changes" / "index.html").read_text()
    assert "We started tracking prices recently" in none and "<table" not in none
    save_snapshot(tmp_path / "one", Snapshot("2026-12-08", [item("a", 1)]))
    one = (build(tmp_path, changes=weekly_changes(tmp_path / "one", TODAY), name="o") / "price-changes" / "index.html").read_text()
    assert "We started tracking prices on Tue 8 Dec" in one and "<table" not in one
    for s in snaps(("2026-12-07", {"a": 1}), ("2026-12-08", {"a": 1})):
        save_snapshot(tmp_path / "flat", s)
    flat = (build(tmp_path, changes=weekly_changes(tmp_path / "flat", TODAY), name="f") / "price-changes" / "index.html").read_text()
    assert "No price changes in the last 7 days." in flat and "<table" not in flat
    # the page always exists, even when the builder is given nothing at all
    assert "We started tracking prices recently" in (build(tmp_path, name="n") / "price-changes" / "index.html").read_text()


def test_live_build_with_no_snapshots_shows_the_empty_state(tmp_path, monkeypatch):
    monkeypatch.delenv("DEALS_FEED_URL", raising=False)
    assert main(["build-site", "--out", str(tmp_path / "live"), "--data-dir", str(tmp_path / "nodata")]) == 0
    assert "We started tracking prices recently" in (tmp_path / "live" / "price-changes" / "index.html").read_text()
    assert "<loc>https://snapinsight.co.uk/price-changes/</loc></url>" in (tmp_path / "live" / "sitemap.xml").read_text()


def test_rows_for_gone_networks_link_to_the_section_index(tmp_path):
    rec = item("x", 5, "Old plan")
    rec["network"] = "Vanished Net"
    save_snapshot(tmp_path, Snapshot("2026-12-06", [rec]))
    save_snapshot(tmp_path, Snapshot("2026-12-08", [item("1001", 6)]))
    html = (build(tmp_path, changes=weekly_changes(tmp_path, TODAY)) / "price-changes" / "index.html").read_text()
    assert '<a href="/deals/">Old plan</a>' in html


def test_link_crawl_passes_on_sample_build_with_changes_and_strips(tmp_path):
    from tests.test_links import _Links, _target_exists
    assert main(["build-site", "--sample", "--out", str(tmp_path / "s")]) == 0
    site = tmp_path / "s"
    broken = []
    for page in site.rglob("*.html"):
        parser = _Links()
        parser.feed(page.read_text(encoding="utf-8"))
        broken += [f"{page.relative_to(site)} -> {h}" for h in parser.found if not _target_exists(site, page, h)]
    assert not broken, broken
