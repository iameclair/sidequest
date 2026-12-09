"""News "What this means for your bill" callouts and broadband network detail. Offline: sample files, tmp folders."""

import json
import re
import shutil
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml

from snapinsight.__main__ import SAMPLE_TODAY, main
from snapinsight.agent.config import AgentConfig
from snapinsight.agent.editor import NEWS, Job
from snapinsight.agent.news import NewsItem, parse_feed
from snapinsight.agent.pipeline import DRAFTED, run_agent
from snapinsight.agent.writer import Draft, FakeWriter, assemble, build_facts, model_input, parse_reply
from snapinsight.config import SiteSettings
from snapinsight.content.callouts import callout_problems, callouts_for
from snapinsight.content.checker import Checker, Settings
from snapinsight.content.loader import ContentError, load_content, load_page
from snapinsight.content.names import known_provider_names
from snapinsight.deals.broadband import BroadbandDeal, load_broadband
from snapinsight.deals.esim import parse_esims
from snapinsight.deals.feed import FeedConfig, parse_feed as parse_deals
from snapinsight.site.build import SiteBuilder
from tests.test_links import _Links, _target_exists

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "sample"
TODAY = date.fromisoformat(SAMPLE_TODAY)
SETTINGS = SiteSettings("snapinsight.co.uk", "https://snapinsight.co.uk", "hello@snapinsight.co.uk")
CFG = FeedConfig.load(ROOT / "config" / "deals.yml")
FEED = (SAMPLE / "deals_feed_sample.csv").read_text()
NAMES = {"bluebird": "Bluebird", "pebble mobile": "Pebble Mobile", "wanderly": "Wanderly",
         "example fibre ltd": "Example Fibre Ltd", "sample broadband co": "Sample Broadband Co"}


def post(folder: Path, slug: str, *, days_ago=3, affects=("Bluebird",), callout="This could change what you pay.",
         draft=False, expires=None, type_="news", title=None) -> Path:
    meta = {"title": title or f"News {slug}", "slug": slug, "description": "A test news post.", "type": type_,
            "published": TODAY - timedelta(days=days_ago), "source_url": "https://www.ofcom.org.uk/news/x"}
    if affects is not None:
        meta["affects"] = list(affects)
    if callout is not None:
        meta["callout"] = callout
    if draft:
        meta["draft"] = True
    if expires:
        meta["expires"] = expires
    path = folder / "posts" / f"{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("---\n" + yaml.safe_dump(meta, sort_keys=False) + "---\nBody with a [source](https://www.ofcom.org.uk/news/x).\n",
                    encoding="utf-8")
    return path


def build(tmp_path, content_dir=None, bb=None, **kw):
    out = tmp_path / "site"
    content = load_content(content_dir) if content_dir else None
    SiteBuilder(out, SETTINGS, today=TODAY, **kw).build(
        deals=parse_deals(FEED, CFG), feed_cfg=CFG, esims=parse_esims(FEED, CFG.columns, CFG.esim_config()),
        content=content, broadband=bb)
    return out


def html(site, path):
    return (site / path / "index.html").read_text(encoding="utf-8")


def shown(page_html):
    return re.findall(r'<p class="callout-text">(.*?)</p>', page_html)


# ---- the rendered callout ----------------------------------------------------------------------
def test_callout_renders_on_the_matching_page_only(tmp_path):
    content = tmp_path / "c"
    post(content, "bluebird-news", callout="Bluebird customers could see a change.")
    site = build(tmp_path, content)
    page = html(site, "deals/network/bluebird")
    assert "What this means for your bill" in page
    assert shown(page) == ["Bluebird customers could see a change."]
    assert 'href="/news/bluebird-news/"' in page
    assert 'datetime="2026-12-06"' in page and "6 December 2026" in page
    for other in ("deals/network/pebble-mobile", "deals/network/northwind-mobile", "deals", "travel-esim/spain", "broadband"):
        assert "What this means for your bill" not in html(site, other)
    assert "bill-callout" not in html(site, "deals/cheapest-sim-only-deals")  # mixes providers


