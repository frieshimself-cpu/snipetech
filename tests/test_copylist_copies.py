import logging
import math
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest

from snipetech.copylist.copies import _once_while_held, day_copies
from snipetech.copylist.curve import prep_curve, tx_index
from snipetech.copylist.frame import AmmTrades, Trades, amm_from_pumpfundata, completes, from_pumpfundata

FIX = Path(__file__).parent / "fixtures" / "copylist"
DAY = date(2026, 11, 20)
DAY0 = datetime(2026, 11, 20, tzinfo=UTC).timestamp()
CF, OKT, PLACE = 0.0125, 0.0075, 0.0097
VS0, VT0, RT0 = 30e9, 1.073e15, 7.931e14  # a new curve: virtual SOL (lamports), virtual and real coins (raw)
WALLETS = ["", "F", "L", "M", "O", "P", "X"]  # sorted; "" is the creates' wallet
CREATE, SWAP, COMPLETE = 0, 1, 2
COLUMNS = [
    "wallet",
    "mint",
    "slot",
    "ts",
    "landing",
    "lead_sol",
    "nbuy",
    "between",
    "n_after",
    "n_next",
    "our",
    "grad",
    "grad_amm",
    "may",
    "launch",
    "race_gap0",
    "net02",
    "net1",
    "net2",
    "net02m",
    "net1m",
    "net2m",
]


class Curve:
    """A made-up market built one row at a time in block order; reserves are the curve after each row.

    Buys and sales keep the constant product of the coin's start (vs x vt), coins rounded to whole units. ts is
    t0 + slot. A filler coin's create at slot `end` makes the data run past every sale (end=None: no filler).
    """

    def __init__(self, t0=DAY0, end=5000):
        self.rows, self.state, self.sig, self.t0, self.end = [], {}, 0, t0, end

    def start(self, coin, vs=VS0, vt=VT0, rs=0.0, rt=RT0):
        """A coin created on an earlier day: its state, no create row."""
        self.state[coin] = [vs, vt, rs, rt]

    def create(self, coin, slot, may=False):
        self.start(coin)
        return self._row(coin, slot, CREATE, "", False, 0.0, 0.0, 0.0, may)

    def buy(self, coin, slot, wallet, sol, fee=None, sig=None):
        vs, vt, rs, rt = self.state[coin]
        vt2 = float(round(vs * vt / (vs + sol)))
        self.state[coin] = [vs + sol, vt2, rs + sol, rt - (vt - vt2)]
        return self._row(coin, slot, SWAP, wallet, True, sol, vt - vt2, CF * sol if fee is None else fee, sig=sig)

    def sell(self, coin, slot, wallet, tok, sig=None):
        vs, vt, rs, rt = self.state[coin]
        vs2 = vs * vt / (vt + tok)
        self.state[coin] = [vs2, vt + tok, rs - (vs - vs2), rt + tok]
        return self._row(coin, slot, SWAP, wallet, False, vs - vs2, tok, 0.0, sig=sig)

    def complete(self, coin, slot, sig=None):
        """PumpFunData's bonding_complete row: its reserves are zeros."""
        return self._row(coin, slot, COMPLETE, "", False, 0.0, 0.0, 0.0, sig=sig, reserves=(0.0, 0.0, 0.0, 0.0))

    def sol(self, coin):
        """The coin's virtual SOL now, in SOL."""
        return self.state[coin][0] / 1e9

    def _row(self, coin, slot, et, wallet, buy, sol, tok, fee, may=False, sig=None, reserves=None):
        if sig is None:
            self.sig += 1
            sig = self.sig
        self.rows.append((coin, slot, sig, wallet, et, buy, sol, tok, fee, *(reserves or self.state[coin]), may))
        return sig

    def trades(self) -> Trades:
        rows = list(self.rows)
        if self.end is not None:
            rows.append(("ZZ", self.end, -1, "", CREATE, False, 0.0, 0.0, 0.0, VS0, VT0, 0.0, RT0, False))
        mints = sorted({r[0] for r in rows})
        order = sorted(range(len(rows)), key=lambda i: (rows[i][0], rows[i][1], i))  # the reader's (mint, slot, o)
        coin, s, sig, w, et, buy, sol, tok, fee, vs, vt, rs, rt, may = zip(*(rows[i] for i in order))
        f = np.array
        return Trades(
            m=f([mints.index(x) for x in coin], np.int32),
            s=f(s, np.int64),
            o=f(order, np.int64),
            sig=f(sig, np.int64),
            w=f([WALLETS.index(x) for x in w], np.int32),
            et=f(et, np.int8),
            buy=f(buy, bool),
            sol=f(sol, np.float64),
            tok=f(tok, np.float64),
            fee=f(fee, np.float64),
            vs=f(vs, np.float64),
            vt=f(vt, np.float64),
            rs=f(rs, np.float64),
            rt=f(rt, np.float64),
            ts=self.t0 + f(s, np.float64),
            may=f(may, bool),
            mints=f(mints),
            wallets=f(WALLETS),
        )


