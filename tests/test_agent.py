"""Phase 5 tests: editor rules, news watcher, writer/checker loop. No network, no real model."""

import json
import shutil
from datetime import date, timedelta
from pathlib import Path

import pytest

from snapinsight.__main__ import ROOT, main
from snapinsight.agent.config import AgentConfig
from snapinsight.agent.editor import (NEWS, NOTHING, NEW_POST, PRICE_ALERT, REFRESH_PAGE, ROUNDUP, choose_job,
                                      is_notable, score)
from snapinsight.agent.news import fetch_feeds, match_items, matches_keywords, parse_feed
from snapinsight.agent.pipeline import BLOCKED, DRAFTED, REFRESH, run_agent
from snapinsight.agent.writer import (AnthropicClient, DraftError, FakeWriter, ModelError, ModelWriter, parse_reply,
                                      model_input)
from snapinsight.content.checker import Checker, Settings
from snapinsight.history.diff import Event
from snapinsight.history.stats import DealStats
from snapinsight.history.store import Snapshot, save_snapshot
from snapinsight.site.build import DEAL_CTA_RE

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE_DATA = ROOT / "sample" / "data"
PRICE_RISES = ROOT / "config" / "price_rises.yml"
CFG = AgentConfig.load()


def drop(id_, old, new, name="Deal"):
    rec = {"id": id_, "name": name, "merchant": "M", "network": "N", "price": new, "upfront": 0.0,
           "data_gb": 10.0, "contract_months": 12, "url": f"https://example.com/aff/{id_}"}
    return Event("price_drop", "deals", id_, name, old, new, "2026-12-01", "2026-12-09",
                 rec | {"price": old}, rec)


def stat(low90=False):
    return DealStats("2026-10-01", 0, 1, 1, 60, lowest_in_90_days=low90)


def pub(slug, day, type_="price_alert", ids=("1",), event="price_drop"):
    return {"slug": slug, "title": slug, "type": type_, "published": day, "deal_ids": list(ids), "event": event}


TUESDAY = date(2026, 12, 8)
MONDAY = date(2026, 12, 7)


def job(events, published=(), today=TUESDAY, stats=None, **kw):
    return choose_job(today=today, events=events, stats=stats or {}, published=list(published), cfg=CFG, **kw)


# ---- config ----------------------------------------------------------------------------------
def test_config_values_match_the_plan():
    assert (CFG.drop_min_gbp, CFG.drop_min_percent) == (1.0, 10.0)
    assert (CFG.max_posts_per_day, CFG.max_posts_per_week, CFG.roundup_weekday) == (1, 4, 0)
    assert CFG.max_model_calls_per_day == 2
    assert CFG.auto_publish and not any(CFG.auto_publish.values())
    assert CFG.model and "Lebara" in CFG.news_keywords


# ---- editor ----------------------------------------------------------------------------------
def test_threshold_pounds_or_percent():
    assert is_notable(drop("1", 20.0, 19.0), {}, CFG)       # exactly 1 pound
    assert is_notable(drop("1", 5.0, 4.5), {}, CFG)         # exactly 10 per cent
    assert not is_notable(drop("1", 20.0, 19.5), {}, CFG)   # 50p and 2.5%
    assert is_notable(drop("1", 20.0, 19.99), {"1": stat(low90=True)}, CFG)  # lowest in 90 days always counts
    rise = drop("1", 5.0, 9.0)
    rise.type = "price_rise"
    assert not is_notable(rise, {}, CFG)


def test_scoring_prefers_lowest_in_90_days_then_percent():
    small_but_lowest = drop("1", 20.0, 19.9)
    big_drop = drop("2", 10.0, 5.0)
    medium = drop("3", 10.0, 8.0)
    stats = {"1": stat(low90=True)}
    assert score(small_but_lowest, stats) > score(big_drop, stats) > score(medium, stats)
    chosen = job([medium, big_drop, small_but_lowest], stats=stats)
    assert chosen.action == NEW_POST and chosen.post_type == PRICE_ALERT and chosen.events[0].id == "1"
    assert job([medium, big_drop]).events[0].id == "2"


