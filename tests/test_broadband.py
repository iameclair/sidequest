"""Phase 7: broadband. Loader, pages, town pages, history, true cost, agent and checker. No network."""

import json
import logging
import re
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml

from snapinsight.__main__ import ROOT, SAMPLE_TODAY, main
from snapinsight.agent.config import AgentConfig
from snapinsight.agent.pipeline import DRAFTED, run_agent
from snapinsight.agent.writer import FakeWriter
from snapinsight.config import SiteSettings
from snapinsight.content.checker import Checker, Settings
from snapinsight.deals.broadband import (STALE_AFTER_DAYS, BroadbandDeal, BroadbandData, load_broadband)
from snapinsight.deals.broadband_areas import load_areas
from snapinsight.history.diff import NEW_DEAL, PRICE_DROP, REMOVED_DEAL, check_feed_sane, diff_snapshots
from snapinsight.history.stats import build_badges
from snapinsight.history.store import (Snapshot, broadband_records, load_history, load_snapshot, save_snapshot,
                                       snapshot_path)
from snapinsight.pricing.true_cost import CONFIRMED, find_entry, load_price_rises, total_contract_cost
from snapinsight.site.build import SiteBuilder
from tests.test_links import _Links, _target_exists

SAMPLE = ROOT / "sample"
TODAY = date.fromisoformat(SAMPLE_TODAY)
SETTINGS = SiteSettings("snapinsight.co.uk", "https://snapinsight.co.uk", "hello@snapinsight.co.uk")
CFG = AgentConfig.load()


def entry(**over):
    base = {"provider": "Testco", "package": "Fibre 100", "download_mbps": 100, "upload_mbps": 20,
            "technology": "part fibre", "monthly_price": 24.0, "upfront_cost": 0, "contract_months": 18,
            "url": "https://example.com/aff/t1", "source_url": "https://example.com/t1",
            "checked_on": TODAY.isoformat()}
    return base | over


def write_cfg(tmp_path, deals=(), providers=()):
    path = tmp_path / "broadband.yml"
    path.write_text(yaml.safe_dump({"deals": list(deals), "providers": list(providers)}), encoding="utf-8")
    return path


def write_areas(tmp_path, *areas):
    path = tmp_path / "areas.yml"
    path.write_text(yaml.safe_dump({"areas": list(areas)}), encoding="utf-8")
    return path


def area(**over):
    base = {"town": "Areaton", "local_authority": "Areaton LA", "gigabit_pct": 50, "full_fibre_pct": 30,
            "dataset": "Test dataset", "snapshot_date": "January 2026", "source_url": "https://example.com/data",
            "licence": "Open Government Licence v3.0", "attribution": "Test attribution."}
    return base | over


def build(tmp_path, bb, **kw):
    out = tmp_path / "site"
    SiteBuilder(out, SETTINGS, **kw).build(deals=None, feed_cfg=None, broadband=bb)
    return out


def page_text(site, path):
    return (site / path / "index.html").read_text(encoding="utf-8")


def sample_bb():
    return load_broadband(SAMPLE / "broadband.yml", TODAY, SAMPLE / "broadband_areas.yml")


# ---- loader ---------------------------------------------------------------------------------
def test_shipped_configs_are_empty_but_load():
    bb = load_broadband(ROOT / "config" / "broadband.yml", TODAY, ROOT / "config" / "broadband_areas.yml")
    assert bb.deals == [] and bb.providers == {} and bb.areas == [] and bb.town_pages() == []


def test_valid_entries_load_cheapest_first():
    bb = sample_bb()
    assert [d.price for d in bb.deals] == sorted(d.price for d in bb.deals) and len(bb.deals) == 5
    d = next(d for d in bb.deals if d.package == "Fibre Gigabit")
    assert (d.provider, d.download_mbps, d.upload_mbps, d.technology, d.price, d.upfront, d.contract_months) == \
        ("Example Fibre Ltd", 1000, 1000, "full fibre", 35.0, 0.0, 12)
    assert d.id == "example-fibre-ltd-fibre-gigabit" and d.name == "Example Fibre Ltd Fibre Gigabit"
    assert d.url.startswith("https://") and d.source_url and d.checked_on == date(2026, 11, 20)
    assert bb.stale == [] and bb.ignored == []