def _run(c, comp=(), amm=None, day=DAY):
    t = prep_curve(c.trades())
    return day_copies(t, tx_index(t), set(comp), amm, day=day)


def _rows(table):
    return {(r["mint"], r["slot"], r["landing"]): r for r in table.to_pylist()}


def _strict(sj, sx, size=1.0, real=math.inf):
    """By hand: a strict copy of `size` SOL on a constant-product curve, bought where the curve holds sj SOL virtual
    and sold where it holds sx. With V = k / S coins, s = size / (1 + CF) SOL buys T = k s / (sj (sj + s)) coins, which
    sell for sx T / (V + T) = sx^2 s / (sj (sj + s) + sx s) SOL, capped at the curve's real SOL, less the fee."""
    s = size / (1 + CF)
    sold = min(sx * sx * s / (sj * (sj + s) + sx * s), real) * (1 - CF)
    profit = sold - size - OKT
    return profit - PLACE * (size + profit)


def _mixed(sj, vtj, later, vs_x, rs_x, size=1.0):
    """By hand: the mixed reading of a copy of `size` SOL bought where the curve holds sj SOL virtual and vtj coins,
    sold after `later` rows ((SOL, 0) a buy of that SOL, (0, coins) a sale of those coins) that the curve recorded as
    vs_x SOL virtual and rs_x real SOL. Our buy joins the curve, a later buy keeps its SOL, a later sale its coins
    (constant product from the state at the buy); the cap is the recorded real SOL plus what we and the others added."""
    s = size / (1 + CF)
    T = vtj * s / (sj + s)
    k = sj * vtj
    V = sj + s
    for sol, tok in later:
        V = V + sol if sol else k / (k / V + tok)
    sold = min(V - k / (k / V + T), rs_x + (V - vs_x)) * (1 - CF)
    profit = sold - size - OKT
    return profit - PLACE * (size + profit)


def test_one_trade_behind_value():
    c = Curve()
    c.create("A", 100)
    c.buy("A", 110, "L", 1e9)  # the leader: 1 SOL and its 1.25 % fee
    c.buy("A", 110, "O", 0.5e9)  # one outsider behind him, then nothing until the sale
    got = _rows(_run(c))
    r = got[("A", 110, "C1")]
    assert (r["wallet"], r["our"], r["between"], r["n_after"], r["n_next"], r["nbuy"]) == ("L", 110, 1, 1, 0, 0)
    assert r["lead_sol"] == pytest.approx(1.0125) and r["ts"] == DAY0 + 110
    assert not (r["grad"] or r["grad_amm"] or r["may"] or r["launch"] or r["race_gap0"])
    # the curve after the outsider holds 31.5 SOL virtual and our coins are sold back into it 10 s later:
    # T = V s / (S + s) coins sell for S T / (V + T) = S s / (S + 2 s), less the 1.25 % fee
    S, s = 31.5, 1 / (1 + CF)
    sold = S * s / (S + 2 * s) * (1 - CF)
    profit = sold - 1 - OKT
    assert r["net1"] == pytest.approx(profit - PLACE * (1 + profit), abs=1e-6)
    assert r["net1"] == pytest.approx(-0.0985718, abs=1e-6)
    assert r["net02"] == pytest.approx(_strict(31.5, 31.5, 0.2), abs=1e-6)
    # 2 SOL would sell for more than the curve's 1.5 real SOL: strict, capped at it
    assert r["net2"] == pytest.approx(_strict(31.5, 31.5, 2.0, real=1.5), abs=1e-6)
    assert r["net2"] == pytest.approx(1.5 * (1 - CF) - 2 - OKT - PLACE * (1.5 * (1 - CF) - OKT), abs=1e-6)
    a = got[("A", 110, "A1")]  # nothing in the next two slots: behind his block, a slot later
    assert (a["our"], a["between"]) == (111, 0) and a["net1"] == pytest.approx(r["net1"], abs=1e-7)
    assert len(got) == 2