def test_ties_go_to_lowest_id():
    assert job([drop("9", 10.0, 8.0), drop("4", 10.0, 8.0)]).events[0].id == "4"


def test_nothing_without_events():
    j = job([])
    assert j.action == NOTHING


def test_daily_cap():
    j = job([drop("1", 10.0, 5.0)], published=[pub("a", "2026-12-08", ids=("7",))])
    assert j.action == NOTHING and "daily cap" in j.reason
    assert job([drop("1", 10.0, 5.0)], published=[pub("a", "2026-12-07", ids=("7",))]).action == NEW_POST


def test_weekly_cap():
    log = [pub(f"p{i}", f"2026-12-0{i}", ids=(str(i + 10),)) for i in (2, 3, 4, 5)]  # 4 in the last 7 days
    j = job([drop("1", 10.0, 5.0)], published=log)
    assert j.action == NOTHING and "weekly cap" in j.reason
    assert job([drop("1", 10.0, 5.0)], published=log[1:]).action == NEW_POST  # 3 posts: fine
    old = [pub(f"p{i}", f"2026-11-0{i}", ids=(str(i + 10),)) for i in (2, 3, 4, 5)]
    assert job([drop("1", 10.0, 5.0)], published=old).action == NEW_POST


def test_no_repeat_within_window():
    log = [pub("old", "2026-11-26")]  # 12 days before 8 Dec: inside the 14-day window
    assert job([drop("1", 10.0, 5.0)], published=log).action == NOTHING
    other = job([drop("1", 10.0, 5.0), drop("2", 10.0, 6.0)], published=log)
    assert other.events[0].id == "2"  # the repeated deal is skipped, the next one is used
    log = [pub("old", "2026-11-24")]  # 14 days before: outside the window
    assert job([drop("1", 10.0, 5.0)], published=log).action == NEW_POST


def test_monday_roundup_needs_two_notable_drops():
    week = [drop("1", 10.0, 5.0), drop("2", 10.0, 7.0), drop("3", 10.0, 9.9)]
    j = job([], today=MONDAY, week_events=week)
    assert j.post_type == ROUNDUP and [e.id for e in j.events] == ["1", "2"]
    assert job([], today=TUESDAY, week_events=week).action == NOTHING  # only on Mondays
    assert job([], today=MONDAY, week_events=week[:1]).action == NOTHING  # one drop is not a round-up
    # a round-up already went out this week
    j = job([], today=MONDAY, week_events=week, published=[pub("r", "2026-12-04", ROUNDUP, ("1", "2"), "weekly_roundup")])
    assert j.action == NOTHING
    # a quiet-week Monday still gets a single alert for today's drop
    assert job([drop("5", 10.0, 5.0)], today=MONDAY, week_events=week[:1]).post_type == PRICE_ALERT


def test_news_and_refresh():
    item = parse_feed((FIXTURES / "news_feed.xml").read_text())[0]
    assert job([], news_items=[item]).post_type == NEWS
    assert job([drop("1", 10.0, 5.0)], news_items=[item]).post_type == PRICE_ALERT  # price news first
    rise = drop("1", 5.0, 9.0)
    rise.type = "price_rise"
    j = job([rise], published=[pub("alert-1", "2026-12-01")])
    assert j.action == REFRESH_PAGE and j.page_slug == "alert-1"
    assert job([rise], published=[pub("alert-1", "2026-11-01")]).action == NOTHING  # alert already expired