def test_technology_spellings_are_normalised(tmp_path):
    bb = load_broadband(write_cfg(tmp_path, [entry(technology="Full-Fibre"), entry(package="B", technology="CABLE")]),
                        TODAY)
    assert sorted(d.technology for d in bb.deals) == ["cable", "full fibre"]


def test_stale_entry_is_excluded_and_warned(tmp_path, caplog):
    old = (TODAY - timedelta(days=STALE_AFTER_DAYS + 1)).isoformat()
    edge = (TODAY - timedelta(days=STALE_AFTER_DAYS)).isoformat()
    path = write_cfg(tmp_path, [entry(package="Old", checked_on=old), entry(package="Edge", checked_on=edge)])
    with caplog.at_level(logging.WARNING, logger="snapinsight"):
        bb = load_broadband(path, TODAY)
    assert [d.package for d in bb.deals] == ["Edge"]  # exactly 120 days is still fresh
    assert [d.package for d in bb.stale] == ["Old"]
    assert "Testco Old" in caplog.text and "not confirmed" in caplog.text


@pytest.mark.parametrize("bad", [
    {"url": ""}, {"source_url": None}, {"upfront_cost": None}, {"upload_mbps": None},
    {"technology": "wireless"}, {"checked_on": "yesterday"}, {"checked_on": "2099-01-01"},
    {"monthly_price": "cheap"}, {"contract_months": "24"}, {"url": "not a link"}, {"package": " "},
])
def test_incomplete_entries_are_ignored_and_logged(tmp_path, caplog, bad):
    path = write_cfg(tmp_path, [entry(**bad), entry(package="Good")])
    with caplog.at_level(logging.WARNING, logger="snapinsight"):
        bb = load_broadband(path, TODAY)
    assert [d.package for d in bb.deals] == ["Good"]
    assert len(bb.ignored) == 1 and "Ignoring incomplete broadband entry" in caplog.text


def test_missing_file_gives_empty_data(tmp_path):
    bb = load_broadband(tmp_path / "nope.yml", TODAY, tmp_path / "nope2.yml")
    assert bb.deals == [] and bb.areas == []


def test_feed_loader_hook_merges_and_config_wins(tmp_path):
    from_feed = BroadbandDeal(provider="Feedco", package="F1", download_mbps=300, upload_mbps=30,
                              technology="full fibre", price=20.0, upfront=0.0, contract_months=12,
                              url="https://example.com/f", source_url="https://example.com/s", checked_on=TODAY)
    clash = BroadbandDeal(**{**from_feed.__dict__, "provider": "Testco", "package": "Fibre 100", "price": 1.0})

    class Loader:
        def load(self, today):
            assert today == TODAY
            return [from_feed, clash]

    bb = load_broadband(write_cfg(tmp_path, [entry()]), TODAY, feed_loaders=[Loader()])
    assert sorted((d.provider, d.price) for d in bb.deals) == [("Feedco", 20.0), ("Testco", 24.0)]


# ---- pages only with data ----------------------------------------------------------------------
def test_empty_config_gives_honest_coming_soon_page(tmp_path):
    site = build(tmp_path, BroadbandData())
    text = page_text(site, "broadband")
    assert "Broadband: coming soon" in text and "We do not compare broadband deals yet" in text
    assert "https://checker.ofcom.org.uk/" in text and "Full fibre" in text  # the plain-English explainer
    assert not re.search(r"See deal|sponsored", text)
    assert sorted(p.parent.relative_to(site).as_posix() for p in (site / "broadband").rglob("index.html")) == ["broadband"]


def test_pages_are_made_only_when_there_are_confirmed_deals(tmp_path):
    only_part = load_broadband(write_cfg(tmp_path, [entry(contract_months=18)]), TODAY)
    site = build(tmp_path, only_part)
    made = {p.parent.relative_to(site).as_posix() for p in (site / "broadband").rglob("index.html")}
    assert made == {"broadband", "broadband/provider/testco"}  # no full-fibre page, no no-contract page
    assert "Compare broadband deals" in page_text(site, "broadband")