def test_c1_counts_across_the_block_end():
    c = Curve()
    c.create("A", 100)
    c.buy("A", 110, "L", 1e9)  # alone in his block
    c.buy("A", 111, "O", 0.5e9)  # the first trade of the next block
    c.create("B", 100)
    c.buy("B", 110, "L", 1e9)  # alone in his block, nothing in the next slot
    c.buy("B", 112, "O", 0.5e9)
    got = _rows(_run(c))
    a = got[("A", 110, "C1")]
    assert (a["our"], a["between"], a["n_after"], a["n_next"]) == (111, 1, 0, 1)
    assert a["net1"] == pytest.approx(_strict(31.5, 31.5), abs=1e-6)
    b = got[("B", 110, "C1")]  # nothing in his block or the next slot: behind his own buy, sold after O's
    assert (b["our"], b["between"], b["n_after"], b["n_next"]) == (110, 0, 0, 0)
    assert b["net1"] == pytest.approx(_strict(31.0, 31.5), abs=1e-6)
    a1 = got[("A", 110, "A1")]
    assert (a1["our"], a1["between"]) == (111, 1) and a1["net1"] == pytest.approx(_strict(31.5, 31.5), abs=1e-6)
    b1 = got[("B", 110, "A1")]  # A1 counts two slots: behind O at 112
    assert (b1["our"], b1["between"]) == (112, 1) and b1["net1"] == pytest.approx(_strict(31.5, 31.5), abs=1e-6)


def test_companion_is_part_of_the_run():
    c = Curve()
    c.create("A", 100)
    c.buy("A", 110, "L", 1e9)
    c.buy("A", 110, "F", 0.5e9)  # his companion, right behind him
    c.buy("A", 110, "O", 0.5e9)
    alone = _rows(_run(c))[("A", 110, "C1")]  # without companions C1 is behind F
    assert (alone["between"], alone["n_after"]) == (1, 2)
    assert alone["net1"] == pytest.approx(_strict(31.5, 32.0), abs=1e-6)
    run = _rows(_run(c, comp={("L", "F")}))[("A", 110, "C1")]  # F is in his run: C1 is behind O
    assert (run["between"], run["n_after"]) == (1, 1)
    assert run["net1"] == pytest.approx(_strict(32.0, 32.0), abs=1e-6)
    # a pair is one way, and a pair with a wallet absent from the day is ignored
    for comp in ({("F", "L")}, {("L", "nobody")}, {("nobody", "F")}):
        assert _rows(_run(c, comp=comp))[("A", 110, "C1")] == alone


def test_run_stays_in_the_block():
    c = Curve()
    c.create("A", 100)
    c.buy("A", 110, "L", 1e9)
    c.buy("A", 111, "F", 0.5e9)  # his companion, but in the next slot
    r = _rows(_run(c, comp={("L", "F")}))[("A", 110, "C1")]
    assert (r["our"], r["between"], r["n_after"], r["n_next"]) == (111, 1, 0, 1)


def test_launch_copy_flag():
    c = Curve()
    c.create("A", 100)
    c.buy("A", 100, "L", 1e9)  # in the create's block: a launch copy
    c.buy("A", 100, "O", 0.1e9)
    c.buy("A", 300, "L", 1e9)
    c.buy("A", 300, "O", 0.1e9)
    c.start("B")  # created on an earlier day: no create row, never a launch copy
    c.buy("B", 100, "L", 1e9)
    c.buy("B", 100, "O", 0.1e9)
    got = _rows(_run(c))
    assert {k: r["launch"] for k, r in got.items()} == {
        ("A", 100, "C1"): True,
        ("A", 100, "A1"): True,
        ("A", 300, "C1"): False,
        ("A", 300, "A1"): False,
        ("B", 100, "C1"): False,
        ("B", 100, "A1"): False,
    }


def test_once_while_held():
    c = Curve()
    c.create("A", 100)
    for slot in (110, 157, 158):  # 47 slots after the first copy it is still held; 48 slots after, it is sold
        c.buy("A", slot, "L", 1e9)
        c.buy("A", slot, "O", 0.1e9)
    c.buy("A", 120, "M", 1e9)  # another leader: held apart
    c.buy("A", 120, "O", 0.1e9)
    got = _rows(_run(c))
    assert sorted(got) == sorted(("A", s, land) for s in (110, 120, 158) for land in ("C1", "A1"))
    assert [got[("A", s, "C1")]["our"] for s in (110, 158)] == [110, 158]
    assert [got[("A", s, "A1")]["our"] for s in (110, 158)] == [111, 159]  # A1 of the buy at 157 would be at 158
    assert got[("A", 158, "C1")]["nbuy"] == 2 and got[("A", 120, "C1")]["wallet"] == "M"