def test_callout_matches_esim_and_broadband_provider_pages_ignoring_capitals(tmp_path):
    content = tmp_path / "c"
    post(content, "esim-news", affects=["WANDERLY"], callout="Travel eSIM customers could notice a change.")
    post(content, "fibre-news", affects=["example fibre ltd"], callout="Broadband customers could notice a change.")
    bb = load_broadband(SAMPLE / "broadband.yml", TODAY, SAMPLE / "broadband_areas.yml")
    site = build(tmp_path, content, bb)
    assert shown(html(site, "travel-esim/spain")) == ["Travel eSIM customers could notice a change."]
    assert shown(html(site, "broadband/provider/example-fibre-ltd")) == ["Broadband customers could notice a change."]
    assert "bill-callout" not in html(site, "broadband/provider/sample-broadband-co")
    assert "bill-callout" not in html(site, "broadband/full-fibre")  # a page that mixes providers
    assert "bill-callout" not in html(site, "deals/network/bluebird")


def test_at_most_two_callouts_newest_first(tmp_path):
    content = tmp_path / "c"
    post(content, "oldest", days_ago=30, callout="Oldest one.")
    post(content, "newest", days_ago=1, callout="Newest one.")
    post(content, "middle", days_ago=10, callout="Middle one.")
    page = html(build(tmp_path, content), "deals/network/bluebird")
    assert shown(page) == ["Newest one.", "Middle one."]
    assert page.count('class="callout-text"') == 2


def test_ninety_day_window_and_configurable_days(tmp_path):
    assert AgentConfig.load().callout_days == 90
    content = tmp_path / "c"
    post(content, "edge", days_ago=90, callout="Exactly ninety days old.")
    post(content, "too-old", days_ago=91, callout="Ninety-one days old.")
    post(content, "recent", days_ago=40, callout="Forty days old.")
    assert shown(html(build(tmp_path, content), "deals/network/bluebird")) == ["Forty days old.", "Exactly ninety days old."]
    assert shown(html(build(tmp_path, content, callout_days=30), "deals/network/bluebird")) == []
    assert shown(html(build(tmp_path, content, callout_days=45), "deals/network/bluebird")) == ["Forty days old."]


def test_drafts_expired_future_and_non_news_never_show(tmp_path):
    content = tmp_path / "c"
    post(content, "draft", draft=True, callout="A draft.")
    post(content, "expired", expires=TODAY - timedelta(days=1), callout="Expired.")
    post(content, "future", days_ago=-2, callout="Not yet published.")
    post(content, "no-callout", callout=None)
    post(content, "guide-ish", type_="roundup", callout="Wrong type.")
    page = html(build(tmp_path, content), "deals/network/bluebird")
    assert "bill-callout" not in page
    # but a preview build that includes drafts still never shows a draft callout
    out = tmp_path / "preview"
    SiteBuilder(out, SETTINGS, today=TODAY).build(
        deals=parse_deals(FEED, CFG), feed_cfg=CFG, content=load_content(content, include_drafts=True))
    assert "bill-callout" not in html(out, "deals/network/bluebird")


def test_callouts_for_unit():
    from snapinsight.content.loader import Page
    def p(slug, days, **kw):
        return Page(kind="post", title=slug, slug=slug, description="d", type="news",
                    published=TODAY - timedelta(days=days), updated=TODAY - timedelta(days=days), author="a", body="b",
                    affects=["Bluebird"], callout="Text.", **kw)
    posts = [p("a", 5), p("b", 2), p("c", 8)]
    assert [x.slug for x in callouts_for(posts, {"bluebird"}, TODAY)] == ["b", "a"]
    assert callouts_for(posts, set(), TODAY) == [] and callouts_for(posts, {"other"}, TODAY) == []


def test_sample_build_shows_callout_and_link_crawl_passes(tmp_path):
    assert main(["build-site", "--sample", "--out", str(tmp_path / "s")]) == 0
    site = tmp_path / "s"
    assert "What this means for your bill" in html(site, "deals/network/bluebird")
    assert "What this means for your bill" in html(site, "travel-esim/spain")
    assert (site / "news" / "sample-news-callout" / "index.html").is_file()
    broken = []
    for page in sorted(site.rglob("*.html")):
        parser = _Links()
        parser.feed(page.read_text(encoding="utf-8"))
        broken += [f"{page.relative_to(site)} -> {h}" for h in parser.found if not _target_exists(site, page, h)]
    assert not broken, broken


# ---- front matter and the checker ---------------------------------------------------------------
def check(tmp_path, **kw):
    path = post(tmp_path / "c", "p", **kw)
    checker = Checker(data_dir=tmp_path / "nodata", today=TODAY, settings=Settings.load(),
                      content_roots=[tmp_path / "c"], known_names=NAMES)
    return checker.check_paths([path])


