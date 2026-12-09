from types import SimpleNamespace as NS

from snapinsight.site.table_badges import (CHEAPEST, FASTEST, LOWEST_PER_GB, MOST_DATA_PER_POUND,
                                           broadband_badges, esim_badges, sim_badges, table_badges)

INF = float("inf")


def sim(i, price, gb):
    return NS(id=i, price=price, data_gb=gb)


def esim(i, price, gb, dest="Spain"):
    return NS(id=i, price=price, data_gb=gb, destination=dest,
              price_per_gb=(price / gb if gb and gb != INF else None))


def bb(i, price, mbps):
    return NS(id=i, price=price, download_mbps=mbps)


def test_sim_cheapest_and_most_data_per_pound():
    out = sim_badges([sim("a", 5, 10), sim("b", 10, 100), sim("c", 12, 20)])
    assert out["a"] == [CHEAPEST]  # 2 GB per £
    assert out["b"] == [MOST_DATA_PER_POUND]  # 10 GB per £
    assert "c" not in out


def test_sim_same_row_can_hold_both_badges():
    out = sim_badges([sim("a", 5, 100), sim("b", 10, 20)])
    assert out["a"] == [CHEAPEST, MOST_DATA_PER_POUND]


def test_unlimited_and_unknown_data_are_not_eligible_for_data_per_pound():
    out = sim_badges([sim("u", 1, INF), sim("n", 2, None), sim("z", 3, 0), sim("a", 10, 5), sim("b", 20, 5)])
    assert out["u"] == [CHEAPEST]
    assert MOST_DATA_PER_POUND in out["a"]
    assert "n" not in out and "z" not in out


def test_ties_give_the_badge_to_every_tied_row():
    out = sim_badges([sim("a", 5, 10), sim("b", 5, 10), sim("c", 9, 10)])
    assert CHEAPEST in out["a"] and CHEAPEST in out["b"] and "c" not in out
    assert MOST_DATA_PER_POUND in out["a"] and MOST_DATA_PER_POUND in out["b"]


def test_a_badge_every_row_would_share_is_dropped():
    assert sim_badges([sim("a", 5, 10), sim("b", 5, 10)]) == {}


def test_single_row_gets_no_badges():
    assert sim_badges([sim("a", 5, 10)]) == {}
    assert broadband_badges([bb("a", 20, 100)]) == {}


def test_esim_badges_compare_within_a_destination():
    out = esim_badges([esim("a", 4, 1), esim("b", 10, 10), esim("c", 2, 1, "France"), esim("d", 30, 1, "Italy")])
    assert out["a"] == [CHEAPEST]
    assert out["b"] == [LOWEST_PER_GB]
    assert "c" not in out and "d" not in out  # alone in their destination


def test_esim_unlimited_has_no_price_per_gb():
    out = esim_badges([esim("u", 3, INF), esim("a", 5, 5), esim("b", 9, 5)])
    assert out["u"] == [CHEAPEST]
    assert out["a"] == [LOWEST_PER_GB]


def test_broadband_cheapest_and_fastest():
    out = broadband_badges([bb("a", 20, 70), bb("b", 25, 500), bb("c", 35, 1000)])
    assert out["a"] == [CHEAPEST]
    assert out["c"] == [FASTEST]
    assert "b" not in out


def test_broadband_speed_tie_badges_all_tied():
    out = broadband_badges([bb("a", 20, 900), bb("b", 25, 900), bb("c", 30, 70)])
    assert FASTEST in out["a"] and FASTEST in out["b"]


def test_template_entry_point_accepts_any_iterable():
    out = table_badges("sim", iter([sim("a", 5, 10), sim("b", 6, 10)]))
    assert out["a"] == [CHEAPEST, MOST_DATA_PER_POUND]