def _held_loop(w, c, land, our, hold) -> np.ndarray:
    """The research's rule, a row at a time (ct5_market.py, ct5_place_size.py): on rows sorted by leader, coin,
    landing and our slot, a group's first row is kept, then each row more than `hold` slots after the last kept one."""
    keep = np.zeros(len(our), bool)
    prev, until = None, -1
    for i in range(len(our)):
        g = (w[i], c[i], land[i])
        if g != prev:
            prev, until = g, -1
        if our[i] > until:
            keep[i] = True
            until = our[i] + hold
    return keep


def test_once_while_held_is_the_research_loop():
    """`_once_while_held`, the vectorized rule, keeps exactly the rows the research's loop keeps: 400 seeded cases of
    up to 40 rows, few leaders, coins and landings (so groups repeat), slots that repeat, holds of 0 to 59 slots."""
    rng = np.random.default_rng(20261205)
    kept = dropped = 0
    for case in range(400):
        n = int(rng.integers(0, 41))
        w, c, land = rng.integers(0, 3, n), rng.integers(0, 3, n), rng.integers(0, 2, n)
        our = 471_950_000 + rng.integers(0, int(rng.integers(1, 200)), n)
        srt = np.lexsort((rng.permutation(n), our, land, c, w))  # a tie in our slot: the leader's transaction order
        w, c, land, our = w[srt], c[srt], land[srt], our[srt]
        hold = int(rng.integers(0, 60))
        opens = np.r_[True, (w[1:] != w[:-1]) | (c[1:] != c[:-1]) | (land[1:] != land[:-1])][:n]
        want = _held_loop(w, c, land, our, hold)
        assert _once_while_held(opens, our, hold).tolist() == want.tolist(), (case, n, hold)
        kept, dropped = kept + int(want.sum()), dropped + int((~want).sum())
    assert kept > 1000 and dropped > 1000  # both ways tested, many times


def test_leader_floor():
    c = Curve()
    c.create("A", 100)
    c.buy("A", 110, "L", 0.93e9, fee=0.01e9)  # 0.94 SOL with the fee: not a leader
    c.buy("A", 110, "O", 0.1e9)
    c.buy("A", 200, "M", 0.94e9, fee=0.01e9)  # 0.95 SOL: a leader
    c.buy("A", 200, "O", 0.1e9)
    sig = c.buy("A", 300, "P", 1e9)  # a buy and a bigger sale in one transaction: no net buy
    c.sell("A", 300, "P", 5e13, sig=sig)
    c.buy("A", 300, "O", 0.1e9)
    got = _rows(_run(c))
    assert sorted(got) == [("A", 200, "A1"), ("A", 200, "C1")]
    assert got[("A", 200, "C1")]["lead_sol"] == pytest.approx(0.95)


def test_leader_buys_of_the_day_only():
    c = Curve(t0=DAY0 - 200)
    c.create("A", 10)
    c.buy("A", 100, "L", 1e9)  # the day before
    c.buy("A", 300, "L", 1e9)
    assert {k[1] for k in _rows(_run(c))} == {300}
    c = Curve(t0=DAY0 + 86400 - 300)  # the table holds the next day's first hour too
    c.create("A", 10)
    c.buy("A", 100, "L", 1e9)
    c.buy("A", 400, "L", 1e9)  # the next day
    assert {k[1] for k in _rows(_run(c))} == {100}


def test_sale_after_data_end_is_left_out(caplog):
    c = Curve(end=None)
    c.create("A", 100)
    c.buy("A", 110, "L", 1e9)
    c.buy("A", 110, "O", 0.1e9)
    c.buy("A", 200, "L", 1e9)
    c.buy("A", 200, "O", 0.1e9)  # C1 sells at 247, A1 (our 201) at 248
    c.create("B", 247)  # the data's last slot
    with caplog.at_level(logging.INFO, logger="snipetech.copylist.copies"):
        table = _run(c)
    assert sorted(_rows(table)) == [("A", 110, "A1"), ("A", 110, "C1"), ("A", 200, "C1")]
    assert table.schema.metadata[b"left_out_data_end"] == b"1"
    assert "1 left out at the data's end" in caplog.text
    c = Curve()
    c.create("A", 100)
    c.buy("A", 110, "L", 1e9)
    assert _run(c).schema.metadata[b"left_out_data_end"] == b"0"