# ---- news ------------------------------------------------------------------------------------
def test_parse_feed_and_keywords():
    items = parse_feed((FIXTURES / "news_feed.xml").read_text(), "fixture")
    assert [i.title for i in items] == ["Ofcom sets out new rules on mid-contract price rises",
                                        "Lebara adds a new plan", "Local football results"]  # bad link dropped
    assert items[0].summary == "Providers must show rises in pounds and pence."  # tags removed
    kw = CFG.news_keywords
    assert matches_keywords(items[0], kw) == ["Ofcom"]
    assert matches_keywords(items[1], kw) == ["Lebara"]
    assert matches_keywords(items[2], kw) == []  # "pricerise" is not "price rise"
    assert parse_feed("<not xml") == []


def test_match_items_skips_used_links():
    items = parse_feed((FIXTURES / "news_feed.xml").read_text())
    got = match_items(items, CFG.news_keywords, {"https://example.org/news/lebara-plan/"})
    assert [i.link for i in got] == ["https://example.org/news/price-rises"]


def test_fetch_feeds_survives_a_failing_feed():
    class Resp:
        text = (FIXTURES / "news_feed.xml").read_text()
        def raise_for_status(self): pass

    def get(url, **kw):
        if "bad" in url:
            raise OSError("down")
        return Resp()

    assert len(fetch_feeds(["https://x/bad", "https://x/good"], get=get)) == 3


# ---- writer pieces -----------------------------------------------------------------------------
def test_parse_reply_is_defensive():
    good = '{"title": "T", "description": "D", "body": "B"}'
    assert parse_reply(good).title == "T"
    assert parse_reply(f"```json\n{good}\n```").body == "B"
    assert parse_reply(f"Here you go: {good} Hope that helps").description == "D"
    for bad in ("no json", '{"title": "T"}', '{"title": "", "description": "D", "body": "B"}', "{broken", "[1]"):
        with pytest.raises(DraftError):
            parse_reply(bad)


class FakeResponse:
    def __init__(self, status=200, payload=None):
        self.status_code, self._payload = status, payload

    def json(self):
        return self._payload


def test_anthropic_client_request_shape_and_errors():
    calls = []

    def post(url, **kw):
        calls.append((url, kw))
        return FakeResponse(200, {"content": [{"type": "text", "text": '{"title":"T","description":"D","body":"B"}'}]})

    client = AnthropicClient("secret-key", "some-model", post=post)
    writer = ModelWriter(client, max_calls=1)
    facts = {"post_type": "price_alert", "deals": [{"id": "1"}], "links": {"affiliate": [{"url": "https://aff"}]},
             "fact_refs": [], "date": "2026-12-09", "event": "price_drop"}
    assert writer.write(facts).title == "T"
    url, kw = calls[0]
    assert url == "https://api.anthropic.com/v1/messages"
    assert kw["headers"]["x-api-key"] == "secret-key" and kw["headers"]["anthropic-version"] == "2023-06-01"
    assert kw["json"]["model"] == "some-model" and kw["json"]["messages"][0]["role"] == "user"
    assert "https://aff" not in kw["json"]["messages"][0]["content"]  # links never reach the model
    assert "links" not in model_input(facts) and "fact_refs" not in model_input(facts)
    with pytest.raises(ModelError, match="call limit"):
        writer.write(facts)  # the spend cap
    err = AnthropicClient("k", "m", post=lambda *a, **k: FakeResponse(401, {"error": {"message": "bad key"}}))
    with pytest.raises(ModelError, match="401.*bad key"):
        err.complete("s", "u")
    with pytest.raises(ModelError):
        AnthropicClient("", "m")


# ---- the whole run ---------------------------------------------------------------------------
@pytest.fixture
def workdir(tmp_path):
    data = tmp_path / "data"
    shutil.copytree(SAMPLE_DATA, data)
    content = tmp_path / "content"
    (content / "posts").mkdir(parents=True)
    (content / "guides").mkdir()
    return data, content


def run(data, content, writer=None, today=date(2026, 12, 9), dry_run=False, news=None):
    return run_agent(data_dir=data, content_dir=content, today=today, cfg=CFG, writer=writer or FakeWriter(),
                     price_rises=PRICE_RISES, news_items=news, dry_run=dry_run,
                     content_roots=[content, ROOT / "content"])


