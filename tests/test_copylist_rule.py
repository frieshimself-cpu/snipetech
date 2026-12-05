"""The list rule: who is listed on a day, from the window's choice rows (synthetic days, values worked by hand)."""

from datetime import date, timedelta

import pyarrow as pa
import pytest

from snipetech.copylist.rule import RULES, Listed, Rule, choice_rows, choose
from snipetech.copylist.traders import group_traders

DAY = date(2026, 11, 20)
SIZES = ("02", "1", "2")
F32 = pa.float32()


def table(rows) -> pa.Table:
    """A day's table from dicts; unnamed columns get defaults (a non-launch C1 row, no race, nets null)."""
    d = {
        "wallet": pa.string(),
        "mint": pa.string(),
        "slot": pa.int64(),
        "ts": pa.float64(),
        "landing": pa.string(),
        "between": pa.int64(),
        "launch": pa.bool_(),
        "race_gap0": pa.bool_(),
    }
    cols = {
        k: [r.get(k, v) for r in rows]
        for k, v in {
            "wallet": "w",
            "mint": "m",
            "slot": 100,
            "ts": 0.0,
            "landing": "C1",
            "between": 0,
            "launch": False,
            "race_gap0": False,
        }.items()
    }
    out = {k: pa.array(cols[k], t) for k, t in d.items()}
    for s in SIZES:
        for tag in (s, s + "m"):
            out[f"net{tag}"] = pa.array([r.get(f"net{tag}") for r in rows], F32)
    return pa.table(out)


def c1(wallet, net1, mint="m", slot=100, **kw):
    return {"wallet": wallet, "mint": mint, "slot": slot, "net1": net1, "net1m": net1, **kw}


def days_of(**by_offset):
    """days {day - offset: table}; offsets are named d1 (the day before), d2 ..."""
    return {DAY - timedelta(days=int(k[1:])): v for k, v in by_offset.items()}


def test_rule_parse_and_named_rules():
    assert Rule.parse("7:20:0.10") == Rule(7, 20, 0.10)
    assert RULES == {"7d10": Rule(7, 20, 0.10), "14d10": Rule(14, 20, 0.10), "7d05": Rule(7, 20, 0.05)}
    for bad in ("7:20", "7:20:x", "a:20:0.1", "7:20:0.1:1", ""):
        with pytest.raises(ValueError):
            Rule.parse(bad)


def test_window_uses_days_before_only():
    rule = Rule(2, 1, 0.0)
    days = {
        DAY - timedelta(days=3): table([c1("A", 1.0)]),  # before the window
        DAY - timedelta(days=2): table([c1("B", 1.0)]),  # the window's first day
        DAY: table([c1("C", 1.0)]),  # the day itself: not used
        DAY + timedelta(days=1): table([c1("D", 1.0)]),  # later: not used
    }
    assert choose(days, DAY, rule) == [Listed("B", 1, 1.0)]


def test_nmin_and_mmin():
    rule = Rule(7, 3, 0.125)
    rows = (
        [c1("Q", v) for v in (1.0, 0.5, 0.5)]  # sum 2.0, mean 0.667
        + [c1("X", 0.25) for _ in range(3)]  # sum 0.75, mean 0.25
        + [c1("V", v) for v in (0.5, 0.5, -0.25)]  # sum 0.75, mean 0.25: ties X, V sorts after
        + [c1("Y", 0.5), c1("Y", 0.5)]  # two copies: under nmin
        + [c1("Z", 0.125) for _ in range(3)]  # mean exactly mmin: not above it
        + [c1("N", -0.5) for _ in range(3)]  # mean below mmin
    )
    got = choose({DAY - timedelta(days=1): table(rows)}, DAY, rule)
    assert got == [Listed("Q", 3, 2.0 / 3), Listed("V", 3, 0.25), Listed("X", 3, 0.25)]
    assert all(type(g.wallet) is str and type(g.copies) is int and type(g.mean) is float for g in got)


def test_window_sums_over_days():
    rule = Rule(7, 4, 0.0)
    days = days_of(d1=table([c1("A", 1.0), c1("A", 1.0)]), d3=table([c1("A", 1.0), c1("A", -0.25)]))
    assert choose(days, DAY, rule) == [Listed("A", 4, 0.6875)]