def test_sample_pages(tmp_path):
    bb = sample_bb()
    site = build(tmp_path, bb)
    made = {p.parent.relative_to(site).as_posix() for p in (site / "broadband").rglob("index.html")}
    assert made == {"broadband", "broadband/full-fibre", "broadband/no-contract", "broadband/provider/example-fibre-ltd",
                    "broadband/provider/sample-broadband-co", "broadband/provider/pretend-cable-ltd",
                    "broadband/sampleton", "broadband/madeupham", "broadband/dataville"}
    index = page_text(site, "broadband")
    prices = [float(p) for p in re.findall(r'class="num">\s*<strong>£([\d.]+)', index)]  # monthly prices, in table order
    assert len(prices) == 5 and prices == sorted(prices)  # cheapest first
    ff = page_text(site, "broadband/full-fibre")
    assert "Fibre 500" in ff and "Fibre Gigabit" in ff and "Cable 200" not in ff and "Fibre 70" not in ff
    nc = page_text(site, "broadband/no-contract")
    assert "Fibre 70 No Contract" in nc and "Fibre 500" not in nc and "No contract (rolling monthly)" in nc
    prov = page_text(site, "broadband/provider/example-fibre-ltd")
    assert "Fibre 500" in prov and "Cable 200" not in prov and "check-your-address" in prov
    sitemap = (site / "sitemap.xml").read_text()
    assert "/broadband/full-fibre/" in sitemap and "/broadband/sampleton/" in sitemap
    for text in (index, ff, nc, prov):  # affiliate links keep rel="sponsored" and the disclosure
        assert 'rel="sponsored nofollow noopener"' in text and "How we make money" in text


def test_broadband_table_shows_speeds_technology_and_source(tmp_path):
    text = page_text(build(tmp_path, sample_bb()), "broadband")
    assert "500Mbps down" in text and "Full fibre" in text and "Part fibre" in text and "Cable" in text
    assert 'href="https://example.com/example-fibre/packages"' in text and "Checked 20 Nov" in text


# ---- town pages ----------------------------------------------------------------------------------
def test_no_town_pages_without_real_data(tmp_path):
    site = build(tmp_path, load_broadband(write_cfg(tmp_path, [entry()]), TODAY, write_areas(tmp_path)))
    assert not [p for p in (site / "broadband").iterdir() if p.name not in ("index.html", "provider")]


def test_incomplete_area_and_stale_coverage_do_not_make_a_town_page(tmp_path):
    stale = (TODAY - timedelta(days=STALE_AFTER_DAYS + 1)).isoformat()
    provs = [{"name": "Testco", "towns": [{"town": "Oldtown", "source_url": "https://example.com/c", "checked_on": stale},
                                          {"town": "Notown", "source_url": "", "checked_on": TODAY.isoformat()}]}]
    areas = write_areas(tmp_path, area(town="Noattr", attribution=""), area(town="Nolicence", licence=""),
                        area(town="Nopct", gigabit_pct=None, full_fibre_pct=None), area(town="Badpct", gigabit_pct=140))
    bb = load_broadband(write_cfg(tmp_path, [entry()], provs), TODAY, areas)
    assert bb.town_pages() == []
    assert load_areas(areas) == []


def test_town_page_from_area_figures_only(tmp_path):
    bb = load_broadband(write_cfg(tmp_path), TODAY, write_areas(tmp_path, area()))
    site = build(tmp_path, bb)
    text = page_text(site, "broadband/areaton")
    assert "Broadband in Areaton" in text and ">50%<" in text and ">30%<" in text
    assert "Test dataset" in text and "January 2026" in text and "Open Government Licence v3.0" in text
    assert "Test attribution." in text and "https://example.com/data" in text
    assert "check the exact address" in text.lower() or "exact address" in text
    assert "coming soon" in page_text(site, "broadband")  # still no confirmed deals
    assert "/broadband/areaton/" in page_text(site, "broadband")  # but the town is linked from the hub


def test_town_page_from_provider_naming_the_town(tmp_path):
    provs = [{"name": "Testco", "address_checker_url": "https://example.com/check",
              "towns": [{"town": "Provtown", "source_url": "https://example.com/where", "checked_on": TODAY.isoformat()}]}]
    bb = load_broadband(write_cfg(tmp_path, [entry(), entry(package="Cheaper", monthly_price=19.0)], provs), TODAY)
    site = build(tmp_path, bb)
    text = page_text(site, "broadband/provtown")
    assert "https://example.com/check" in text and "https://example.com/where" in text
    assert "Cheaper" in text and "Fibre 100" not in text  # only the provider's cheapest confirmed deal
    assert "Ofcom's published figures" in text and "How good is broadband in the area" not in text  # no area figures


