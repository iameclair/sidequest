"""Phase 6 tests: the auto-publish hard rule, kill switch, deal-expiry update, daily summary.

No network, no model. The writer used here fails the test if it is ever called."""

import json
import logging
import shutil
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
import yaml

from snapinsight.__main__ import ROOT, main
from snapinsight.agent.autopublish import (AUTO_PUBLISH_ALLOWED, ExpiryError, agent_paused, expire_deal_post,
                                           is_auto_publish_eligible)
from snapinsight.agent.config import AgentConfig
from snapinsight.agent.editor import NEWS, PRICE_ALERT
from snapinsight.agent.pipeline import BLOCKED, DRAFTED, PAUSED, REFRESH, REFRESHED, run_agent
from snapinsight.agent.summary import render_summary
from snapinsight.agent.writer import FakeWriter
from snapinsight.content.checker import Checker, Settings
from snapinsight.content.loader import load_content

SAMPLE_DATA = ROOT / "sample" / "data"
PRICE_RISES = ROOT / "config" / "price_rises.yml"
CFG = AgentConfig.load()


def cfg_with(**switches) -> AgentConfig:
    return replace(CFG, auto_publish=dict(switches))


class ExplodingWriter:
    def write(self, *a, **k):
        raise AssertionError("the writer must not be called")


# ---- the hard rule ------------------------------------------------------------------------------
def test_shipped_config_has_every_switch_off():
    assert CFG.auto_publish and not any(CFG.auto_publish.values())
    assert yaml.safe_load((ROOT / "config" / "agent.yml").read_text())["auto_publish"]["deal_expiry"] is False


def test_only_price_alert_and_deal_expiry_are_ever_allowed():
    assert AUTO_PUBLISH_ALLOWED == {"price_alert", "deal_expiry"}


def test_switched_off_means_not_eligible_even_for_allowed_types():
    assert not is_auto_publish_eligible("price_alert", CFG)
    assert not is_auto_publish_eligible("deal_expiry", cfg_with())  # missing key = off


def test_switched_on_allowed_types_are_eligible():
    cfg = cfg_with(price_alert=True, deal_expiry=True)
    assert is_auto_publish_eligible("price_alert", cfg) and is_auto_publish_eligible("deal_expiry", cfg)
    assert not is_auto_publish_eligible("price_alert", cfg_with(deal_expiry=True))


@pytest.mark.parametrize("post_type", ["review", "comparison", "news", "guide", "roundup", "something_new", "", None])
def test_other_types_never_eligible_even_when_config_says_true(post_type, caplog):
    cfg = cfg_with(**{str(post_type): True})
    with caplog.at_level(logging.WARNING, logger="snapinsight"):
        assert not is_auto_publish_eligible(post_type, cfg)
    if post_type:
        assert "can never be auto-published" in caplog.text and post_type in caplog.text


def test_no_warning_when_a_disallowed_type_is_off(caplog):
    with caplog.at_level(logging.WARNING, logger="snapinsight"):
        assert not is_auto_publish_eligible("review", cfg_with(review=False))
    assert caplog.text == ""


# ---- the whole run: a drafted alert and its auto_publish flag --------------------------------------
@pytest.fixture
def workdir(tmp_path):
    data = tmp_path / "data"
    shutil.copytree(SAMPLE_DATA, data)
    content = tmp_path / "content"
    (content / "posts").mkdir(parents=True)
    (content / "guides").mkdir()
    return data, content


def run(data, content, today=date(2026, 12, 9), cfg=CFG, writer=None, dry_run=False):
    return run_agent(data_dir=data, content_dir=content, today=today, cfg=cfg, writer=writer or FakeWriter(),
                     price_rises=PRICE_RISES, dry_run=dry_run, content_roots=[content, ROOT / "content"])


