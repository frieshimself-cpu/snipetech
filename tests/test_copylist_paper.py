"""The paper: each coin once, the race as a failed buy, the penalty, the five largest traders (synthetic days)."""

import json

import numpy as np
import pyarrow as pa
import pytest

from snipetech.copylist.paper import once_per_coin, paper_day
from snipetech.copylist.rule import Listed

F32 = pa.float32()
SIZES = ("02", "1", "2")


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


def mint_rows(mint, slots, wallet="w"):
    return table([c1(wallet, 1.0, mint=mint, slot=s) for s in slots])


def test_once_per_coin_file_order():
    rows = table(
        [
            c1("B", 1.0, mint="M", slot=100),  # first of the slot in the table: kept
            c1("A", 1.0, mint="N", slot=5),
            c1("A", 1.0, mint="M", slot=100),  # the same slot: held
            c1("C", 1.0, mint="M", slot=148),  # until = 148, not above it: held
            c1("C", 1.0, mint="M", slot=120),  # held
            c1("D", 1.0, mint="M", slot=149),  # above 148: kept, held until 197
            c1("D", 1.0, mint="N", slot=53),  # N's first was 5, until 53: held
            c1("D", 1.0, mint="N", slot=54),  # kept
            c1("D", 1.0, mint="M", slot=197),  # held
            c1("D", 1.0, mint="M", slot=198),  # kept
        ]
    )
    mask = once_per_coin(rows)
    assert mask.dtype == bool
    assert mask.tolist() == [True, True, False, False, False, True, False, True, False, True]
    assert once_per_coin(rows, hold=0).tolist() == [True, True, False, True, True, True, True, True, True, True]
    assert once_per_coin(table([])).tolist() == []


def listed(*pairs):
    return [Listed(w, n, 0.1) for w, n in pairs]


def test_once_per_coin_one_wallet_per_trader():
    t = table(
        [
            c1("a", 0.5, mint="X", slot=10),  # only a buys X
            c1("a", 0.5, mint="M", slot=100),
            c1("b", 0.25, mint="M", slot=100),
            c1("c", 0.125, mint="N", slot=100),
            c1("z", 4.0, mint="N", slot=100),  # not listed
        ]
    )
    lst = listed(("a", 5), ("b", 9), ("c", 9))
    traders = {"a": "a", "b": "a", "c": "c"}  # a and b are one trader; b has the most copies
    by_file = paper_day(t, lst, traders, keep="file", penalty=0.0)
    assert (by_file["copies"], by_file["copies_once"], by_file["keep"]) == (4, 3, "file")
    assert by_file["sol_all"] == pytest.approx(1.375)
    assert by_file["sol_once"] == pytest.approx(0.5 + 0.5 + 0.125)  # a's M copy comes first in the file
    one = paper_day(t, lst, traders, keep="trader", penalty=0.0)
    assert (one["copies"], one["copies_once"]) == (2, 2)  # a's two rows are gone: b and c remain
    assert one["sol_once"] == pytest.approx(0.25 + 0.125)
    # a tie in copies goes to the smallest address; a wallet absent from traders is its own trader
    tie = paper_day(t, listed(("a", 9), ("b", 9), ("c", 9)), {"a": "a", "b": "a"}, keep="trader", penalty=0.0)
    assert tie["copies"] == 3  # a (two rows) kept, b dropped, c its own trader
    assert tie["sol_once"] == pytest.approx(0.5 + 0.5 + 0.125)
    with pytest.raises(ValueError):
        paper_day(t, lst, traders, keep="wallet")


def test_race_counts_as_failed():
    t = table(
        [
            c1("a", 0.5, mint="M", slot=10, race_gap0=True, net1m=2.0),  # a race: worth -(bid + fee), not +2.0
            c1("a", 0.5, mint="N", slot=10, net1m=0.5),
        ]
    )
    got = paper_day(t, listed(("a", 2)), {}, penalty=0.0, bid=0.01)
    assert got["sol_all"] == pytest.approx(0.5 - 0.010005)
    assert got["races_once"] == 1
    assert got["copies_once"] == 2
    again = paper_day(t, listed(("a", 2)), {}, penalty=-0.5, bid=0.02)  # a race takes no penalty
    assert again["sol_once"] == pytest.approx(0.0 - 0.020005)


def test_penalty_is_named_and_applied():
    t = table([c1("a", 0.5, mint="M", slot=10, net1m=0.25), c1("a", 0.5, mint="N", slot=10, net1m=0.125)])
    default = paper_day(t, listed(("a", 2)), {})
    assert default["penalty"] == -0.056 and default["bid"] == 0.01 and default["keep"] == "file"
    assert default["sol_all"] == pytest.approx(0.25 + 0.125 - 2 * 0.056)
    none = paper_day(t, listed(("a", 2)), {}, penalty=0.0)
    assert none["sol_once"] == pytest.approx(0.375) and none["penalty"] == 0.0
    # the value is the mixed net, not the strict one (net1 is 0.5)
    assert none["sol_all"] != pytest.approx(1.0)


def test_launch_copies_are_left_out_and_counted():
    t = pa.concat_tables(
        [
            table([c1("a", 0.5, mint="L", slot=3, launch=True), c1("a", 0.5, mint="M", slot=9, net1m=0.25)]),
            table([{"wallet": "a", "mint": "L", "slot": 3, "landing": "A1", "net1": 0.5, "net1m": 0.5}]),
        ]
    )
    got = paper_day(t, listed(("a", 2), ("b", 1)), {}, penalty=0.0)
    assert (got["copies"], got["launch_left_out"]) == (1, 1)
    assert got["sol_all"] == pytest.approx(0.25)


def test_top5_traders_and_json_safe():
    rows = []
    for k, (w, v) in enumerate([("a", 4.0), ("b", 3.0), ("c", 2.0), ("d", 1.5), ("e", 1.0), ("f", 0.5), ("g", 0.5)]):
        rows.append(c1(w, v, mint=f"m{k}", slot=10))
    t = table(rows)
    lst = listed(*[(w, 1) for w in "abcdefg"])
    traders = {w: w for w in "abcdefg"} | {"g": "f"}  # g and f are one trader: 1.0 in all, behind e's 1.0 by id
    got = paper_day(t, lst, traders, penalty=0.0)
    assert got["top5"] == ["a", "b", "c", "d", "e"]
    assert got["top5_sol"] == pytest.approx(11.5)
    assert got["sol_once"] == pytest.approx(12.5)
    assert got["top5_share"] == pytest.approx(11.5 / 12.5)
    json.dumps(got)
    for v in got.values():
        assert not isinstance(v, (np.generic, np.ndarray))


def test_empty_day_gives_zeros():
    got = paper_day(table([]), [], {}, penalty=0.0)
    assert got["copies"] == got["copies_once"] == got["races_once"] == got["launch_left_out"] == 0
    assert got["sol_all"] == got["sol_once"] == 0.0 and got["top5"] == [] and got["top5_share"] is None
    unlisted = paper_day(table([c1("a", 1.0)]), [], {}, penalty=0.0)
    assert unlisted["copies"] == 0 and unlisted["top5_share"] is None


def test_null_mixed_net_is_a_broken_table():
    t = table([c1("a", 0.5, net1m=None)])
    with pytest.raises(ValueError):
        paper_day(t, listed(("a", 1)), {})