def test_town_page_shows_cheapest_deal_and_total_contract_cost(tmp_path):
    bb = sample_bb()
    rises = load_price_rises(SAMPLE / "price_rises.yml")
    costs = {d.id: total_contract_cost(d, TODAY, find_entry(d, rises), TODAY) for d in bb.deals}
    text = page_text(build(tmp_path, bb, costs=costs), "broadband/sampleton")
    assert "Fibre 500" in text and "Fibre Gigabit" not in text  # Example Fibre's cheapest
    assert "£684" in text and "incl. 2 price rises" in text  # total over the contract
    assert "Sample Broadband Co" in text and "Fibre 70<" in text
    assert "Dataville" not in text


def test_town_with_a_reserved_name_is_skipped(tmp_path, caplog):
    bb = load_broadband(write_cfg(tmp_path), TODAY, write_areas(tmp_path, area(town="Full Fibre")))
    with caplog.at_level(logging.WARNING, logger="snapinsight"):
        assert bb.town_pages() == []
    assert "clash" in caplog.text


def test_never_claims_availability_at_an_address(tmp_path):
    site = build(tmp_path, sample_bb())
    for page in site.rglob("*.html"):
        text = re.sub(r"\s+", " ", page.read_text(encoding="utf-8")).lower()
        assert "available at your address" not in text, page
        assert "available at your" not in text and "available in your" not in text, page
    town = page_text(site, "broadband/sampleton")
    assert "exact address" in town and "https://checker.ofcom.org.uk/" in town


def test_link_crawl_passes_with_broadband(tmp_path):
    site = build(tmp_path, sample_bb())
    broken = []
    for page in sorted(site.rglob("*.html")):
        parser = _Links()
        parser.feed(page.read_text(encoding="utf-8"))
        broken += [f"{page.relative_to(site)} -> {h}" for h in parser.found if not _target_exists(site, page, h)]
    assert not broken, "\n".join(broken)


# ---- history, badges and true cost -------------------------------------------------------------
def snap(day, *deals):
    return Snapshot(day, [], [], broadband_records(deals))


def mk(price, **over):
    base = dict(provider="Testco", package="Fibre 100", download_mbps=100, upload_mbps=20, technology="part fibre",
                price=price, upfront=0.0, contract_months=18, url="https://example.com/aff/t1",
                source_url="https://example.com/t1", checked_on=date(2026, 11, 1))
    return BroadbandDeal(**(base | over))


def test_snapshot_store_has_a_broadband_kind(tmp_path):
    save_snapshot(tmp_path, snap("2026-12-01", mk(24.0)))
    raw = json.loads(snapshot_path(tmp_path, "2026-12-01").read_text())
    assert raw["broadband"][0]["id"] == "testco-fibre-100" and raw["broadband"][0]["download_mbps"] == 100
    assert raw["broadband"][0]["checked_on"] == "2026-11-01"
    back = load_snapshot(tmp_path, "2026-12-01")
    assert back.by_id("broadband")["testco-fibre-100"]["price"] == 24.0
    save_snapshot(tmp_path, Snapshot("2026-12-02", [{"id": "a", "name": "A", "price": 1}]))  # no broadband: key omitted
    assert "broadband" not in json.loads(snapshot_path(tmp_path, "2026-12-02").read_text())
    assert load_snapshot(tmp_path, "2026-12-02").broadband == []


def test_broadband_events_in_the_diff():
    old = snap("2026-12-01", mk(24.0), mk(30.0, package="Gone"), mk(30.0, package="Same"))
    new = snap("2026-12-02", mk(20.0), mk(30.0, package="Same"), mk(40.0, package="Fresh"))
    events = diff_snapshots(old, new)
    assert sorted((e.type, e.kind, e.id) for e in events) == [
        (NEW_DEAL, "broadband", "testco-fresh"), (PRICE_DROP, "broadband", "testco-fibre-100"),
        (REMOVED_DEAL, "broadband", "testco-gone")]
    drop = next(e for e in events if e.type == PRICE_DROP)
    assert (drop.old_price, drop.new_price) == (24.0, 20.0) and drop.new["download_mbps"] == 100


