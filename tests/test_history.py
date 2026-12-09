import json
from datetime import date
from pathlib import Path

import pytest

from snapinsight.__main__ import main
from snapinsight.history.diff import (BrokenFeedError, check_feed_sane, diff_snapshots,
                                      PRICE_DROP, PRICE_RISE, NEW_DEAL, REMOVED_DEAL)
from snapinsight.history.stats import build_badges, item_stats
from snapinsight.history.store import (UNLIMITED, Snapshot, list_dates, load_history,
                                       load_snapshot, save_snapshot, snapshot_path)

FIX = Path(__file__).parent / "fixtures"


def deal(i, price, data_gb=10, name=None):
    return {"id": i, "name": name or f"Deal {i}", "merchant": "M", "network": "N", "price": price,
            "upfront": 0.0, "data_gb": data_gb, "contract_months": 12, "url": f"https://example.com/{i}"}


def snap(day, *deals, esims=()):
    return Snapshot(day, list(deals), list(esims))


def types(events):
    return sorted((e.type, e.id) for e in events)


def test_drop_rise_new_removed():
    old = snap("2026-01-01", deal("a", 10), deal("b", 10), deal("c", 10), deal("same", 5))
    new = snap("2026-01-02", deal("a", 8), deal("b", 12), deal("d", 7), deal("same", 5))
    events = diff_snapshots(old, new)
    assert types(events) == [(NEW_DEAL, "d"), (PRICE_DROP, "a"), (PRICE_RISE, "b"), (REMOVED_DEAL, "c")]
    drop = next(e for e in events if e.type == PRICE_DROP)
    assert (drop.old_price, drop.new_price, drop.old_date, drop.new_date) == (10, 8, "2026-01-01", "2026-01-02")
    assert next(e for e in events if e.type == NEW_DEAL).old_price is None
    assert next(e for e in events if e.type == REMOVED_DEAL).new_price is None


def test_esims_use_the_same_diff():
    old = snap("2026-01-01", deal("a", 1), esims=[{"id": "e1", "name": "E", "price": 6.0}])
    new = snap("2026-01-02", deal("a", 1), esims=[{"id": "e1", "name": "E", "price": 5.0}])
    events = diff_snapshots(old, new)
    assert [(e.kind, e.type) for e in events] == [("esims", PRICE_DROP)]


def test_unlimited_round_trip(tmp_path):
    save_snapshot(tmp_path, snap("2026-01-01", deal("u", 15, data_gb=UNLIMITED), deal("f", 5, data_gb=0.5)))
    raw = json.loads(snapshot_path(tmp_path, "2026-01-01").read_text())
    assert {d["id"]: d["data_gb"] for d in raw["deals"]} == {"u": "unlimited", "f": 0.5}
    loaded = load_snapshot(tmp_path, "2026-01-01")
    assert loaded.by_id("deals")["u"]["data_gb"] == UNLIMITED
    assert load_snapshot(tmp_path, "2030-01-01") is None


def test_broken_feed_guard_rules():
    old = snap("2026-01-01", *[deal(str(i), 5) for i in range(10)], esims=[{"id": "e", "name": "E", "price": 1}])
    check_feed_sane(old, snap("2026-01-02", *[deal(str(i), 5) for i in range(5)], esims=[{"id": "e", "name": "E", "price": 1}]))
    with pytest.raises(BrokenFeedError):  # 4 of 10 is under half
        check_feed_sane(old, snap("2026-01-02", *[deal(str(i), 5) for i in range(4)], esims=[{"id": "e", "name": "E", "price": 1}]))
    with pytest.raises(BrokenFeedError):  # eSIMs vanished although SIM deals look fine
        check_feed_sane(old, snap("2026-01-02", *[deal(str(i), 5) for i in range(10)]))
    with pytest.raises(BrokenFeedError):  # empty, even with no history
        check_feed_sane(None, snap("2026-01-02"))
    check_feed_sane(None, snap("2026-01-02", deal("a", 1)))  # first ever snapshot is fine


def _history(prices_by_day: dict[str, float]):
    return [snap(d, deal("a", p)) for d, p in sorted(prices_by_day.items())]


def test_badges_need_14_days_of_history():
    today = date(2026, 3, 1)
    short = _history({"2026-02-20": 10, "2026-02-25": 10, "2026-02-28": 10})  # only 9 days
    assert build_badges([_D("a", 8)], today, short) == {}
    long = _history({"2026-02-01": 10, "2026-02-10": 10, "2026-02-28": 10})  # 28 days
    badges = build_badges([_D("a", 8)], today, long)
    assert badges["a"].lowest_in_90_days
    assert (badges["a"].was_price, badges["a"].was_date) == (10, "2026-02-28")