def test_mayhem_is_strict():
    c = Curve()
    c.create("A", 100, may=True)  # its create row says mayhem
    c.buy("A", 110, "L", 1e9)
    c.buy("A", 110, "O", 0.1e9)
    c.start("B", vs=40e9)  # its swaps show a curve that is not 30 SOL + real SOL
    c.buy("B", 110, "L", 1e9)
    c.buy("B", 110, "O", 0.1e9)
    c.create("C", 100)
    c.buy("C", 110, "L", 1e9)
    c.buy("C", 110, "O", 0.1e9)
    got = _rows(_run(c))
    assert [got[(m, 110, "C1")]["may"] for m in "ABC"] == [True, True, False]
    # strict: our coins sold into the recorded curve, capped at its real SOL (1.1 SOL here)
    b = got[("B", 110, "C1")]
    assert b["net1"] == pytest.approx(_strict(41.1, 41.1, 1.0, real=1.1), abs=1e-6)
    assert b["net2"] == pytest.approx(_strict(41.1, 41.1, 2.0, real=1.1), abs=1e-6)
    assert b["net2"] == pytest.approx(1.1 * (1 - CF) - 2 - OKT - PLACE * (1.1 * (1 - CF) - OKT), abs=1e-6)


def test_race_gap0():
    c = Curve()
    for coin in "AB":
        c.create(coin, 100)
        c.buy(coin, 110, "L", 1e9)
        c.buy(coin, 110, "O", 0.5e9)  # C1: behind O
    sig = c.buy("A", 111, "P", 1e9)  # the transaction right after our place completes the curve
    c.complete("A", 111, sig=sig)
    c.buy("B", 111, "X", 0.1e9)  # one transaction between (and our A1 place)
    sig = c.buy("B", 111, "P", 1e9)
    c.complete("B", 111, sig=sig)
    c.create("C", 100)
    c.buy("C", 110, "L", 1e9)
    c.buy("C", 110, "O", 0.5e9)
    c.complete("C", 158)  # right after both places, but not before the sales (C1 at 157, A1 at 158)
    got = _rows(_run(c))
    assert {k: (r["grad"], r["race_gap0"]) for k, r in got.items()} == {
        ("A", 110, "C1"): (True, True),  # A1 would land behind the completing transaction: no copy
        ("B", 110, "C1"): (True, False),
        ("B", 110, "A1"): (True, True),
        ("C", 110, "C1"): (False, False),
        ("C", 110, "A1"): (False, False),
    }


def _amm(rows, pools, mints):
    """AmmTrades from (pool, mint, slot, event, act, tok, sol, fee, vt, vs, rs) rows; reserves are before the row."""
    pool, mint, s, et, act, tok, sol, fee, vt, vs, rs = zip(*rows)
    n = len(rows)
    f = np.array
    act = f(act, np.int8)
    return AmmTrades(
        m=f([mints.index(x) for x in mint], np.int32),
        s=f(s, np.int64),
        o=np.arange(n, dtype=np.int64),
        sig=np.arange(n, dtype=np.int64),
        w=np.zeros(n, np.int32),
        et=f(et, np.int8),
        buy=act == 1,
        sol=f(sol, np.float64),
        tok=f(tok, np.float64),
        fee=f(fee, np.float64),
        vs=f(vs, np.float64),
        vt=f(vt, np.float64),
        rs=f(rs, np.float64),
        rt=np.zeros(n),
        ts=np.zeros(n),
        may=np.zeros(n, bool),
        mints=f(mints),
        wallets=f([""]),
        p=f([pools.index(x) for x in pool], np.int32),
        pools=f(pools),
        act=act,
    )