def test_broadband_going_stale_does_not_trip_the_broken_feed_guard():
    old = snap("2026-12-01", *[mk(20.0, package=f"P{i}") for i in range(6)])
    old.deals = [{"id": "d", "name": "D", "price": 5.0}]
    new = Snapshot("2026-12-02", [{"id": "d", "name": "D", "price": 5.0}], [], [])  # every broadband entry went stale
    check_feed_sane(old, new)  # no error


def history_with_drop(tmp_path):
    start = date(2026, 10, 1)
    for i in range(0, 70, 7):
        save_snapshot(tmp_path, snap((start + timedelta(days=i)).isoformat(), mk(30.0)))
    return load_history(tmp_path, "2026-12-09")


def test_history_badges_work_for_broadband(tmp_path):
    history = history_with_drop(tmp_path)
    cheaper = mk(24.0)
    badges = build_badges([cheaper], TODAY, history, "broadband")
    b = badges[cheaper.id]
    assert b.lowest_in_90_days and b.was_price == 30.0
    assert build_badges([cheaper], TODAY, history, "deals") == {}  # kinds do not mix
    text = page_text(build(tmp_path, BroadbandData(deals=[cheaper]), badges=badges), "broadband")
    assert "Lowest in 90 days" in text and "Was £30" in text
    # under 14 days of history: no badge
    short = [Snapshot("2026-12-05", [], [], broadband_records([mk(30.0)]))]
    assert build_badges([cheaper], TODAY, short, "broadband") == {}


def test_true_cost_for_a_broadband_deal():
    rises = load_price_rises(ROOT / "tests" / "fixtures" / "price_rises_test.yml")
    deal = mk(25.0, provider="Testco", contract_months=24, upfront=10.0)
    c = total_contract_cost(deal, TODAY, find_entry(deal, rises), TODAY)
    # starts in December: April 2027 and April 2028 rises of 1.50, paid for 12 and 8 months at 1.50 and 3.00 on top
    assert c.status == CONFIRMED and (c.rises, c.rise_extra, c.total) == (2, 42.0, 10 + 25 * 24 + 42)
    none = mk(25.0, provider="Nobody")
    assert total_contract_cost(none, TODAY, find_entry(none, rises), TODAY).status == "not_confirmed"


def test_sample_build_shows_true_cost_and_unconfirmed_wording(tmp_path):
    bb = sample_bb()
    rises = load_price_rises(SAMPLE / "price_rises.yml")
    costs = {d.id: total_contract_cost(d, TODAY, find_entry(d, rises), TODAY) for d in bb.deals}
    text = page_text(build(tmp_path, bb, costs=costs), "broadband")
    assert "£684" in text  # 25 x 24 months, plus 3.00 for each of 28 rise-months (two April rises)
    assert "Price rise not confirmed" in text  # providers with no entry
    assert "30-day" not in text


# ---- the CLI --------------------------------------------------------------------------------------
def test_cli_sample_build_has_broadband(tmp_path):
    out = tmp_path / "site"
    assert main(["build-site", "--sample", "--out", str(out), "--data-dir", str(tmp_path / "nodata")]) == 0
    assert "Compare broadband deals" in page_text(out, "broadband") and "£684" in page_text(out, "broadband")
    assert (out / "broadband" / "sampleton" / "index.html").is_file()


def test_cli_live_build_with_empty_configs_shows_coming_soon(tmp_path, monkeypatch, caplog):
    monkeypatch.delenv("DEALS_FEED_URL", raising=False)
    out = tmp_path / "site"
    assert main(["build-site", "--out", str(out), "--data-dir", str(tmp_path / "nodata")]) == 0
    assert "Broadband: coming soon" in page_text(out, "broadband")
    assert not (out / "broadband" / "full-fibre").exists() and not (out / "broadband" / "provider").exists()


def test_cli_snapshot_sample_saves_broadband(tmp_path):
    assert main(["snapshot", "--sample", "--date", "2026-12-09", "--data-dir", str(tmp_path)]) == 0
    snap_ = load_snapshot(tmp_path, "2026-12-09")
    assert len(snap_.broadband) == 5 and snap_.deals