def test_loader_reads_affects_and_callout_and_rejects_bad_shapes(tmp_path):
    page = load_page(post(tmp_path, "x", affects=["Bluebird", " Wanderly "], callout="  Two   spaces. "), "post")
    assert page.affects == ["Bluebird", "Wanderly"] and page.callout == "Two spaces."
    path = post(tmp_path, "y")
    path.write_text(path.read_text().replace("affects:\n- Bluebird", "affects: [1, 2]"))
    with pytest.raises(ContentError, match="affects"):
        load_page(path, "post")


def test_checker_accepts_known_names_and_a_plain_callout(tmp_path):
    assert check(tmp_path, affects=["bluebird", "Wanderly"], callout="Bills could change. Check your message.") == []


def test_checker_fails_unknown_names_with_a_hint(tmp_path):
    fails = check(tmp_path, affects=["Bluebrid", "Pebble Mobile"])
    assert [f.rule for f in fails] == ["affects"]
    assert "'Bluebrid'" in fails[0].reason and "did you mean 'bluebird'" in fails[0].reason


@pytest.mark.parametrize("text", [
    "Plans now cost £5 more.", "You get 10GB extra.", "Speeds reach 500Mbps.", "It rises by 10%.",
    "It lasts 12 months.", "Ends in 30 days.", "Costs 2 pounds more £.",
])
def test_checker_forbids_every_figure_in_a_callout(tmp_path, text):
    fails = check(tmp_path, callout=text)
    assert "callout" in {f.rule for f in fails}, text
    assert "may not contain figures" in " ".join(f.reason for f in fails if f.rule == "callout")


def test_callout_other_rules(tmp_path):
    assert callout_problems("One. Two. Three.") and callout_problems("x" * 300) and callout_problems("See https://a.b")
    assert callout_problems("") and callout_problems("Fine and short.") == []
    assert {f.rule for f in check(tmp_path, callout="This is guaranteed to help.")} == {"claims"}  # claims rule applies
    assert {f.rule for f in check(tmp_path, affects=None)} == {"affects"}  # a callout with nothing it affects
    assert {f.rule for f in check(tmp_path, type_="roundup")} >= {"affects"}  # news only


def test_checker_reads_names_from_config_and_snapshots():
    names = known_provider_names(config_dirs=[ROOT / "config", SAMPLE], data_dirs=[SAMPLE / "data"])
    assert {"bluebird", "wanderly", "pebble mobile", "simbye", "example fibre ltd"} <= set(names)
    assert names["simbye"] == "Simbye"


def test_sample_content_passes_the_cli_checker(capsys):
    assert main(["check-content", "sample", "--data-dir", "sample/data"]) == 0


# ---- the writer proposes, code filters ---------------------------------------------------------------
def news_job():
    item = NewsItem("A provider changes its plans", "The provider will change some plans.", "https://example.org/n")
    return Job("new_post", "news", post_type=NEWS, event_name="news", news=item)


def news_facts():
    return build_facts(news_job(), today=TODAY, stats={}, rises={}, provider_names=["Bluebird", "Wanderly"])


def test_model_sees_the_allowed_names_but_no_links():
    shown_to_model = model_input(news_facts())
    assert shown_to_model["allowed_providers"] == ["Bluebird", "Wanderly"] and "links" not in shown_to_model


def test_parse_reply_reads_optional_news_keys():
    d = parse_reply('{"title": "t", "description": "d", "body": "b", "affects": ["Bluebird", 3], "callout": " Hi  there. "}')
    assert d.affects == ["Bluebird"] and d.callout == "Hi there."
    d = parse_reply('{"title": "t", "description": "d", "body": "b", "affects": "Bluebird"}')
    assert d.affects == [] and d.callout == ""


def front(text):
    return yaml.safe_load(text.split("---\n")[1])


def test_assemble_keeps_only_supplied_names_and_a_figure_free_callout():
    facts = news_facts()
    draft = Draft("T", "D", "Body.", affects=["bluebird", "Invented Mobile", "Wanderly", "Bluebird"],
                  callout="Customers could see a change to their bill.")
    meta = front(assemble(news_job(), draft, facts, TODAY, AgentConfig.load())[1])
    assert meta["affects"] == ["Bluebird", "Wanderly"] and meta["callout"] == "Customers could see a change to their bill."