def test_price_drop_in_sample_data_gives_a_draft_that_passes_the_checker(workdir):
    data, content = workdir
    result = run(data, content)
    assert result.status == DRAFTED and result.job.post_type == PRICE_ALERT
    assert result.job.events[0].id == "1006" and result.attempts == 1
    # the file on disk passes the real checker, run independently of the agent
    post = content / "posts" / f"{result.slug}.md"
    assert post.exists()
    checker = Checker(data_dir=data, today=date(2026, 12, 9), settings=Settings.load(), price_rises=PRICE_RISES,
                      content_roots=[content])
    assert checker.check_paths([post]) == []
    text = post.read_text()
    assert "type: price_alert" in text and "expires: 2026-12-23" in text and "author: SnapInsight team" in text
    assert 'rel="sponsored nofollow noopener"' in text and "https://example.com/aff/1006" in text
    # the published log was updated, so merging the PR records the post
    log = json.loads((data / "published.json").read_text())
    assert [(e["slug"], e["event"], e["deal_ids"]) for e in log] == [(result.slug, "price_drop", ["1006"])]
    assert result.pr_title().startswith("price_alert: ") and '"price_now_per_month": 18.0' in result.pr_body()
    assert result.branch.startswith("agent/2026-12-09-")


def test_dry_run_writes_nothing(workdir):
    data, content = workdir
    before = (data / "published.json").read_text()
    result = run(data, content, dry_run=True)
    assert result.status == DRAFTED and result.markdown and not result.path
    assert list((content / "posts").iterdir()) == [] and (data / "published.json").read_text() == before


def test_second_run_the_same_day_does_nothing(workdir):
    data, content = workdir
    assert run(data, content).status == DRAFTED
    again = run(data, content)
    assert again.status == "nothing" and "daily cap" in again.reasons[0]


def test_no_events_means_nothing_and_no_files(workdir):
    data, content = workdir
    snap = json.loads((data / "snapshots" / "2026-12-08.json").read_text())
    (data / "snapshots" / "2026-12-09.json").write_text(json.dumps(snap | {"date": "2026-12-09"}))
    result = run(data, content)
    assert result.status == "nothing" and not result.markdown
    assert list((content / "posts").iterdir()) == []
    assert (data / "published.json").read_text().strip() == "[]"


def test_no_snapshot_for_today_means_nothing(workdir):
    data, content = workdir
    assert run(data, content, today=date(2026, 12, 20)).status == "nothing"


def test_wrong_number_is_blocked_twice_and_no_pr(workdir):
    data, content = workdir
    writer = FakeWriter("wrong_number")
    result = run(data, content, writer)
    assert result.status == BLOCKED and result.attempts == 2 and writer.calls == 2
    assert any("99.99" in r for r in result.reasons) and not result.slug and result.to_dict()["pr_title"] == ""
    assert writer.seen_failures[0] == [] and writer.seen_failures[1]  # the retry was given the reasons
    assert list((content / "posts").iterdir()) == [] and (data / "published.json").read_text().strip() == "[]"


def test_wrong_number_fixed_on_retry(workdir):
    data, content = workdir
    writer = FakeWriter("wrong_once")
    result = run(data, content, writer)
    assert result.status == DRAFTED and result.attempts == 2
    assert "99.99" not in result.markdown and "numbers" in writer.seen_failures[1][0]


def test_model_budget_and_errors_block_without_files(workdir):
    data, content = workdir

    class Broken:
        def write(self, facts, failures=None):
            raise ModelError("HTTP 500")

    result = run(data, content, Broken())
    assert result.status == BLOCKED and "HTTP 500" in result.reasons[0]
    assert (data / "published.json").read_text().strip() == "[]"