# ---- the checker and the agent ---------------------------------------------------------------------
def checker_data(tmp_path, day="2026-12-08"):
    data = tmp_path / "data"
    save_snapshot(data, snap(day, mk(24.0, download_mbps=500)))
    (data / "published.json").write_text("[]")
    return data


def post(tmp_path, body, name="b.md"):
    p = tmp_path / "content" / "posts" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("---\ntitle: Broadband test\nslug: broadband-test\ndescription: Test.\ntype: roundup\npublished: 2026-12-08\n"
                 "facts:\n  - {deal: testco-fibre-100, snapshot: '2026-12-08', kind: broadband}\n---\n" + body + "\n",
                 encoding="utf-8")
    return p


def run_checker(tmp_path, body):
    data = checker_data(tmp_path)
    checker = Checker(data_dir=data, today=date(2026, 12, 9), settings=Settings.load(),
                      content_roots=[tmp_path / "content"])
    return checker.check_paths([post(tmp_path, body)])


def test_checker_accepts_mbps_facts_and_blocks_others(tmp_path):
    ok = "Testco Fibre 100 is £24 a month with 500Mbps down and 20Mbps up on an 18 month contract."
    assert run_checker(tmp_path, ok) == []
    bad = run_checker(tmp_path / "x", "It reaches 900Mbps for £24 a month.")
    assert any(f.rule == "numbers" and "900Mbps" in f.reason for f in bad)
    gbps = run_checker(tmp_path / "y", "Speeds of 0.5Gbps for £24 a month.")  # 0.5Gbps is 500Mbps
    assert gbps == []


def test_checker_allows_price_times_months_and_the_provider_page_link(tmp_path):
    rises = ROOT / "tests" / "fixtures" / "price_rises_test.yml"
    data = checker_data(tmp_path)
    checker = Checker(data_dir=data, today=date(2026, 12, 9), settings=Settings.load(), price_rises=rises,
                      content_roots=[tmp_path / "content"])
    p = post(tmp_path, "Over the contract it adds up to £" + str(24 * 18 + 0) + " with no rise. See [all Testco deals](/broadband/provider/testco/).")
    assert checker.check_paths([p]) == []


def broadband_days(tmp_path):
    data = tmp_path / "data"
    save_snapshot(data, snap("2026-12-08", mk(30.0, download_mbps=500)))
    save_snapshot(data, snap("2026-12-09", mk(24.0, download_mbps=500)))
    (data / "published.json").write_text("[]")
    content = tmp_path / "content"
    (content / "posts").mkdir(parents=True)
    (content / "guides").mkdir()
    return data, content


def test_agent_writes_a_broadband_price_alert_that_passes_the_checker(tmp_path):
    data, content = broadband_days(tmp_path)
    result = run_agent(data_dir=data, content_dir=content, today=date(2026, 12, 9), cfg=CFG, writer=FakeWriter(),
                       price_rises=ROOT / "config" / "price_rises.yml", dry_run=False,
                       content_roots=[content, ROOT / "content"])
    assert result.status == DRAFTED and result.job.post_type == "price_alert"
    event = result.job.events[0]
    assert event.kind == "broadband" and event.id == "testco-fibre-100"
    text = (content / "posts" / f"{result.slug}.md").read_text()
    assert "kind: broadband" in text and "500Mbps" in text and "/broadband/provider/testco/" in text
    assert "https://example.com/aff/t1" in text and 'rel="sponsored nofollow noopener"' in text
    assert "depends on the exact address" in text
    checker = Checker(data_dir=data, today=date(2026, 12, 9), settings=Settings.load(), content_roots=[content])
    assert checker.check_paths([content / "posts" / f"{result.slug}.md"]) == []
    log = json.loads((data / "published.json").read_text())
    assert log[0]["deal_ids"] == ["testco-fibre-100"] and log[0]["event"] == "price_drop"


def test_agent_blocks_a_wrong_number_in_a_broadband_draft(tmp_path):
    data, content = broadband_days(tmp_path)
    result = run_agent(data_dir=data, content_dir=content, today=date(2026, 12, 9), cfg=CFG,
                       writer=FakeWriter("wrong_number"), price_rises=ROOT / "config" / "price_rises.yml",
                       dry_run=False, content_roots=[content, ROOT / "content"])
    assert result.status == "blocked" and list((content / "posts").iterdir()) == []