def test_drafted_alert_is_auto_publish_only_when_switched_on(workdir):
    data, content = workdir
    result = run(data, content, dry_run=True)
    assert result.status == DRAFTED and result.auto_publish is False
    assert result.to_dict()["auto_publish"] is False and "Auto-publish is off" in result.pr_body()
    on = run(data, content, cfg=cfg_with(price_alert=True), dry_run=True)
    assert on.auto_publish is True and on.to_dict()["auto_publish"] is True and "Auto-publish is ON" in on.pr_body()


def test_news_is_never_auto_publish_even_if_config_says_true():
    assert not is_auto_publish_eligible(NEWS, cfg_with(news=True))


# ---- kill switch ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("value,expected", [("true", True), ("TRUE", True), (" 1 ", True), ("yes", True),
                                            ("false", False), ("", False), ("no", False)])
def test_agent_paused_reads_the_variable(value, expected):
    assert agent_paused({"AGENT_PAUSED": value}) is expected
    assert agent_paused({}) is False


def test_pause_stops_the_pipeline_before_anything_runs(workdir, monkeypatch):
    data, content = workdir
    monkeypatch.setenv("AGENT_PAUSED", "true")
    before = (data / "published.json").read_text()
    result = run(data, content, writer=ExplodingWriter())
    assert result.status == PAUSED and not result.has_pr and not result.markdown
    assert list((content / "posts").iterdir()) == [] and (data / "published.json").read_text() == before