@pytest.mark.parametrize("draft", [
    Draft("T", "D", "B.", affects=["Invented Mobile"], callout="A fine callout."),  # no valid name left
    Draft("T", "D", "B.", affects=["Bluebird"], callout="It is now £5 cheaper."),  # a figure
    Draft("T", "D", "B.", affects=["Bluebird"], callout=""),
])
def test_assemble_drops_the_callout_when_it_cannot_be_trusted(draft):
    meta = front(assemble(news_job(), draft, news_facts(), TODAY, AgentConfig.load())[1])
    assert "affects" not in meta and "callout" not in meta


def test_news_agent_run_writes_filtered_extras_and_stays_human_approved(tmp_path):
    data = tmp_path / "data"
    shutil.copytree(SAMPLE / "data", data)
    snap = json.loads((data / "snapshots" / "2026-12-08.json").read_text())
    (data / "snapshots" / "2026-12-09.json").write_text(json.dumps(snap | {"date": "2026-12-09"}))  # no price drop today
    content = tmp_path / "content"
    (content / "posts").mkdir(parents=True)
    cfg = AgentConfig.load()
    items = parse_feed((ROOT / "tests" / "fixtures" / "news_feed.xml").read_text())
    writer = FakeWriter(news_extras={"affects": ["Bluebird", "Not A Provider"],
                                     "callout": "Customers could see a change to their bill."})
    result = run_agent(data_dir=data, content_dir=content, today=TODAY, cfg=cfg, writer=writer,
                       price_rises=ROOT / "config" / "price_rises.yml", news_items=items, dry_run=False,
                       content_roots=[content, ROOT / "content"])
    assert result.status == DRAFTED and result.post_type == NEWS and result.auto_publish is False
    meta = front((content / "posts" / f"{result.slug}.md").read_text())
    assert meta["affects"] == ["Bluebird"] and "Not A Provider" not in json.dumps(meta, default=str)
    assert "callout" in result.pr_body() and "callout_days" in result.pr_body()
    # the file on disk passes the real checker, which knows the same names
    checker = Checker(data_dir=data, today=TODAY, settings=Settings.load(), content_roots=[content],
                      known_names={"bluebird": "Bluebird"})
    assert checker.check_paths([content / "posts" / f"{result.slug}.md"]) == []


# ---- broadband: provider facts strip -----------------------------------------------------------------
def fact(value, checked="2026-12-01", url="https://example.com/src"):
    return {"value": value, "source_url": url, "checked_on": checked}


def bb_file(tmp_path, facts, name="Testco"):
    deals = [{"provider": name, "package": "Fibre 100", "download_mbps": 100, "upload_mbps": 20,
              "technology": "part fibre", "monthly_price": 24.0, "upfront_cost": 0, "contract_months": 18,
              "url": "https://example.com/aff/t1", "source_url": "https://example.com/t1", "checked_on": "2026-12-01"}]
    provider = {"name": name}
    if facts is not None:
        provider["facts"] = facts
    path = tmp_path / "broadband.yml"
    path.write_text(yaml.safe_dump({"deals": deals, "providers": [provider]}), encoding="utf-8")
    return load_broadband(path, TODAY)


def bb_site(tmp_path, bb):
    out = tmp_path / "bbsite"
    SiteBuilder(out, SETTINGS, today=TODAY).build(deals=None, feed_cfg=None, broadband=bb)
    return out


def test_strip_shows_confirmed_facts_only_with_sources(tmp_path):
    bb = bb_file(tmp_path, {
        "network": fact("Openreach", url="https://example.com/n"),
        "cgnat": fact("Shared address by default; a public one is offered.", url="https://example.com/c"),
        "router": fact("", url="https://example.com/r"),  # empty placeholder
        "colour": fact("Blue"),  # not a known fact
    })
    page = html(bb_site(tmp_path, bb), "broadband/provider/testco")
    strip = re.search(r'<dl class="facts-strip">.*?</dl>', page, re.S).group(0)
    assert "What you get with Testco" in page
    assert strip.count('<div class="fact">') == 2
    assert "<dt>Network</dt>" in strip and 'href="https://example.com/n"' in strip and "Openreach" in strip
    assert "<dt>CGNAT</dt>" in strip and 'href="https://example.com/c"' in strip
    assert "Router" not in strip and "Blue" not in strip and "checked 1 Dec 2026" in strip
    assert "not confirmed" not in strip.lower()


