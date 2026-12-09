import logging
from datetime import date
from pathlib import Path

from snapinsight.deals.feed import Deal
from snapinsight.__main__ import PRICE_RISES_CONFIG, main
from snapinsight.pricing.true_cost import (CONFIRMED, NOT_CONFIRMED, ROLLING, find_entry,
                                           load_price_rises, total_contract_cost)

FIX = Path(__file__).parent / "fixtures" / "price_rises_test.yml"
TODAY = date(2026, 12, 9)


def deal(months, price=10.0, upfront=0.0, merchant="Testco", network="Testco"):
    return Deal(id="x", name="Plan", merchant=merchant, network=network, price=price, url="https://example.com",
                contract_months=months, upfront=upfront)


def cost(d, start=TODAY):
    rises = load_price_rises(FIX)
    return total_contract_cost(d, start, find_entry(d, rises), TODAY)


def test_shipped_config_has_no_invented_values():
    assert load_price_rises(PRICE_RISES_CONFIG) == {}


def test_incomplete_entry_is_ignored():
    assert "broken" not in load_price_rises(FIX)


def test_24_months_crossing_two_aprils():
    # Dec 2026 start: Aprils 2027 (month 5) and 2028 (month 17). Months 5-16 pay one rise, 17-24 pay two.
    c = cost(deal(24, price=10, upfront=5))
    assert c.status == CONFIRMED and c.rises == 2
    assert c.rise_extra == 1.50 * (12 + 16)
    assert c.total == 5 + 240 + 42


def test_12_months_crossing_one_april():
    c = cost(deal(12))
    assert c.rises == 1
    assert c.rise_extra == 1.50 * 8  # April 2027 is the 5th month: months 5 to 12 are paid at the higher price
    assert c.total == 120 + 12


def test_rise_in_start_month_is_not_counted():
    c = cost(deal(12), start=date(2027, 4, 10))  # April start, next April is after the contract ends
    assert c.rises == 0 and c.total == 120


def test_30_day_plan_exempt():
    c = cost(deal(1, price=8, upfront=1))
    assert c.status == ROLLING and c.exempt is True and c.total == 9
    assert "no in-contract rise" in c.note


def test_30_day_plan_not_exempt_or_unknown_is_labelled_first_month_only():
    d = deal(1, price=8, merchant="Nobody", network="Nobody")
    c = cost(d)
    assert c.status == ROLLING and c.exempt is None and c.total == 8
    assert "First month only" in c.note and "not confirmed" in c.note


def test_provider_with_no_entry():
    c = cost(deal(24, merchant="Nobody", network="Nobody"))
    assert c.status == NOT_CONFIRMED and c.total is None


def test_stale_entry_is_unconfirmed_and_warns(caplog):
    with caplog.at_level(logging.WARNING, logger="snapinsight"):
        c = cost(deal(24, merchant="Oldco", network="Oldco"))
    assert c.status == NOT_CONFIRMED and c.total is None
    assert "last checked on 2026-01-01" in caplog.text


def test_entry_exactly_120_days_old_is_still_fresh():
    rises = load_price_rises(FIX)
    e = rises["testco"]
    assert not e.is_stale(date(2027, 3, 31))
    assert e.is_stale(date(2027, 4, 1))


def test_site_build_shows_column_and_calculator(tmp_path):
    out = tmp_path / "site"
    assert main(["build-site", "--sample", "--out", str(out), "--data-dir", str(tmp_path / "nodata")]) == 0
    deals = (out / "deals" / "index.html").read_text()
    assert "Total over contract" in deals and "Price rise not confirmed" in deals
    assert "/tools/true-cost/" in deals
    tool = (out / "tools" / "true-cost" / "index.html").read_text()
    for label in ("Monthly price", "Contract length in months", "Yearly price rise", "Month the rise applies", "Month you start"):
        assert label in tool
    assert "<noscript>" in tool
    assert "tools/true-cost/" in (out / "sitemap.xml").read_text()
    assert "price-rises" in (out / "how-we-check-prices" / "index.html").read_text()