def test_pause_stops_the_command_line_and_writes_a_result(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AGENT_PAUSED", "true")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)  # even the missing-key error comes second
    out = tmp_path / "r.json"
    assert main(["agent", "--sample", "--result-out", str(out)]) == 0
    assert json.loads(out.read_text())["status"] == "paused"
    assert "paused" in capsys.readouterr().out


def test_without_the_variable_the_command_line_still_runs(monkeypatch, capsys):
    monkeypatch.delenv("AGENT_PAUSED", raising=False)
    assert main(["agent", "--dry-run", "--sample"]) == 0
    assert "Result: drafted" in capsys.readouterr().out


# ---- deal-expiry update --------------------------------------------------------------------------------
ALERT = """---
title: Example alert
slug: example-alert
description: A test alert.
type: price_alert
event: price_drop
published: 2026-12-09
updated: 2026-12-09
expires: 2026-12-23
author: SnapInsight team
facts:
  - {deal: "1006", snapshot: "2026-12-09"}
---
Body line one.

Body line two with 12-23 inside.
"""


def test_expire_deal_post_changes_only_expires_and_updated():
    new = expire_deal_post(ALERT, date(2026, 12, 12))
    assert "expires: 2026-12-11\n" in new and "updated: 2026-12-12\n" in new
    assert "published: 2026-12-09\n" in new and "expires: 2026-12-23" not in new
    old_lines, new_lines = ALERT.splitlines(), new.splitlines()
    assert len(old_lines) == len(new_lines)
    assert [i for i, (a, b) in enumerate(zip(old_lines, new_lines)) if a != b] == [7, 8]
    assert new.endswith("Body line two with 12-23 inside.\n")


def test_expire_deal_post_adds_a_missing_updated_line_and_refuses_other_types():
    no_updated = ALERT.replace("updated: 2026-12-09\n", "")
    assert "updated: 2026-12-12" in expire_deal_post(no_updated, date(2026, 12, 12))
    with pytest.raises(ExpiryError):
        expire_deal_post(ALERT.replace("type: price_alert", "type: guide"), date(2026, 12, 12))
    with pytest.raises(ExpiryError):
        expire_deal_post("no front matter", date(2026, 12, 12))


@pytest.fixture
def alerted(workdir):
    """A published price alert for deal 1006 (drafted on 9 Dec), then a 10 Dec snapshot where 1006 costs more."""
    data, content = workdir
    drafted = run(data, content)
    assert drafted.status == DRAFTED
    snap = json.loads((data / "snapshots" / "2026-12-09.json").read_text())
    for d in snap["deals"]:
        if d["id"] == "1006":
            d["price"] = round(d["price"] + 3, 2)
    (data / "snapshots" / "2026-12-10.json").write_text(json.dumps(snap | {"date": "2026-12-10"}))
    return data, content, drafted.slug


def test_a_price_rise_expires_the_alert_and_the_result_passes_the_checker(alerted):
    data, content, slug = alerted
    today = date(2026, 12, 10)
    result = run(data, content, today=today, writer=ExplodingWriter(), cfg=cfg_with(deal_expiry=True))
    assert result.status == REFRESHED and result.post_type == "deal_expiry" and result.slug == slug
    assert result.auto_publish is True and result.branch == f"agent/2026-12-10-expire-{slug}"
    assert result.pr_title().startswith("deal_expiry: ") and result.pr_title().endswith("has ended")
    assert "no AI" in result.pr_body() and "Auto-publish is ON" in result.pr_body()

    path = content / "posts" / f"{slug}.md"
    text = path.read_text()
    assert "expires: 2026-12-09\n" in text and "updated: 2026-12-10\n" in text and "published: 2026-12-09\n" in text
    # the real checker, run independently, is happy with the file on disk
    checker = Checker(data_dir=data, today=today, settings=Settings.load(), price_rises=PRICE_RISES,
                      content_roots=[content, ROOT / "content"])
    assert checker.check_paths([path]) == []
    # expires is the last day the deal was live, so today's build already shows it as ended
    page = load_content(content).posts[0]
    assert page.expires == date(2026, 12, 9) and page.updated == today and page.is_expired(today)
    # the log marks it, so the editor does not pick the same page again, and the post is not logged twice
    log = json.loads((data / "published.json").read_text())
    assert len(log) == 1 and log[0]["expired"] == "2026-12-10"
    again = run(data, content, today=today, writer=ExplodingWriter())
    assert again.status != REFRESHED


def test_expiry_is_off_by_default_and_a_dry_run_writes_nothing(alerted):
    data, content, slug = alerted
    path = content / "posts" / f"{slug}.md"
    before, log = path.read_text(), (data / "published.json").read_text()
    result = run(data, content, today=date(2026, 12, 10), writer=ExplodingWriter(), dry_run=True)
    assert result.status == REFRESHED and result.auto_publish is False and "Auto-publish is off" in result.pr_body()
    assert path.read_text() == before and (data / "published.json").read_text() == log
    # a price_alert switch does not turn on deal_expiry
    assert run(data, content, today=date(2026, 12, 10), cfg=cfg_with(price_alert=True), dry_run=True).auto_publish is False


def test_expiry_for_a_post_that_is_not_on_this_branch_is_skipped(alerted):
    data, content, slug = alerted
    (content / "posts" / f"{slug}.md").unlink()
    result = run(data, content, today=date(2026, 12, 10), writer=ExplodingWriter())
    assert result.status == REFRESH and not result.has_pr and "not merged" in result.reasons[0]


def test_expiry_the_checker_blocks_opens_no_pr(alerted):
    data, content, slug = alerted
    path = content / "posts" / f"{slug}.md"
    path.write_text(path.read_text().replace("facts:", "facts-gone:", 1))  # the post loses its cited facts
    result = run(data, content, today=date(2026, 12, 10), writer=ExplodingWriter())
    assert result.status == BLOCKED and not result.has_pr and result.slug == ""
    assert "facts-gone" in path.read_text() and "expires: 2026-12-10" not in path.read_text()


def test_cli_writes_the_expiry_result(alerted, tmp_path, monkeypatch, capsys):
    data, content, slug = alerted
    monkeypatch.delenv("AGENT_PAUSED", raising=False)
    out = tmp_path / "r.json"
    assert main(["agent", "--fake-writer", "--no-news", "--today", "2026-12-10", "--data-dir", str(data),
                 "--content-dir", str(content), "--result-out", str(out)]) == 0
    r = json.loads(out.read_text())
    assert r["status"] == "refreshed" and r["post_type"] == "deal_expiry" and r["auto_publish"] is False
    assert r["branch"].startswith("agent/2026-12-10-expire-") and r["pr_title"]


# ---- the daily summary -----------------------------------------------------------------------------------
def test_summary_nothing():
    text = render_summary({"status": "nothing", "job": {"reason": "no notable price change, news or calendar trigger today"}})
    assert "Nothing to do today" in text and "no notable price change" in text


def test_summary_skipped_by_a_cap():
    text = render_summary({"status": "nothing", "job": {"reason": "daily cap reached (1 of 1 posts today)", "capped": True}})
    assert "Skipped" in text and "cap" in text and "Nothing to do" not in text


def test_summary_paused():
    for text in (render_summary(None, paused=True), render_summary({"status": "paused"})):
        assert "Paused" in text and "AGENT_PAUSED" in text


def test_summary_published_when_merged():
    r = {"status": "drafted", "post_type": "price_alert", "title": "Pebble drops", "branch": "agent/x",
         "auto_publish": True, "job": {"reason": "most notable drop"}}
    text = render_summary(r, merge_outcome="merged")
    assert "Published" in text and "Pebble drops" in text and "merged automatically" in text


def test_summary_waiting_for_review_when_not_auto_or_merge_failed():
    r = {"status": "drafted", "post_type": "price_alert", "title": "Pebble drops", "branch": "agent/x",
         "auto_publish": False, "job": {"reason": "drop"}}
    assert "Waiting for review" in render_summary(r) and "auto-publish is off" in render_summary(r)
    failed = render_summary(r | {"auto_publish": True}, merge_outcome="failed")
    assert "Waiting for review" in failed and "failed" in failed and "Published" not in failed


def test_summary_refreshed():
    r = {"status": "refreshed", "post_type": "deal_expiry", "title": "Old alert", "branch": "agent/y",
         "auto_publish": True, "job": {"reason": "the deal has gone up"}}
    text = render_summary(r, merge_outcome="merged")
    assert "Refreshed" in text and "Deal-expiry update" in text
    assert "Waiting for review" in render_summary(r | {"auto_publish": False})


def test_summary_blocked_lists_the_checker_reasons():
    r = {"status": "blocked", "job": {"reason": "most notable drop"},
         "reasons": ["the checker blocked the draft 2 time(s)", "attempt 2: numbers: £9.99 is not in the cited facts"]}
    text = render_summary(r)
    assert "Blocked" in text and "£9.99 is not in the cited facts" in text and "no pull request" in text


def test_summary_refresh_not_possible_and_unfinished_run():
    r = {"status": "refresh", "job": {"reason": "x"}, "reasons": ["alert-1 (the post is not in content/posts yet)"]}
    text = render_summary(r)
    assert "Skipped" in text and "not in content/posts" in text
    assert "did not finish" in render_summary(None)


def test_summary_command_prints_markdown(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("AGENT_PAUSED", raising=False)
    result = tmp_path / "r.json"
    assert main(["agent", "--dry-run", "--sample", "--result-out", str(result)]) == 0
    capsys.readouterr()
    assert main(["agent-summary", "--result", str(result), "--merge-outcome", ""]) == 0
    assert "Waiting for review" in capsys.readouterr().out
    monkeypatch.setenv("AGENT_PAUSED", "true")
    assert main(["agent-summary", "--result", str(result)]) == 0
    assert "Paused" in capsys.readouterr().out


def test_expiry_never_goes_before_published():
    from datetime import date as _d
    from snapinsight.agent.autopublish import expire_deal_post
    post = ("---\ntitle: T\nslug: t\ndescription: d\ntype: price_alert\nevent: price_drop\n"
            "published: 2026-12-10\nexpires: 2026-12-24\n---\nBody.\n")
    new = expire_deal_post(post, _d(2026, 12, 10))
    assert "expires: 2026-12-10\n" in new and "updated: 2026-12-10\n" in new