def test_graduated_copy_sells_on_its_pool():
    c = Curve()
    c.create("A", 100)
    c.buy("A", 110, "L", 1e9)
    c.buy("A", 110, "O", 0.5e9)  # C1: behind O
    vs_j, vt_j = c.state["A"][0] / 1e9, c.state["A"][1]
    sig = c.buy("A", 120, "P", 1e9)  # completes the curve before the sale (C1 sells at 157)
    c.complete("A", 120, sig=sig)
    last = c.sol("A")
    amm = _amm(
        [  # Q1 has the most rows: the coin's pool. Its reserves are before each row
            ("Q1", "A", 121, 0, 0, 0, 0, 0, 2.6e15, 85e9, 85e9),
            ("Q1", "A", 130, 1, 1, 1e12, 0.5e9, 1.25e6, 2.6e15, 85e9, 85e9),  # fee 0.25 % of its gross SOL
            ("Q1", "A", 160, 1, 2, 1e12, 0.5e9, 1.25e6, 2.5e15, 88e9, 88e9),  # after the sales
            ("Q2", "A", 125, 1, 1, 1e12, 0.5e9, 1.25e6, 1.0e15, 10e9, 10e9),
        ],
        pools=["Q1", "Q2"],
        mints=["A"],
    )
    got = _rows(_run(c, amm=amm))
    # sold on Q1 after its last row up to the sale's slot - 1 (the buy at 130): the next row's before, less its fee
    s = 1 / (1 + CF)
    T = vt_j * s / (vs_j + s)
    sold = 88 * T / (2.5e15 + T) * (1 - 0.0025)
    want = sold - 1 - OKT - PLACE * (sold - OKT)
    for land in ("C1", "A1"):
        r = got[("A", 110, land)]
        assert (r["grad"], r["grad_amm"]) == (True, True)
        assert r["net1"] == pytest.approx(want, abs=1e-6)
    # no pool rows: the curve's last state before its complete
    r = _rows(_run(c))[("A", 110, "C1")]
    assert (r["grad"], r["grad_amm"]) == (True, False)
    assert r["net1"] == pytest.approx(_strict(vs_j, last), abs=1e-6)


def test_mixed_keeps_later_buys_sol():
    c = Curve()
    c.create("A", 100)
    c.buy("A", 110, "L", 1e9)
    c.buy("A", 110, "O", 0.5e9)  # C1: behind O, the curve holds 31.5 SOL
    vt_j = c.state["A"][1]
    c.buy("A", 120, "P", 2e9)  # a later buy, before the sale (157): it keeps its 2 SOL
    st = c.state["A"]
    r = _rows(_run(c))[("A", 110, "C1")]
    for tag, size in (("net02m", 0.2), ("net1m", 1.0), ("net2m", 2.0)):
        want = _mixed(31.5, vt_j, [(2.0, 0)], st[0] / 1e9, st[2] / 1e9, size)
        assert r[tag] == pytest.approx(want, abs=1e-6), tag
    # our coins sell into the curve our own buy and the later buy both fed: more than strict, which has neither
    assert r["net1m"] > r["net1"] + 0.01
    assert r["net1"] == pytest.approx(_strict(31.5, 33.5, real=st[2] / 1e9), abs=1e-6)


def test_mixed_keeps_later_sales_coins():
    c = Curve()
    c.create("A", 100)
    c.buy("A", 110, "L", 1e9)
    c.buy("A", 110, "O", 0.5e9)
    vt_j = c.state["A"][1]
    c.sell("A", 120, "P", 5e13)  # a later sale: it keeps its coins, not the SOL it got
    st = c.state["A"]
    r = _rows(_run(c))[("A", 110, "C1")]
    for tag, size in (("net02m", 0.2), ("net1m", 1.0), ("net2m", 2.0)):
        want = _mixed(31.5, vt_j, [(0, 5e13)], st[0] / 1e9, st[2] / 1e9, size)
        assert r[tag] == pytest.approx(want, abs=1e-6), tag
    sale_sol = 31.5 - st[0] / 1e9
    assert sale_sol > 0.1  # the sale moved the curve; the mixed value is not the strict one
    assert abs(r["net1m"] - r["net1"]) > 1e-3


def test_mixed_when_nothing_follows():
    c = Curve()
    c.create("A", 100)
    c.buy("A", 110, "L", 1e9)
    c.buy("A", 110, "O", 0.5e9)  # nothing after it until the sale: x is our own row
    st = c.state["A"]
    r = _rows(_run(c))[("A", 110, "C1")]
    # our coins go back into a curve that holds our buy: the SOL back, less the fee, with no price impact
    s = 1 / (1 + CF)
    profit = s * (1 - CF) - 1 - OKT
    assert r["net1m"] == pytest.approx(profit - PLACE * (1 + profit), abs=1e-6)
    assert r["net1m"] == pytest.approx(_mixed(31.5, st[1], [], 31.5, st[2] / 1e9), abs=1e-6)
    assert r["net1m"] > r["net1"]