def test_unparseable_model_reply_retries_once(workdir):
    data, content = workdir
    replies = iter(["not json at all", '{"title": "Cheaper SIM", "description": "A price drop.", '
                    '"body": "The plan now costs £18 a month, down from £22."}'])

    class Client:
        def complete(self, system, user):
            return next(replies)

    result = run(data, content, ModelWriter(Client(), max_calls=2))
    assert result.status == DRAFTED and result.attempts == 2


def test_news_job_produces_a_draft_that_passes_the_checker(workdir):
    data, content = workdir
    snap = json.loads((data / "snapshots" / "2026-12-08.json").read_text())
    (data / "snapshots" / "2026-12-09.json").write_text(json.dumps(snap | {"date": "2026-12-09"}))  # no drop today
    items = parse_feed((FIXTURES / "news_feed.xml").read_text())
    result = run(data, content, news=items)
    assert result.status == DRAFTED and result.post_type == "news"
    text = (content / "posts" / f"{result.slug}.md").read_text()
    assert "source_url: https://example.org/news/price-rises" in text and "](https://example.org/news/price-rises)" in text
    log = json.loads((data / "published.json").read_text())
    assert log[0]["source_url"] == "https://example.org/news/price-rises"
    # the same item is not written up twice
    assert run(data, content, news=items, today=date(2026, 12, 9) ).status == "nothing"


def test_confirmed_total_cost_reaches_the_facts(workdir):
    data, content = workdir
    snap = json.loads((data / "snapshots" / "2026-12-09.json").read_text())
    for d in snap["deals"]:
        if d["id"] == "1003":
            d["price"] = 10.0
        if d["id"] == "1006":
            d["price"] = 22.0
    (data / "snapshots" / "2026-12-09.json").write_text(json.dumps(snap))
    rises = data.parent / "rises.yml"  # made-up test values, never shipped
    rises.write_text("providers:\n  - name: Bluebird\n    yearly_rise_gbp: 1.5\n    applies_month: 4\n"
                     "    rolling_30_day_exempt: true\n    source_url: https://example.com/terms\n"
                     "    checked_on: 2026-12-01\n")
    result = run_agent(data_dir=data, content_dir=content, today=date(2026, 12, 9), cfg=CFG, writer=FakeWriter(),
                       price_rises=rises, dry_run=True, content_roots=[content])
    deal = result.facts["deals"][0]
    assert deal["id"] == "1003" and "total_over_contract" in deal and "extra_paid_for_price_rises" in deal
    assert result.status == DRAFTED


# ---- command line --------------------------------------------------------------------------------
def test_cli_dry_run_sample(capsys):
    before = (ROOT / "data" / "published.json").read_text()
    assert main(["agent", "--dry-run", "--sample"]) == 0
    out = capsys.readouterr().out
    assert "DRY RUN" in out and "Result: drafted" in out and "price_alert" in out and "passes the content checker" in out
    assert (ROOT / "data" / "published.json").read_text() == before
    assert not list((ROOT / "content" / "posts").glob("*price-drop*"))


def test_cli_result_file(tmp_path, capsys):
    out = tmp_path / "result.json"
    assert main(["agent", "--dry-run", "--sample", "--result-out", str(out)]) == 0
    data = json.loads(out.read_text())
    assert data["status"] == "drafted" and data["pr_title"].startswith("price_alert: ") and "```json" in data["pr_body"]


def test_cli_needs_a_key_for_a_real_run(monkeypatch, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert main(["agent", "--dry-run", "--data-dir", str(SAMPLE_DATA)]) == 2


# ---- site ------------------------------------------------------------------------------------------
def test_expired_alert_drops_the_agent_button():
    html = ('<p>Text</p>\n<p class="deal-cta"><a href="https://x" rel="sponsored">See the deal</a></p>\n<p>More</p>')
    assert "See the deal" not in DEAL_CTA_RE.sub("", html) and "More" in DEAL_CTA_RE.sub("", html)