def test_launch_copy_valued_at_a1():
    t = table(
        [
            # a launch C1 copy: its own net is poor, its A1 row's is the value
            c1("A", -1.0, slot=50, launch=True, between=7, net1m=-1.0),
            {
                "wallet": "A",
                "mint": "m",
                "slot": 50,
                "landing": "A1",
                "between": 3,
                "race_gap0": True,
                "net1": 0.5,
                "net1m": 0.25,
                "net02": 0.125,
                "net2": 2.0,
            },
            # the A1 row of a key is the first of it
            {"wallet": "A", "mint": "m", "slot": 50, "landing": "A1", "between": 9, "net1": 9.0},
            # an A1 row of a coin that is not a launch copy is never used
            {"wallet": "B", "mint": "m", "slot": 60, "landing": "A1", "net1": 5.0},
            c1("B", 0.5, slot=60),
        ]
    )
    rows = choice_rows(t)
    assert rows["wallet"].to_pylist() == ["A", "B"]
    assert rows["landing"].to_pylist() == ["C1", "C1"]
    assert rows["launch"].to_pylist() == [True, False]
    assert rows["net1"].to_pylist() == [0.5, 0.5]
    assert rows["net1m"].to_pylist() == [0.25, 0.5]
    assert rows["net02"].to_pylist() == [0.125, None]
    assert rows["net2"].to_pylist() == [2.0, None]
    assert rows["between"].to_pylist() == [3, 0]
    assert rows["race_gap0"].to_pylist() == [True, False]
    assert choose({DAY - timedelta(days=1): t}, DAY, Rule(1, 1, 0.0)) == [Listed("A", 1, 0.5), Listed("B", 1, 0.5)]


def test_launch_copy_without_a1_is_dropped():
    t = table([c1("A", 1.0, slot=50, launch=True), c1("A", 0.5, slot=60), c1("A", 0.5, slot=50, mint="n")])
    # an A1 row of the same wallet and slot but another coin does not serve the launch copy
    t = pa.concat_tables([t, table([{"wallet": "A", "mint": "o", "slot": 50, "landing": "A1", "net1": 9.0}])])
    rows = choice_rows(t)
    assert rows["slot"].to_pylist() == [60, 50]
    assert rows["mint"].to_pylist() == ["m", "n"]


def test_null_strict_net1_is_dropped_and_order_kept():
    t = table([c1("B", 0.5, slot=3), c1("A", None, slot=2, net1m=0.5), c1("A", 0.25, slot=1)])
    rows = choice_rows(t)
    assert rows["slot"].to_pylist() == [3, 1]
    assert choose({DAY - timedelta(days=1): t}, DAY, Rule(1, 1, 0.0)) == [Listed("B", 1, 0.5), Listed("A", 1, 0.25)]


def test_empty_window_lists_nobody():
    days = {DAY: table([c1("A", 1.0)]), DAY - timedelta(days=9): table([c1("A", 1.0)])}
    assert choose(days, DAY, Rule(7, 1, 0.0)) == []
    assert choose({}, DAY, Rule(7, 1, 0.0)) == []
    assert choose({DAY - timedelta(days=1): table([])}, DAY, Rule(7, 1, 0.0)) == []


def test_traders_group_same_slot_wallets():
    rows = []
    for i in range(10):  # a and b buy the same ten coins in the same slots
        rows += [c1("a", 1.0, mint=f"m{i}", slot=100 + i), c1("b", 1.0, mint=f"m{i}", slot=100 + i)]
    for i in range(3):  # c shares three of them: under the minimum of 10
        rows.append(c1("c", 1.0, mint=f"m{i}", slot=100 + i))
    for i in range(10):  # d buys the same coins as a, one slot later: shares nothing
        rows.append(c1("d", 1.0, mint=f"m{i}", slot=101 + i))
    got = group_traders(table(rows))
    assert got == {"a": "a", "b": "a", "c": "c", "d": "d"}


def test_traders_half_of_the_smaller_and_chains():
    rows = []
    for i in range(10):  # p and r share 10 coins but own 40 each: 10 < half of 40, two traders
        rows += [c1("p", 1.0, mint=f"x{i}", slot=7), c1("r", 1.0, mint=f"x{i}", slot=7)]
    for i in range(30):
        rows += [c1("p", 1.0, mint=f"y{i}", slot=7), c1("r", 1.0, mint=f"z{i}", slot=7)]
    for i in range(10):  # h and i share all 10 of their coins
        rows += [c1("i", 1.0, mint=f"q{i}", slot=9), c1("h", 1.0, mint=f"q{i}", slot=9)]
    for i in range(10, 20):  # j and k share 10 coins; j also buys h's ten: j has 20 coins, k 10
        rows += [c1("j", 1.0, mint=f"q{i}", slot=9), c1("k", 1.0, mint=f"q{i}", slot=9)]
    for i in range(10):
        rows.append(c1("j", 1.0, mint=f"q{i}", slot=9))
    got = group_traders(table(rows))
    assert got["p"] == "p" and got["r"] == "r"
    assert got["h"] == got["i"] == got["j"] == got["k"] == "h"


def test_traders_lone_wallet_maps_to_itself():
    got = group_traders(table([c1("x", 1.0), c1("y", 1.0, mint="n")]))
    assert got == {"x": "x", "y": "y"}
    assert group_traders(table([])) == {}