def test_mixed_equals_strict_for_strict_only_coins():
    c = Curve()
    c.create("A", 100)  # leaves the curve before the sale
    c.buy("A", 110, "L", 1e9)
    c.buy("A", 110, "O", 0.5e9)
    sig = c.buy("A", 120, "P", 1e9)
    c.complete("A", 120, sig=sig)
    c.create("B", 100, may=True)  # a mayhem coin
    c.buy("B", 110, "L", 1e9)
    c.buy("B", 110, "O", 0.5e9)
    c.buy("B", 120, "P", 2e9)
    c.create("C", 100)  # an ordinary coin, as a control: mixed is its own reading
    c.buy("C", 110, "L", 1e9)
    c.buy("C", 110, "O", 0.5e9)
    c.buy("C", 120, "P", 2e9)
    got = _rows(_run(c))
    for coin, strict_only in (("A", True), ("B", True), ("C", False)):
        for land in ("C1", "A1"):
            r = got[(coin, 110, land)]
            for a, b in (("net02", "net02m"), ("net1", "net1m"), ("net2", "net2m")):
                assert (r[a] == r[b]) is strict_only, (coin, land, a)
    assert got[("A", 110, "C1")]["grad"] and got[("B", 110, "C1")]["may"]


def test_mixed_null_where_strict_is_null():
    c = Curve()
    c.create("A", 100)
    c.buy("A", 110, "L", 1e9)
    c.buy("A", 110, "O", 0.5e9)
    c.buy("A", 120, "P", 2e9)
    r = _rows(_run(c))[("A", 110, "C1")]
    assert r["net2m"] is not None
    # a copy whose coins would exceed the curve's real coins is null in both readings
    c = Curve()
    c.create("A", 100)
    c.buy("A", 110, "L", 1e9)
    c.buy("A", 110, "O", 100e9)  # more than the curve's real coins are gone
    r = _rows(_run(c))[("A", 110, "C1")]
    assert [r[k] for k in ("net02", "net1", "net2", "net02m", "net1m", "net2m")] == [None] * 6


def test_rows_of_a_block_out_of_file_order():
    c = Curve()
    c.create("A", 100)
    c.buy("A", 110, "L", 1e9)
    c.buy("A", 110, "O", 0.5e9)
    c.buy("A", 120, "P", 0.1e9)
    want = _run(c)
    t = c.trades()
    block = np.flatnonzero((t.s == 110) & (t.et == 1))
    assert len(block) == 2
    o = t.o.copy()
    o[block] = o[block][::-1]  # the outsider's row comes before the leader's in the file; the reserves tell the order
    swapped = prep_curve(replace(t, o=o))
    got = day_copies(swapped, tx_index(swapped), set(), None, day=DAY)
    r = _rows(got)[("A", 110, "C1")]
    assert (r["wallet"], r["between"], r["n_after"], r["our"]) == ("L", 1, 1, 110)  # still behind the outsider
    assert got.to_pylist() == want.to_pylist()


def test_copy_late_in_the_day_sells_into_the_next_day():
    t0 = DAY0 + 86400 - 100  # ts = t0 + slot: slot 100 is midnight
    c = Curve(t0=t0)
    c.create("A", 10)
    c.buy("A", 95, "L", 1e9)  # his last seconds of the day
    c.buy("A", 95, "O", 0.5e9)
    c.buy("A", 120, "P", 2e9)  # after midnight, before the sale (142)
    c.create("B", 10)  # a leader buy just after midnight, on its own coin: not a copy of `day`; its sale (148) is
    c.buy("B", 101, "M", 1e9)  # inside the data (the filler coin's create at 5000), so only the day filter drops it
    c.buy("B", 101, "O", 0.1e9)
    st = c.state["A"]
    got = _rows(_run(c))
    assert sorted(got) == [("A", 95, "A1"), ("A", 95, "C1")]
    assert not any(k[0] == "B" for k in got)
    assert _run(c).schema.metadata[b"left_out_data_end"] == b"0"
    r = got[("A", 95, "C1")]
    assert r["ts"] == t0 + 95 and r["our"] == 95
    assert r["net1"] == pytest.approx(_strict(31.5, 33.5, real=3.5), abs=1e-6)  # priced from the next day's row
    c2 = Curve(t0=t0)  # the same without the buy after midnight: the net differs
    c2.create("A", 10)
    c2.buy("A", 95, "L", 1e9)
    c2.buy("A", 95, "O", 0.5e9)
    other = _rows(_run(c2))[("A", 95, "C1")]
    assert other["net1"] == pytest.approx(_strict(31.5, 31.5, real=1.5), abs=1e-6)
    assert abs(r["net1"] - other["net1"]) > 1e-3 and st[0] > 0