def test_stale_facts_are_omitted(tmp_path, caplog):
    old = (TODAY - timedelta(days=121)).isoformat()
    edge = (TODAY - timedelta(days=120)).isoformat()
    bb = bb_file(tmp_path, {"network": fact("Openreach", checked=old), "router": fact("Router included", checked=edge)})
    page = html(bb_site(tmp_path, bb), "broadband/provider/testco")
    assert "Router included" in page and "Openreach" not in page.split("Networks and CGNAT")[0]
    assert "<dt>Network</dt>" not in page
    assert "over 120 days ago" in caplog.text


def test_only_stale_or_no_facts_means_no_strip(tmp_path):
    old = (TODAY - timedelta(days=200)).isoformat()
    for facts in (None, {}, {"network": fact("Openreach", checked=old)}, {"network": {"value": None}}):
        page = html(bb_site(tmp_path, bb_file(tmp_path, facts)), "broadband/provider/testco")
        assert "facts-strip" not in page and "What you get" not in page and "Networks and CGNAT explained" not in page


def test_fact_needs_a_source_and_a_valid_date(tmp_path):
    bb = bb_file(tmp_path, {"network": fact("Openreach", url=""), "cgnat": fact("x", checked="soon"),
                            "router": fact("y", checked="2027-02-01")})
    assert bb.providers["testco"].facts == {}


def test_shipped_config_has_no_facts():
    raw = yaml.safe_load((ROOT / "config" / "broadband.yml").read_text())
    assert raw["providers"] == [] and raw["deals"] == []
    bb = load_broadband(ROOT / "config" / "broadband.yml", TODAY)
    assert bb.providers == {}


def test_sample_strip_and_explainers(tmp_path):
    assert main(["build-site", "--sample", "--out", str(tmp_path / "s")]) == 0
    site = tmp_path / "s"
    ex = html(site, "broadband/provider/example-fibre-ltd")
    assert ex.count('<div class="fact">') == 3 and "example.com/example-fibre/cgnat" in ex
    sb = html(site, "broadband/provider/sample-broadband-co")
    assert sb.count('<div class="fact">') == 1 and "Openreach" in sb and "must not show" not in sb
    assert "facts-strip" not in html(site, "broadband/provider/pretend-cable-ltd")
    for path in ("broadband", "broadband/full-fibre"):
        page = html(site, path)
        assert 'id="network-and-cgnat"' in page and "Openreach" in page and "CGNAT" in page and "Symmetrical" in page
    assert 'id="full-fibre-explained"' in html(site, "broadband/full-fibre")


# ---- broadband: symmetrical ------------------------------------------------------------------------------
def deal(down, up):
    return BroadbandDeal("P", "pkg", down, up, "full fibre", 20.0, 0.0, 12, "https://e.com/a", "https://e.com/s",
                         TODAY)


def test_symmetrical_is_computed_from_the_deals_own_speeds():
    assert deal(500, 500).is_symmetrical and deal(1000, 1000.0).is_symmetrical
    assert not deal(500, 100).is_symmetrical and not deal(70, 20).is_symmetrical


def test_symmetrical_label_only_on_symmetrical_rows_and_not_a_badge(tmp_path):
    bb = load_broadband(SAMPLE / "broadband.yml", TODAY, SAMPLE / "broadband_areas.yml")
    page = html(bb_site(tmp_path, bb), "broadband")
    rows = [r for r in re.findall(r"<tr role=\"row\">.*?</tr>", page, re.S) if "plan-name" in r]
    by_package = {re.search(r'plan-name">(.*?)<', r).group(1): r for r in rows}
    assert 'class="sub sym">Symmetrical' in by_package["Fibre 500"] and "Symmetrical" in by_package["Fibre Gigabit"]
    for name in ("Fibre 70", "Fibre 70 No Contract", "Cable 200"):
        assert "Symmetrical" not in by_package[name]
    assert 'class="badge">Symmetrical' not in page  # the badge colour is for comparison badges only


def test_link_crawl_passes_for_broadband_provider_pages(tmp_path):
    bb = load_broadband(SAMPLE / "broadband.yml", TODAY, SAMPLE / "broadband_areas.yml")
    site = bb_site(tmp_path, bb)
    broken = []
    for page in sorted(site.rglob("*.html")):
        parser = _Links()
        parser.feed(page.read_text(encoding="utf-8"))
        broken += [f"{page.relative_to(site)} -> {h}" for h in parser.found if not _target_exists(site, page, h)]
    assert not broken, broken