def test_no_badge_when_price_never_changed_or_is_not_lowest():
    today = date(2026, 3, 1)
    flat = _history({"2026-01-01": 10, "2026-02-28": 10})
    assert build_badges([_D("a", 10)], today, flat) == {}
    was_cheaper = _history({"2026-01-01": 6, "2026-02-01": 10, "2026-02-28": 10})
    assert build_badges([_D("a", 8)], today, was_cheaper)["a"].lowest_in_90_days is False
    assert build_badges([], today, flat) == {}


def test_item_stats_numbers():
    today = date(2026, 3, 1)
    hist = _history({"2026-01-15": 12, "2026-02-01": 10, "2026-02-20": 9, "2026-02-25": 9})
    s = item_stats("a", 9, today, hist)
    assert s.first_seen == "2026-01-15"
    assert s.days_at_current_price == 9  # since 20 Feb
    assert s.lowest_30 == 9 and s.lowest_90 == 9
    assert item_stats("a", 9, today, _history({"2026-01-15": 12})).lowest_30 == 9
    assert item_stats("zzz", 3, today, hist).history_days == 0


class _D:
    def __init__(self, i, price):
        self.id, self.price = i, price


def test_two_snapshot_runs_on_different_sample_files(tmp_path):
    data = tmp_path / "data"
    events_file = tmp_path / "events.json"
    assert main(["snapshot", "--feed", str(FIX / "feed_day1.csv"), "--date", "2026-12-01", "--data-dir", str(data)]) == 0
    day1 = load_snapshot(data, "2026-12-01")
    assert len(day1.deals) == 7 and len(day1.esims) == 5  # handset excluded
    assert day1.by_id("deals")["1002"]["data_gb"] == UNLIMITED

    assert main(["snapshot", "--feed", str(FIX / "feed_day2.csv"), "--date", "2026-12-02",
                 "--data-dir", str(data), "--events-out", str(events_file)]) == 0
    events = json.loads(events_file.read_text())
    got = sorted((e["kind"], e["type"], e["id"]) for e in events)
    assert got == sorted([
        ("deals", "price_drop", "1001"), ("deals", "price_rise", "1003"),
        ("deals", "removed_deal", "1004"), ("deals", "new_deal", "1009"),
        ("esims", "price_drop", "2001"), ("esims", "removed_deal", "2005"),
        ("esims", "new_deal", "2006"),
    ])
    drop = next(e for e in events if e["id"] == "1001")
    assert (drop["old_price"], drop["new_price"], drop["old_date"], drop["new_date"]) == (6.0, 4.5, "2026-12-01", "2026-12-02")
    assert list_dates(data) == ["2026-12-01", "2026-12-02"]
    assert len(load_history(data, "2026-12-02")) == 1


def test_first_run_has_no_events(tmp_path):
    ev = tmp_path / "e.json"
    assert main(["snapshot", "--sample", "--date", "2026-12-01", "--data-dir", str(tmp_path), "--events-out", str(ev)]) == 0
    assert json.loads(ev.read_text()) == []


@pytest.mark.parametrize("bad", ["feed_broken.csv", "feed_empty.csv"])
def test_broken_feed_is_not_saved(tmp_path, bad):
    data = tmp_path / "data"
    main(["snapshot", "--feed", str(FIX / "feed_day1.csv"), "--date", "2026-12-01", "--data-dir", str(data)])
    ev = tmp_path / "e.json"
    code = main(["snapshot", "--feed", str(FIX / bad), "--date", "2026-12-02", "--data-dir", str(data),
                 "--events-out", str(ev)])
    assert code != 0
    assert list_dates(data) == ["2026-12-01"]
    assert not ev.exists()  # no events either


def test_snapshot_without_a_feed_source_fails(tmp_path, monkeypatch):
    monkeypatch.delenv("DEALS_FEED_URL", raising=False)
    assert main(["snapshot", "--data-dir", str(tmp_path)]) == 2


def test_site_shows_badges_only_with_history(tmp_path):
    from snapinsight.config import SiteSettings
    from snapinsight.deals.feed import FeedConfig, parse_feed
    from snapinsight.site.build import SiteBuilder
    root = Path(__file__).resolve().parents[1]
    cfg = FeedConfig.load(root / "config" / "deals.yml")
    deals = parse_feed((FIX / "feed_day1.csv").read_text(), cfg)
    settings = SiteSettings(domain="snapinsight.co.uk", base_url="https://snapinsight.co.uk", contact_email="a@b.c")

    plain = SiteBuilder(tmp_path / "a", settings).build(deals=deals, feed_cfg=cfg)
    assert "Lowest in 90 days" not in (plain / "deals" / "index.html").read_text()

    target = deals[0]  # cheapest: price 3.00 today; make it look like it was £5 a month ago
    history = [snap("2026-01-01", deal(target.id, 5)), snap("2026-02-20", deal(target.id, 5))]
    badges = build_badges(deals, date(2026, 3, 1), history)
    html = (SiteBuilder(tmp_path / "b", settings, badges=badges).build(deals=deals, feed_cfg=cfg)
            / "deals" / "index.html").read_text()
    assert "Lowest in 90 days" in html and "Was £5 on 20 Feb" in html