def test_empty_day_gives_every_column():
    c = Curve()
    c.create("A", 100)
    c.buy("A", 110, "L", 0.5e9)  # no leader
    e = prep_curve(Curve().trades().take(np.zeros(0, np.int64)))  # no rows at all
    for table in (_run(c), day_copies(e, tx_index(e), set(), None, day=DAY)):
        assert table.num_rows == 0 and table.column_names == COLUMNS
        assert table.schema.metadata[b"left_out_data_end"] == b"0"
    assert str(table.schema.field("net1").type) == "float" and str(table.schema.field("our").type) == "int64"


def test_matches_reference_strict():
    t = prep_curve(from_pumpfundata([FIX / "pfd_slice.parquet"]))
    comp = {(r["leader"], r["follower"]) for r in pq.read_table(FIX / "companions.parquet").to_pylist()}
    amm = amm_from_pumpfundata([FIX / "amm_slice.parquet"], completes(t))
    got = day_copies(t, tx_index(t), comp, amm, day=DAY)
    want = pq.read_table(FIX / "expected_copies.parquet")
    assert got.column_names == COLUMNS
    assert got.schema.metadata[b"left_out_data_end"] == b"0"
    key = ("wallet", "mint", "slot", "landing")

    def by_key(tb):
        rows = tb.to_pylist()
        return {tuple(r[k] for k in key): r for r in rows}

    g, w = by_key(got), by_key(want)
    assert len(g) == got.num_rows and len(w) == want.num_rows == 634
    assert set(g) == set(w)
    ks = sorted(w)
    for col in ("between", "n_after", "n_next", "nbuy", "our", "grad", "grad_amm", "may", "lead_sol", "ts"):
        assert [g[k][col] for k in ks] == [w[k][col] for k in ks], col
    for col in ("net02", "net1", "net2"):
        a = np.array([np.nan if g[k][col] is None else g[k][col] for k in ks], np.float64)
        b = np.array([np.nan if w[k][col] is None else w[k][col] for k in ks], np.float64)
        np.testing.assert_allclose(a, b, rtol=0, atol=2e-5, equal_nan=True, err_msg=col)
    # launch: the copy's slot is its coin's create slot in the slice
    raw = pq.read_table(FIX / "pfd_slice.parquet")
    cr = raw.filter(pc.equal(raw["event_type"], "create"))
    cs = dict(zip(cr["token_mint"].to_pylist(), cr["slot_number"].to_pylist()))
    assert [g[k]["launch"] for k in ks] == [k[2] == cs.get(k[1]) for k in ks]
    assert any(g[k]["launch"] for k in ks) and any(g[k]["grad_amm"] for k in ks)


def test_matches_reference_mixed():
    t = prep_curve(from_pumpfundata([FIX / "pfd_slice.parquet"]))
    comp = {(r["leader"], r["follower"]) for r in pq.read_table(FIX / "companions.parquet").to_pylist()}
    amm = amm_from_pumpfundata([FIX / "amm_slice.parquet"], completes(t))
    got = day_copies(t, tx_index(t), comp, amm, day=DAY)
    want = pq.read_table(FIX / "expected_copies.parquet")
    key = ("wallet", "mint", "slot", "landing")
    g = {tuple(r[k] for k in key): r for r in got.to_pylist()}
    w = {tuple(r[k] for k in key): r for r in want.to_pylist()}
    assert set(g) == set(w) and len(w) == 634
    ks = sorted(w)
    for col in ("net02m", "net1m", "net2m"):
        a = np.array([np.nan if g[k][col] is None else g[k][col] for k in ks], np.float64)
        b = np.array([np.nan if w[k][col] is None else w[k][col] for k in ks], np.float64)
        np.testing.assert_allclose(a, b, rtol=0, atol=2e-5, equal_nan=True, err_msg=col)
        assert np.isfinite(b).sum() > 100, col
    # the mixed reading is not the strict one on the copies that are neither graduated nor mayhem
    free = [k for k in ks if not (w[k]["grad"] or w[k]["may"]) and w[k]["net1"] is not None]
    assert any(abs(g[k]["net1m"] - g[k]["net1"]) > 1e-3 for k in free)
    assert all(g[k]["net1m"] == g[k]["net1"] for k in ks if w[k]["grad"] or w[k]["may"])
