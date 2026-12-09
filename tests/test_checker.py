"""Content checker: one passing and one failing fixture per rule, plus unit tests for the helpers."""

import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from snapinsight.__main__ import main
from snapinsight.content.checker import Checker, Settings, find_quotes
from snapinsight.content.facts import build_factset, find_numbers, load_fact_records, unsupported_numbers
from snapinsight.pricing.true_cost import load_price_rises

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"
POSTS = FIX / "content" / "posts"
DATA = FIX / "data"
TODAY = date(2026, 12, 9)


def run(name, data_dir=DATA, **kw):
    checker = Checker(data_dir=data_dir, today=TODAY, settings=Settings.load(), content_roots=[ROOT / "content"], **kw)
    path = POSTS / f"{name}.md"
    return checker.check_paths([path])


def rules(name, **kw):
    return {f.rule for f in run(name, **kw)}


@pytest.mark.parametrize("name", ["facts-pass", "links-pass", "claims-pass", "expires-pass", "news-pass"])
def test_passing_fixtures(name):
    assert run(name) == []


@pytest.mark.parametrize("name,rule", [
    ("facts-fail", "numbers"), ("facts-missing", "facts"), ("facts-unknown-deal", "facts"),
    ("facts-no-snapshot", "facts"), ("links-fail", "links"), ("claims-fail", "claims"),
    ("expires-fail", "expires"), ("news-fail", "news-quote"), ("news-no-source", "news-source"),
    ("news-long-quote", "news-quote"),
])
def test_failing_fixtures(name, rule):
    assert rule in rules(name)


def test_failure_lines_name_the_file_rule_and_reason():
    line = str(run("facts-fail")[0])
    assert line.startswith(str(POSTS / "facts-fail.md") + ": numbers: ")
    assert "£13" in line


def test_links_fail_reports_each_bad_link():
    reasons = " ".join(f.reason for f in run("links-fail"))
    assert "spam.example.net" in reasons and "/guides/nope/" in reasons and "aff/9999" in reasons


def test_claims_fail_lists_each_phrase_and_whole_words_only():
    reasons = " ".join(f.reason for f in run("claims-fail"))
    assert "cheapest in the uk" in reasons and "guaranteed" in reasons and "always" in reasons


def test_news_missing_link_to_source_is_reported():
    assert any("link to the source" in f.reason for f in run("news-fail"))


# ---- numbers --------------------------------------------------------------------------------
def test_find_numbers_ignores_dates_years_ordinals_and_counts():
    body = "On 9 December 2026 our 3 picks came 1st. {{ cheapest(network='X') }}"
    assert find_numbers(body) == []


def test_find_numbers_reads_each_unit():
    found = {(k, round(v, 3)) for k, _, v in find_numbers(
        "£1,200 and £12.50, 500MB, 2TB, 24 months, a 12-month plan, 30-day, 900 Mbps, 1.2Gbps")}
    assert found == {("money", 1200.0), ("money", 12.5), ("data", 0.5), ("data", 2000.0), ("months", 24.0),
                     ("months", 12.0), ("days", 30.0), ("speed", 900.0), ("speed", 1200.0)}


def test_money_formatting_compares_numerically():
    recs, _ = load_fact_records([{"deal": "1003", "snapshot": "2026-12-08"}], DATA)
    fs = build_factset(recs, {}, TODAY)
    assert unsupported_numbers("£12.5, £12.50 and £12.500 and 100gb", fs) == []
    assert unsupported_numbers("£12.51", fs) == ["'£12.51'"]


def test_derivations_price_times_months_and_savings():
    recs, _ = load_fact_records([{"deal": "1003", "snapshot": "2026-12-08"},
                                 {"deal": "1004", "snapshot": "2026-12-08"}], DATA)
    fs = build_factset(recs, {}, TODAY)
    assert {300.0, 150.0, 7.5, 12.5, 5.0}.issubset(fs.money)  # 12.50 x 24, x 12, saving, prices


def test_total_contract_cost_with_confirmed_rise_is_allowed(tmp_path):
    rises = tmp_path / "rises.yml"
    rises.write_text("providers:\n  - name: Bluebird\n    yearly_rise_gbp: 1.50\n    applies_month: 4\n"
                     "    rolling_30_day_exempt: true\n    source_url: https://example.com/t\n    checked_on: 2026-12-01\n")
    recs, _ = load_fact_records([{"deal": "1003", "snapshot": "2026-12-08"}], DATA)
    # Start Dec 2026, 24 months: rise 1 in Apr 2027 (20 months at or after it), rise 2 in Apr 2028 (8 months).
    fs = build_factset(recs, load_price_rises(rises), TODAY)
    extra = 1.5 * (20 + 8)
    assert round(300 + extra, 2) in fs.money and round(extra, 2) in fs.money and 1.5 in fs.money
    # Without a confirmed rise the total including a rise is not allowed.
    plain = build_factset(recs, {}, TODAY)
    assert round(300 + extra, 2) not in plain.money


# ---- housekeeping with a published log ----------------------------------------------------------
def data_with_log(tmp_path, entries):
    shutil.copytree(DATA, tmp_path / "data")
    (tmp_path / "data" / "published.json").write_text(json.dumps(entries))
    return tmp_path / "data"


def entry(**kw):
    base = {"slug": "other", "title": "Other", "type": "price_alert", "published": "2026-12-01",
            "deal_ids": ["1003"], "event": "price_drop"}
    return base | kw


def test_duplicate_slug_and_title_fail(tmp_path):
    d = data_with_log(tmp_path, [entry(slug="fixture-claims-pass"), entry(title="Fixture claims-pass", slug="x")])
    reasons = [f.reason for f in run("claims-pass", data_dir=d) if f.rule == "duplicate"]
    assert any("slug" in r for r in reasons) and any("title" in r for r in reasons)


def test_already_published_page_passes_when_rechecked(tmp_path):
    d = data_with_log(tmp_path, [entry(slug="fixture-claims-pass", title="Fixture claims-pass", published="2026-12-08")])
    assert run("claims-pass", data_dir=d) == []


def test_repeat_event_within_window_fails_and_outside_passes(tmp_path):
    inside = data_with_log(tmp_path / "a", [entry(published="2026-12-01")])  # 7 days earlier
    assert "repeat" in rules("expires-pass", data_dir=inside)
    outside = data_with_log(tmp_path / "b", [entry(published="2026-11-24")])  # 14 days earlier
    assert "repeat" not in rules("expires-pass", data_dir=outside)
    other_event = data_with_log(tmp_path / "c", [entry(event="price_rise")])
    assert "repeat" not in rules("expires-pass", data_dir=other_event)
    other_deal = data_with_log(tmp_path / "d", [entry(deal_ids=["1005"])])
    assert "repeat" not in rules("expires-pass", data_dir=other_deal)


def test_repeat_between_two_new_files_in_one_run():
    checker = Checker(data_dir=DATA, today=TODAY, settings=Settings.load())
    out = checker.check_paths([POSTS / "expires-pass.md", POSTS / "expires-pass.md"])  # same file twice is deduped
    assert out == []


def test_price_alert_needs_event(tmp_path):
    text = (POSTS / "expires-pass.md").read_text().replace("event: price_drop\n", "").replace("fixture-expires-pass", "no-event")
    f = tmp_path / "posts" / "no-event.md"
    f.parent.mkdir()
    f.write_text(text)
    assert "event" in {x.rule for x in Checker(data_dir=DATA, today=TODAY, settings=Settings.load()).check_paths([f])}


def test_internal_links_against_a_built_site(tmp_path):
    (tmp_path / "site" / "guides" / "real").mkdir(parents=True)
    (tmp_path / "site" / "guides" / "real" / "index.html").write_text("x")
    f = tmp_path / "posts" / "p.md"
    f.parent.mkdir()
    f.write_text("---\ntitle: P\nslug: p\ndescription: d\ntype: guide\npublished: 2026-12-08\n---\n"
                 "[ok](/guides/real/) [bad](/guides/gone/)\n")
    out = Checker(data_dir=DATA, today=TODAY, settings=Settings.load(), site_dir=tmp_path / "site").check_paths([f])
    assert [x.reason.split(":")[0] for x in out if x.rule == "links"] == ["/guides/gone/"]


def test_readme_files_are_ignored(tmp_path):
    (tmp_path / "README.md").write_text("no front matter")
    assert Checker(data_dir=DATA, today=TODAY, settings=Settings.load()).check_paths([tmp_path]) == []


def test_find_quotes():
    assert len(find_quotes('He said “a b” and "c d".\n\n> block\n> more')) == 3


# ---- the real thing ---------------------------------------------------------------------------
def test_sample_content_passes():
    checker = Checker(data_dir=DATA, today=TODAY, settings=Settings.load(),
                      content_roots=[ROOT / "content", ROOT / "sample" / "content"])
    assert checker.check_paths([ROOT / "sample" / "content"]) == []


def test_real_content_passes():
    assert main(["check-content"]) == 0


def test_cli_exits_non_zero_and_prints_lines(capsys):
    code = main(["check-content", str(POSTS / "facts-fail.md"), "--data-dir", str(DATA), "--today", "2026-12-09"])
    assert code == 1
    assert "facts-fail.md: numbers:" in capsys.readouterr().out


def test_article_template_still_includes_the_disclosure():
    assert Checker(data_dir=DATA, today=TODAY, settings=Settings.load()).check_template() == []
