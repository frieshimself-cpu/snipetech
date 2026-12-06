"""The copy list's tape reader (frame.from_tape, frame.amm_from_tape), the comparison of the two readers
(check.compare), and `copylist build --source tape` and `copylist check`."""

import contextlib
import json
import logging
import shutil
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest

from snipetech import cli
from snipetech.amm_tape import AMM_RECENT_KEY
from snipetech.analysis import lab_lock as ll
from snipetech.copylist import store
from snipetech.copylist.check import compare
from snipetech.copylist.companions import DayCounts
from snipetech.copylist.copies import MAYHEM_TOL, OKT, PLACE, _coins, day_copies
from snipetech.copylist.curve import CF, prep_amm, prep_curve, tx_index
from snipetech.copylist.frame import (
    AmmTrades,
    Trades,
    _sig_id,
    amm_from_pumpfundata,
    amm_from_tape,
    completes,
    from_pumpfundata,
    from_tape,
)
from snipetech.models import Completion, Migration
from snipetech.store import Store

from .copylist_tape import (
    block_times,
    copy_key,
    launch,
    pack_19nov,
    sig_of,
    stretches,
    tape_from_trades,
    tape_from_vendor,
    trade,
    vendor_files,
    write_tape,
)
from .test_copylist_copies import Curve
from .test_copylist_copies import _rows as copy_rows

FIX = Path(__file__).parent / "fixtures" / "copylist"
DAY = date(2026, 11, 20)
DAY0 = int(datetime(2026, 11, 20, tzinfo=UTC).timestamp())
NEED = DAY0 + 25 * 3600  # a build of DAY reads the curve up to 21 Nov 01:00
AMM_END = DAY0 + 26 * 3600  # ... and PumpSwap up to 02:00
START = (30e9, 1.073e15, 0.0, 7.931e14)  # a new standard curve: vs, vt, rs, rt


def test_tape_rows_in_block_order(tmp_path):
    """Rows come back by coin, slot, their transaction's place in the block (pos), then their place in it (ev),
    whatever order they were written in, and `o` counts them in that order. Two transactions at one place (a counter
    of the logs fallback or the backfill) keep each one's rows together, by transaction id."""

    def buy(sig8, slot, pos, ev=0, k=0, **kw):  # the k-th buy of the coin: its reserves follow the k-1 before it
        return trade(sig8, slot, pos, ev, base=10_000, b_after=10**15 - 10_000 * k, **kw)

    rows = [
        buy(30, 100, 7, k=4, quote=7, user="Ua"),  # A at place 7
        buy(90, 100, 2, 1, k=2, quote=21),  # B's second event, place 2
        buy(50, 100, 5, k=3, quote=5),  # C at place 5
        buy(90, 100, 2, 0, k=1, quote=20),  # B's first event
        buy(11, 99, 40, k=0, quote=99),  # an earlier slot of the coin
        buy(77, 100, 9, 1, k=8, quote=81),  # E, its second event, at place 9 ...
        buy(66, 100, 9, 1, k=6, quote=71),  # ... with D (a smaller id): D's rows first, each kept together
        buy(66, 100, 9, 0, k=5, quote=70),
        buy(77, 100, 9, 0, k=7, quote=80),
        buy(12, 100, 1, mint="L", quote=1, user="Ub"),  # another coin, sorted first
        buy(13, 100, 3, quote=1000, ts=1000),  # at the window's end: not read
        buy(14, 100, 4, quote=2000, venue="amm"),  # a PumpSwap trade: not read
    ]
    t = from_tape(write_tape(tmp_path / "tape.db", rows), 0, 1000)
    assert isinstance(t, Trades) and len(t) == 10 and t.cid is None
    assert list(t.mints) == ["L", "M"] and list(t.mints[t.m]) == ["L"] + ["M"] * 9
    assert list(t.sol) == [1, 99, 20, 21, 5, 7, 70, 71, 80, 81]
    assert list(t.s) == [100, 99] + [100] * 8
    assert list(t.o) == list(range(10))
    assert list(t.sig) == [_sig_id(sig_of(x)) for x in (12, 11, 90, 90, 50, 30, 66, 66, 77, 77)]
    assert list(t.wallets) == ["U", "Ua", "Ub"] and list(t.wallets[t.w]) == ["Ub"] + ["U"] * 4 + ["Ua"] + ["U"] * 4
    assert (t.et == 1).all() and t.buy.all() and not t.may.any()
    assert t.m.dtype == np.int32 and t.w.dtype == np.int32 and t.s.dtype == np.int64 and t.o.dtype == np.int64
    assert t.sig.dtype == np.int64 and t.et.dtype == np.int8 and t.sol.dtype == np.float64 and t.ts.dtype == np.float64
    # prep_curve keeps that order: the stored places already agree with the reserves
    assert list(prep_curve(t).sol) == list(t.sol)
    empty = from_tape(write_tape(tmp_path / "empty.db"), 0, 1000)
    assert len(empty) == 0 and len(empty.mints) == 0


def test_real_sol_recorded_else_from_virtual(tmp_path):
    """rs is the curve's real SOL as the recorder kept it (r_quote_after, since 5 Dec 2026), 0 included: a curve a sale
    emptied holds no SOL. Where it was not recorded (NULL: a row written before; a copy taken before the column):
    vs - 30 SOL on a standard coin, exact there, and NaN on a mayhem coin, whose vs - rs is no constant (its copies'
    strict nets come out null). The other amounts are the tape's own: sol = quote, tok = base, vs / vt = the reserves
    after the trade, rt = the real coins left."""
    rows = [
        trade(1, 100, 0, q_after=30_000_000_000, quote=5, base=6, fee=7, b_after=8, r_base_after=9),
        trade(2, 100, 1, q_after=31_500_000_000, buy=False, r_quote_after=1_500_000_007),  # recorded
        trade(3, 101, 0, q_after=45_000_000_123, mint="N"),
        trade(4, 102, 0, q_after=900_000_000_000, mint="Y", r_quote_after=4_000_000_000),  # a mayhem coin: recorded
        trade(5, 103, 0, q_after=905_000_000_000, mint="Y", buy=False, r_quote_after=0),  # ... a sale emptied it
        trade(6, 104, 0, q_after=910_000_000_000, mint="Y"),  # ... and not recorded
    ]
    db = write_tape(tmp_path / "tape.db", rows, [launch("Y", 90, 9, mayhem=True)])
    t = from_tape(db, 0, 1000)
    sw = t.et == 1
    assert list(t.mints[t.m[sw]]) == ["M", "M", "N", "Y", "Y", "Y"] and list(t.may[sw]) == [False] * 3 + [True] * 3
    assert list(t.vs[sw]) == [30e9, 31.5e9, 45_000_000_123.0, 900e9, 905e9, 910e9]
    np.testing.assert_array_equal(t.rs[sw], [0.0, 1_500_000_007.0, 15_000_000_123.0, 4e9, 0.0, np.nan])
    assert (t.sol[0], t.tok[0], t.fee[0], t.vt[0], t.rt[0]) == (5.0, 6.0, 7.0, 8.0, 9.0)
    assert list(t.buy[sw]) == [True, False, True, True, False, True]
    assert list(t.ts[sw]) == [100.0, 100.0, 101.0, 102.0, 103.0, 104.0]
    # a copy taken before the column: nothing recorded
    old = tmp_path / "old.db"
    shutil.copy(db, old)
    con = sqlite3.connect(old)
    con.execute("ALTER TABLE trades DROP COLUMN r_quote_after")
    con.commit()
    con.close()
    np.testing.assert_array_equal(
        from_tape(old, 0, 1000).rs[sw], [0.0, 1.5e9, 15_000_000_123.0, np.nan, np.nan, np.nan]
    )


def test_a_coin_without_its_launch_is_mayhem_by_its_recorded_swaps(tmp_path):
    """A coin whose launch is not on the tape (launched before the recorder ran, or in a gap of it) is mayhem for the
    fallback too when one of its recorded swaps has vs - r_quote_after off 30 SOL by more than MAYHEM_TOL (0.001
    SOL): its rows without the real SOL get NaN, not vs - 30 SOL, which on a mayhem curve is no real SOL at all (on 20
    Nov it ran from -30 to +1,965 SOL on such rows). Recorded swaps within MAYHEM_TOL of 30 SOL, or none: a standard
    coin. The copies see the same coins as mayhem (copies._coins), so a NaN real SOL only ever meets strict nets."""
    tol = int(MAYHEM_TOL)
    rows = [
        trade(1, 100, 0, mint="Z", q_after=50_000_000_000, r_quote_after=3_000_000_000),  # 17 SOL off 30 SOL
        trade(2, 101, 0, mint="Z", q_after=52_000_000_000),  # not recorded
        trade(3, 100, 0, mint="S", q_after=40_000_000_000, r_quote_after=10_000_000_000 - tol),  # MAYHEM_TOL off
        trade(4, 101, 0, mint="S", q_after=41_000_000_000),
        trade(5, 100, 0, mint="T", q_after=40_000_000_000, r_quote_after=10_000_000_000 - tol - 1),  # a lamport more
        trade(6, 101, 0, mint="T", q_after=41_000_000_000),
        trade(7, 100, 0, mint="U", q_after=42_000_000_000),  # nothing recorded: no sign of its mode
    ]
    t = from_tape(write_tape(tmp_path / "tape.db", rows), 0, 1000)
    sw = t.et == 1
    assert list(t.mints[t.m[sw]]) == ["S", "S", "T", "T", "U", "Z", "Z"] and not t.may.any()  # no launch on the tape
    want = [10e9 - tol, 11e9, 10e9 - tol - 1, np.nan, 12e9, 3e9, np.nan]
    np.testing.assert_array_equal(t.rs[sw], want)
    p = prep_curve(t)
    may, _, _, mint = _coins(p)
    assert {str(p.mints[mint[c]]): bool(may[c]) for c in range(len(may))} == {"S": False, "T": True, "U": False,
                                                                           "Z": True}  # fmt: skip


def test_tape_coverage_records(tmp_path):
    """A tape file's coverage records as the recorder wrote them (JSON), read as the prune record is (the read-only,
    immutable connection); {} when the file has none. The test tapes hold a `tape` record over the whole UTC days of
    their rows and a `tape:amm_recent` run over the same, unless a test asks otherwise."""
    from snipetech.amm_tape import AMM_RECENT_KEY
    from snipetech.copylist.frame import tape_coverage

    bare = write_tape(tmp_path / "bare.db", [trade(1, 100, 0, ts=DAY0 + 50)], spans=None, amm=None)
    assert tape_coverage(bare, "tape") == {} and tape_coverage(bare, AMM_RECENT_KEY) == {}
    st = Store(bare)
    st.set_coverage("tape", {"spans": [[1, 2]], "slot": 9})
    st.close()
    assert tape_coverage(bare, "tape") == {"spans": [[1, 2]], "slot": 9}
    whole = write_tape(tmp_path / "whole.db", [trade(1, 100, 0, ts=DAY0 + 50), trade(2, 101, 0, ts=NEED)])
    assert tape_coverage(whole, "tape") == {"spans": [[DAY0, DAY0 + 2 * 86400]]}
    (run,) = tape_coverage(whole, AMM_RECENT_KEY)["runs"]
    assert (run["from"], run["to"], run["skipped"]) == (DAY0, DAY0 + 2 * 86400, []) and run["secs"] >= 1800
    assert run["slot_secs"] > 0


def test_launch_and_completion_rows(tmp_path):
    """A launch in the window is a create row (no wallet, no amounts, the standard starting curve, its slot, time and
    transaction); a completion in it a complete row (every amount and reserve zero). A coin's mayhem flag is its
    launch's, on every row of the coin, even when the launch is before the window; no launch on the tape: not mayhem.
    A launch with no curve trade in the window (the tape's launches hold LaunchLab coins too) gives no row."""
    rows = [
        trade(10, 50, 0, mint="A", user="Dev"),  # the create's own transaction: the developer's buy
        trade(11, 55, 3, mint="A"),
        trade(12, 60, 1, mint="A"),  # the buy that completes the curve
        trade(20, 70, 0, mint="B"),  # B was launched before the window
        trade(21, 80, 2, mint="B"),
        trade(30, 70, 1, mint="C"),  # C: no launch on the tape
        trade(40, 90, 0, mint="E"),
    ]
    elsewhere = trade(50, 95, 0, mint="LL", venue="launchlab")  # a LaunchLab coin: its trades are not the curve's
    launches = [
        launch("A", 50, 10, mayhem=True),
        launch("B", 5, 99, mayhem=True),
        launch("D", 2000, 98, mayhem=True),  # after the window: no row
        launch("E", 90, 97),
        launch("LL", 95, 50),
    ]
    done = [Completion("A", 60, 60, sig_of(12)), Completion("C", 2000, 2000, sig_of(31))]  # C's: after the window
    t = from_tape(write_tape(tmp_path / "tape.db", [*rows, elsewhere], launches, done), 10, 1000)
    assert list(t.mints) == ["A", "B", "C", "E"] and len(t) == len(rows) + 3
    mint = t.mints[t.m]
    (cr,) = np.flatnonzero(t.et == 0)[mint[t.et == 0] == "A"]
    assert (t.s[cr], t.ts[cr], t.sig[cr], t.wallets[t.w[cr]]) == (50, 50.0, _sig_id(sig_of(10)), "")
    assert (t.sol[cr], t.tok[cr], t.fee[cr], t.buy[cr]) == (0.0, 0.0, 0.0, False)
    assert (t.vs[cr], t.vt[cr], t.rs[cr], t.rt[cr]) == START
    assert sorted(mint[t.et == 0]) == ["A", "E"]
    (cp,) = np.flatnonzero(t.et == 2)
    assert (mint[cp], t.s[cp], t.ts[cp], t.sig[cp], t.wallets[t.w[cp]]) == ("A", 60, 60.0, _sig_id(sig_of(12)), "")
    assert (t.sol[cp], t.tok[cp], t.fee[cp], t.vs[cp], t.vt[cp], t.rs[cp], t.rt[cp]) == (0.0,) * 7
    assert completes(t) == {"A": 60}
    assert {str(x): bool(t.may[mint == x].all()) for x in t.mints} == {"A": True, "B": True, "C": False, "E": False}
    assert not t.may[(mint == "C") | (mint == "E")].any()
    # prep_curve puts the create first and the complete last in their slots; each joins its transaction
    p = prep_curve(t)
    ix = tx_index(p)
    a = np.flatnonzero(p.mints[p.m] == "A")
    assert list(p.et[a]) == [0, 1, 1, 1, 2]
    assert ix.tx[a[0]] == ix.tx[a[1]] and ix.tx[a[3]] == ix.tx[a[4]] and ix.tx[a[2]] != ix.tx[a[3]]


def test_mayhem_from_any_row():
    """A coin created on an earlier day has no create row, and on the tape its swaps show vs - rs = 30 SOL whatever
    its mode: its rows' may (the tape's launch flag, on every row of the coin) make it a mayhem coin, valued strictly
    (its mixed nets are its strict ones)."""

    def market(may: bool):
        c = Curve()
        c.start("B")  # created on an earlier day: no create row
        c.buy("B", 110, "L", 1e9)
        c.buy("B", 110, "O", 0.5e9)
        c.buy("B", 120, "P", 2e9)  # a later buy: the mixed reading is not the strict one
        t = c.trades()
        t.may[t.mints[t.m] == "B"] = may
        t = prep_curve(t)
        return copy_rows(day_copies(t, tx_index(t), set(), None, day=DAY))

    got = market(True)
    assert sorted(got) == [("B", 110, "A1"), ("B", 110, "C1"), ("B", 120, "A1"), ("B", 120, "C1")]
    for r in got.values():
        assert r["may"]
        assert (r["net02m"], r["net1m"], r["net2m"]) == (r["net02"], r["net1"], r["net2"])
    plain = market(False)[("B", 110, "C1")]
    assert not plain["may"] and abs(plain["net1m"] - plain["net1"]) > 1e-3


def test_a_mayhem_coin_without_its_real_sol_is_left_out(tmp_path):
    """A mayhem coin whose real SOL the tape did not record (NULL: rows written before 5 Dec) has its copies' nets null,
    strict and mixed alike (a mayhem coin's mixed nets are its strict ones): the choice rows leave them out, so the
    list and the paper never value them, and the paper's "no mixed net1" guard never meets one. The copies are still
    there, for the check to count apart. A mayhem coin whose real SOL is recorded is valued as from the vendor's
    files."""
    from snipetech.copylist.paper import paper_day
    from snipetech.copylist.rule import Listed, choice_rows

    c = Curve(end=None)
    for coin in ("X", "Y"):  # two mayhem coins, the same market
        c.create(coin, 100, may=True)
        c.buy(coin, 110, "L", 1e9)
        c.buy(coin, 110, "O", 0.5e9)
        c.buy(coin, 120, "P", 2e9)
    c.create("Z", 5000)  # the data runs past every sale (a coin with a curve trade: the tape reads its launch)
    c.buy("Z", 5000, "F", 0.1e9)
    vendor = c.trades()
    db = tape_from_trades(tmp_path / "tape.db", vendor, unrecorded=["Y"])
    tt = prep_curve(from_tape(db, DAY0, NEED))
    copies = day_copies(tt, tx_index(tt), set(), None, day=DAY)
    got = copy_rows(copies)
    tv = prep_curve(vendor)
    want = copy_rows(day_copies(tv, tx_index(tv), set(), None, day=DAY))
    nets = ("net02", "net1", "net2", "net02m", "net1m", "net2m")
    assert sorted(got) == sorted(want) == [(m, s, x) for m in "XY" for s in (110, 120) for x in ("A1", "C1")]
    for k, r in got.items():
        assert r["may"]
        if k[0] == "X":
            assert r == want[k], k
        else:
            assert all(r[n] is None for n in nets) and all(want[k][n] is not None for n in nets), k
    rows = choice_rows(copies)
    assert sorted(rows["mint"].to_pylist()) == ["X", "X"]
    paper = paper_day(copies, [Listed("L", 1, 0.1), Listed("P", 1, 0.1)], {})
    assert paper["copies"] == 2
    assert paper["sol_all"] == pytest.approx(
        got[("X", 110, "C1")]["net1m"] + got[("X", 120, "C1")]["net1m"] - 2 * 0.0503
    )


def test_an_emptied_mayhem_curve_is_priced(tmp_path):
    """A sale that empties a mayhem coin's curve leaves it no SOL. The recorder keeps that 0 (fix round 2), the reader
    takes it as rs = 0, not as a real SOL it lacks, and a copy that sells at that state is priced as from the vendor's
    files: its sale capped at 0 SOL, so each net is the whole stake and OKTech's fee lost. Not left out as unknown."""
    c = Curve(end=None)
    c.create("X", 100, may=True)
    c.buy("X", 110, "L", 1e9)  # the leader; his copies sell at 157 (C1) and 158 (A1)
    held = {"L": c.rows[-1][7]}
    c.buy("X", 110, "O", 0.5e9)
    held["O"] = c.rows[-1][7]
    c.sell("X", 130, "O", held["O"])
    c.sell("X", 130, "L", held["L"])  # every coin bought is sold back: the curve holds no SOL
    c.create("Z", 5000)  # the data runs past every sale
    c.buy("Z", 5000, "F", 0.1e9)
    vendor = c.trades()
    last = np.flatnonzero((vendor.mints[vendor.m] == "X") & (vendor.et == 1))[-1]
    assert abs(vendor.rs[last]) < 1e-3  # what the float sums leave
    vendor.rs[last] = 0.0  # the emptied curve, as the event says
    db = tape_from_trades(tmp_path / "tape.db", vendor)
    tt = prep_curve(from_tape(db, DAY0, NEED))
    x = np.flatnonzero((tt.mints[tt.m] == "X") & (tt.et == 1))[-1]
    assert tt.may[x] and tt.rs[x] == 0.0 and not np.isnan(tt.rs).any()
    got = copy_rows(day_copies(tt, tx_index(tt), set(), None, day=DAY))
    tv = prep_curve(vendor)
    want = copy_rows(day_copies(tv, tx_index(tv), set(), None, day=DAY))
    assert sorted(got) == sorted(want) == [("X", 110, "A1"), ("X", 110, "C1")]
    for k, r in got.items():
        assert r["may"] and r == want[k], k
        for size, tag in ((0.2, "02"), (1.0, "1"), (2.0, "2")):  # sold for 0 SOL: profit -size - OKT
            assert r[f"net{tag}"] == r[f"net{tag}m"] == pytest.approx(-size - OKT + PLACE * OKT, abs=1e-6), (k, tag)


def test_a_sale_before_the_pools_first_trade_sells_at_its_opening_state(tmp_path):
    """A coin's pool opens at its migration and is first traded later. A copy whose sale comes in between sells into
    the pool as it opened: amm_from_tape gives each pool an opening row (the pool before its first trade, at the
    migration's slot, as the vendor's create row), not the pool after its first trade."""
    c = Curve()
    c.create("A", 100)
    c.buy("A", 110, "L", 1e9)
    c.buy("A", 110, "O", 0.5e9)  # C1: behind O
    vs_j, vt_j = c.state["A"][0] / 1e9, c.state["A"][1]
    sig = c.buy("A", 120, "P", 1e9)  # completes the curve before the sale (C1 sells at 157, A1 at 158)
    c.complete("A", 120, sig=sig)
    t = prep_curve(c.trades())
    vs0, vt0, q, fee = 85_000_000_000, 2_600_000_000_000_000, 500_000_000, 1_250_000
    tok = vt0 - round(vt0 * vs0 / (vs0 + q))
    first = trade(7, 300, 0, mint="A", venue="amm", quote=q, base=tok, fee=fee, q_after=vs0 + q, b_after=vt0 - tok,
                  r_base_after=0, ts=DAY0 + 300)  # fmt: skip
    moved = Migration("A", "QA", 121, DAY0 + 121, sig_of(6))
    amm = amm_from_tape(write_tape(tmp_path / "tape.db", [first], migrations=[moved]), completes(t), DAY0, AMM_END)
    assert list(amm.et) == [0, 1] and list(amm.act) == [0, 1] and list(amm.s) == [121, 300]
    assert (amm.vt[0], amm.vs[0], amm.rs[0], amm.sol[0], amm.tok[0], amm.fee[0]) == (vt0, vs0, vs0, 0, 0, 0)
    assert (amm.sig[0], amm.ts[0], amm.wallets[amm.w[0]], amm.buy[0]) == (_sig_id(sig_of(6)), DAY0 + 121, "", False)
    got = copy_rows(day_copies(t, tx_index(t), set(), amm, day=DAY))
    s = 1 / (1 + CF)
    T = vt_j * s / (vs_j + s)
    sold = vs0 / 1e9 * T / (vt0 + T) * (1 - fee / (q + fee))  # less the pool's fee rate: its first trade's
    want = sold - 1 - OKT - PLACE * (sold - OKT)
    for land in ("C1", "A1"):
        r = got[("A", 110, land)]
        assert (r["grad"], r["grad_amm"]) == (True, True)
        assert r["net1"] == pytest.approx(want, abs=1e-6)


def _first_slot_missing_a_trade(slot=300) -> list:
    """Coin A's pool's first four trades, buys in one slot from 85 SOL and 2e14 coins, each paying a fee of 1/400 of
    its SOL; the tape misses the second (a trade the recorder did not catch), so the slot's chain breaks after it."""
    vs, vt, rows = 85_000_000_000, 200_000_000_000_000, []
    for k, q in enumerate([1_000_000_000, 2_000_000_000, 1_500_000_000, 700_000_000]):
        tok = vt - vt * vs // (vs + q)
        vs, vt = vs + q, vt - tok
        if k != 1:
            rows.append(trade(10 + k, slot, k + 1, mint="A", venue="amm", user=f"U{k}", quote=q, base=tok, fee=q // 400,
                              q_after=vs, b_after=vt, r_base_after=0, ts=DAY0 + slot))  # fmt: skip
    return rows


def test_a_sale_before_a_first_slot_missing_a_trade(tmp_path):
    """A copy's sale is due before the pool's first trade, and the tape misses a trade of that trade's slot, so the
    pool's chain breaks in its first slot. With the migration on the tape before that slot, the opening row has a slot
    of its own and the sale still sells on the opening state. With the migration in that slot, or none on the tape,
    the opening row shares it, and the sale sells as any sale due before a pool's first slot (copies._pool_sales:
    never before that slot): on the pool after the slot's last trade, the tape's (named risk 4). Before, the chain put
    the opening row after that last trade, and the sale sold on a pool that never was."""
    c = Curve()
    c.create("A", 100)
    c.buy("A", 110, "L", 1e9)
    c.buy("A", 110, "O", 0.5e9)  # C1: behind O
    vs_j, vt_j = c.state["A"][0] / 1e9, c.state["A"][1]
    sig = c.buy("A", 120, "P", 1e9)  # completes the curve before the sale (C1 sells at 157, A1 at 158)
    c.complete("A", 120, sig=sig)
    t = prep_curve(c.trades())
    rows = _first_slot_missing_a_trade()  # at slot 300, after the sale
    s = 1 / (1 + CF)
    T = vt_j * s / (vs_j + s)

    def net1(vs, vt):  # sold into the pool (vs, vt), less its fee rate: 1/401 of each trade's gross
        sold = vs / 1e9 * T / (vt + T) * (1 - 1 / 401)
        return sold - 1 - OKT - PLACE * (sold - OKT)

    opening, end = net1(85e9, 2e14), net1(rows[-1].q_after, rows[-1].b_after)
    for at, want in ((121, opening), (300, end), (None, end)):
        moved = [] if at is None else [Migration("A", "QA", at, DAY0 + at, sig_of(6))]
        amm = amm_from_tape(write_tape(tmp_path / f"tape{at}.db", rows, migrations=moved), completes(t), DAY0, AMM_END)
        got = copy_rows(day_copies(t, tx_index(t), set(), amm, day=DAY))
        for land in ("C1", "A1"):
            r = got[("A", 110, land)]
            assert (r["grad"], r["grad_amm"]) == (True, True)
            assert r["net1"] == pytest.approx(want, abs=1e-6), (at, land)


def _fixture_tape(path, completion=True, migration=None, extra=()):
    rows = pack_19nov()
    last = [r for r in rows if r.venue == "curve"][-1]  # the buy that completes the curve
    done = [Completion(last.mint, last.slot, last.ts, last.sig)] if completion else []
    moves = [Migration(last.mint, migration, last.slot, last.ts, last.sig)] if migration else []
    return write_tape(path, [*rows, *extra], completions=done, migrations=moves), rows


def test_tape_fixture_reads(tmp_path):
    """The 19 Nov tape fixture (one coin's graduation: 15 curve rows in four transactions of one block, then 31
    PumpSwap rows) reads into its 15 curve rows and the complete row, and its 31 PumpSwap rows."""
    db, rows = _fixture_tape(tmp_path / "tape.db")
    curve = sorted([r for r in rows if r.venue == "curve"], key=lambda r: (r.slot, r.pos, r.ev))
    amm = sorted([r for r in rows if r.venue == "amm"], key=lambda r: (r.slot, r.pos, r.ev))
    assert (len(curve), len(amm)) == (15, 31)
    t0, t1 = min(r.ts for r in rows), max(r.ts for r in rows) + 1
    t = from_tape(db, t0, t1)
    assert len(t) == 16 and int((t.et == 1).sum()) == 15 and int((t.et == 2).sum()) == 1
    sw = t.et == 1
    assert list(t.wallets[t.w[sw]]) == [r.user for r in curve]
    assert list(t.sig[sw]) == [_sig_id(r.sig) for r in curve]
    assert list(t.sol[sw]) == [r.quote for r in curve] and list(t.tok[sw]) == [r.base for r in curve]
    assert list(t.fee[sw]) == [r.fee for r in curve] and list(t.vs[sw]) == [r.q_after for r in curve]
    assert list(t.vt[sw]) == [r.b_after for r in curve] and list(t.rt[sw]) == [r.r_base_after for r in curve]
    assert list(t.rs[sw]) == [r.q_after - 30e9 for r in curve]
    mint = curve[0].mint
    assert completes(t) == {mint: curve[-1].slot}
    p = prep_curve(t)
    ix = tx_index(p)
    assert list(p.sig) == list(t.sig[np.r_[np.flatnonzero(sw), np.flatnonzero(~sw)]])  # nothing to re-order
    assert ix.tx[-1] == ix.tx[-2] and len(ix.tf) == 4  # four transactions; the complete joins the last one
    a = amm_from_tape(db, completes(t), t0, t1)
    assert isinstance(a, AmmTrades) and len(a) == 32 and list(a.o) == list(range(32))
    assert list(a.pools) == [mint] and list(a.mints) == [mint]  # no migration on the tape: the coin's own pool
    assert list(a.et) == [0] + [1] * 31 and not a.may.any() and a.vtA is None  # its opening row, then its trades
    # the opening row: no migration on the tape, so at the pool's first trade's slot (and time), before it
    first = amm[0]
    assert first.is_buy and first.ix == "post_complete_buy"
    assert (a.s[0], a.ts[0], a.sig[0], a.act[0], a.buy[0], a.wallets[a.w[0]]) == (first.slot, first.ts, 0, 0, False, "")
    assert (a.sol[0], a.tok[0], a.fee[0]) == (0, 0, 0)
    b = a.take(np.arange(1, 32))
    assert list(b.sig) == [_sig_id(r.sig) for r in amm]
    assert list(b.tok) == [r.base for r in amm] and list(b.fee) == [r.fee for r in amm]
    assert list(b.act) == [1 if r.is_buy else 2 for r in amm] and list(b.buy) == [r.is_buy for r in amm]
    # what the trader paid on a buy, or got on a sale: the vendor's convention, so the fee rate is fee over the gross
    assert list(b.sol) == [r.quote + r.fee if r.is_buy else r.quote - r.fee for r in amm]
    # the pool before each row: the row before's after; before the first (a buy), its own after less its trade, which
    # the opening row holds as well
    assert (a.vt[0], a.vs[0]) == (b.vt[0], b.vs[0]) == (first.b_after + first.base, first.q_after - first.quote)
    assert list(b.vt[1:]) == [r.b_after for r in amm[:-1]] and list(b.vs[1:]) == [r.q_after for r in amm[:-1]]
    np.testing.assert_array_equal(a.rs, a.vs)
    assert list(b.wallets[b.w]) == [r.user for r in amm]
    # the coin's PumpSwap rows from its complete to POOL_SLOTS after it, and inside the time window (each read with
    # its opening row)
    end = curve[-1].slot
    assert len(amm_from_tape(db, {mint: end + 1}, t0, t1)) == 31  # the pool's first buy is in the complete's slot
    assert len(amm_from_tape(db, {mint: end - 6000}, t0, t1)) == 2  # its complete + 6000 slots: that buy alone
    assert len(amm_from_tape(db, completes(t), t0, max(r.ts for r in amm))) == 29  # the last second's 3 rows out


def test_amm_from_tape_gives_back_the_tape(tmp_path):
    """prep_amm on amm_from_tape gives back the tape's own pool after each trade (b_after, q_after) on every trade but
    each pool's last, whose after prep_amm computes by constant product, short of the pool's fee; a pool's opening row
    (the pool before its first trade, at the migration's slot) changes nothing. The pool is the coin's migration pool,
    else the coin itself. Nothing to read: an empty table."""
    pool_n = [
        trade(1, 471417970, 5, mint="N", venue="amm", quote=10**9, base=10**12, fee=10**7, q_after=8 * 10**10,
              b_after=10**14, r_base_after=0),
        trade(2, 471417980, 1, mint="N", venue="amm", buy=False, quote=10**8, base=10**11, fee=10**6,
              q_after=79_900_100_000, b_after=10**14 + 10**11, r_base_after=0),
    ]  # fmt: skip
    db, rows = _fixture_tape(tmp_path / "tape.db", migration="Pool1111", extra=pool_n)
    amm = sorted([r for r in rows if r.venue == "amm"], key=lambda r: (r.slot, r.pos, r.ev))
    mint = amm[0].mint
    done = [r for r in rows if r.venue == "curve"][-1]  # the buy that completes the curve, and the migration's
    t0, t1 = 0, 2 * 10**9
    a = amm_from_tape(db, {mint: amm[0].slot, "N": 471417960, "Gone": 5}, t0, t1)
    assert sorted(a.pools.tolist()) == ["N", "Pool1111"] and len(a) == 35  # 33 trades, an opening row a pool
    assert set(a.pools[a.p[a.mints[a.m] == mint]]) == {"Pool1111"} and set(a.pools[a.p[a.mints[a.m] == "N"]]) == {"N"}
    b = prep_amm(a)
    on = b.pools[b.p] == "Pool1111"
    sw = on & (b.et == 1)
    op = np.flatnonzero(on)[0]  # the pool's first row: its opening row, at the migration (in its first trade's slot)
    assert (b.et[op], b.s[op], b.ts[op], b.sig[op]) == (0, done.slot, done.ts, _sig_id(done.sig))
    opening = (amm[0].b_after + amm[0].base, amm[0].q_after - amm[0].quote)  # the pool before its first trade
    assert (b.vt[op], b.vs[op]) == (b.vtA[op], b.vsA[op]) == opening
    assert list(b.sig[sw]) == [_sig_id(r.sig) for r in amm]  # nothing re-ordered
    assert list(b.vtA[sw][:-1]) == [r.b_after for r in amm[:-1]]
    assert list(b.vsA[sw][:-1]) == [r.q_after for r in amm[:-1]]
    assert b.vtA[sw][-1] == amm[-1].b_after and b.vsA[sw][-1] < amm[-1].q_after  # the last: the fee left out
    n = b.pools[b.p] == "N"
    assert list(b.et[n]) == [0, 1, 1] and b.s[n][0] == 471417970  # no migration: at its first trade's slot
    assert list(b.vtA[n][:2]) == [10**14 + 10**12, 10**14] and list(b.vsA[n][:2]) == [79 * 10**9, 8 * 10**10]
    assert b.fr[sw][0] == pytest.approx(amm[0].fee / (amm[0].quote + amm[0].fee)) == b.fr[op]
    for nothing in ({"Gone": 5}, {}):
        e = amm_from_tape(db, nothing, t0, t1)
        assert isinstance(e, AmmTrades) and len(e) == 0 and len(e.pools) == 0


def test_a_first_slot_missing_a_trade_keeps_the_opening_row_first(tmp_path, caplog):
    """The pool's opening row shares its first trade's slot (no migration on the tape, or one in that slot), and the
    tape misses a trade of that slot, so the chain breaks there. prep_amm still puts the opening row first and the
    trades in the tape's order: every trade's after but the pool's last is the tape's, and the last one's is too, by
    constant product (named risk 4). Before, the opening row (its before equal to its after) was never a chain head:
    the slot started at its last trade, which took the opening state as its after."""
    rows = _first_slot_missing_a_trade()
    for moved in ([], [Migration("A", "QA", 300, DAY0 + 300, sig_of(6))]):
        db = write_tape(tmp_path / f"tape{len(moved)}.db", rows, migrations=moved)
        caplog.clear()
        with caplog.at_level(logging.INFO, logger="snipetech.copylist.curve"):
            b = prep_amm(amm_from_tape(db, {"A": 290}, DAY0, AMM_END))
        assert "amm chain: suspect blocks 1, re-ordered 0" in caplog.text  # the chain breaks; nothing moves
        assert list(b.et) == [0, 1, 1, 1] and list(b.s) == [300] * 4  # the opening row first, in that slot
        assert list(b.sig[1:]) == [_sig_id(r.sig) for r in rows]  # the trades in the tape's order
        assert (b.vt[0], b.vs[0]) == (b.vtA[0], b.vsA[0]) == (2e14, 85e9)  # the pool before its first trade
        assert list(b.vtA[1:]) == [r.b_after for r in rows]
        assert list(b.vsA[1:3]) == [r.q_after for r in rows[:2]] and b.vsA[3] == pytest.approx(rows[2].q_after)


def _by_key(table):
    key = ("wallet", "mint", "slot", "landing")
    return {tuple(r[k] for k in key): r for r in table.to_pylist()}


def test_tape_round_trip_of_the_fixture(tmp_path):
    """The fixture slice written as a tape (tests/copylist_tape.vendor_twin: rulings 1b and 3 inverted, the real SOL
    as the recorder keeps it, each pool's migration at its create row) reads back into the vendor reader's table, and
    into the same copies, every column of every copy: standard coins, coins sold on their pool, mayhem coins. This
    checks the plumbing (order, transactions, creates, completes, pools); the tape's own field meanings are checked on
    real data."""
    curve, amm = FIX / "pfd_slice.parquet", FIX / "amm_slice.parquet"
    db = tape_from_vendor(tmp_path / "tape.db", [curve], [amm])
    tv = prep_curve(from_pumpfundata([curve]))
    tt = prep_curve(from_tape(db, DAY0, NEED))
    assert len(tt) == len(tv) and list(tt.mints) == list(tv.mints) and list(tt.wallets) == list(tv.wallets)
    for col in ("m", "s", "sig", "et", "buy", "sol", "tok", "fee", "vs", "vt", "rs", "rt", "ts", "cid"):
        np.testing.assert_array_equal(getattr(tt, col), getattr(tv, col), err_msg=col)
    np.testing.assert_array_equal(tt.w[tv.et != 2], tv.w[tv.et != 2])  # the vendor's complete rows name the buyer
    may = np.zeros(len(tv.mints), bool)
    may[tv.m[tv.may]] = True  # the vendor flags a coin's create row only
    np.testing.assert_array_equal(tt.may, may[tt.m])
    odd = np.zeros(len(tv.mints), bool)
    odd[tv.m[(tv.et == 1) & (np.abs(tv.vs - tv.rs - 30e9) > 1e6)]] = True
    assert (odd == may).all() and may.sum() == 4  # the slice's mayhem coins: their swaps' vs - rs wander
    want = day_copies(tv, tx_index(tv), set(), amm_from_pumpfundata([amm], completes(tv)), day=DAY)
    got = day_copies(tt, tx_index(tt), set(), amm_from_tape(db, completes(tt), DAY0, AMM_END), day=DAY)
    assert got.schema == want.schema and got.schema.metadata == want.schema.metadata
    w, g = _by_key(want), _by_key(got)
    assert set(g) == set(w) and len(w) == want.num_rows == got.num_rows == 634
    # Four copies sold on their pool before its first trade sell on the pool as it opened, the vendor's create row,
    # the tape's opening row (before ruling 3 of the fix round they sold after that trade: 76.08 SOL of pool for
    # 86.04). Both pools' first trade is a sale, and the tape's pool before its first trade is that trade's after less
    # its quote, which leaves out the 0.2 % of it the pool keeps (its LP fee: 1.7 and 2.3 thousandths of a SOL): those
    # copies come out 0.0001 SOL apart.
    opened_on_a_sale = {(w_, m, s, x) for w_, m, s in (
        ("9cLt8eSSJcbnLWip9Q1sgnCnr8X39sWLkwufzj2Z1CrL", "CTVXGDLioK1hnAkFbFmUEgJTXWpD3C9tNjtSg6WTpump", 471880338),
        ("osiRisRUePExGbh3o8SB5iJMAGz3Fj5LPgS5GU7G55w", "FNkSgW99sP9GRvgd9XmBiU2q17MsAp6oyYNkpqVGpump", 471842957),
    ) for x in ("A1", "C1")}  # fmt: skip
    kinds = {"plain": 0, "grad": 0, "may": 0}
    for k, r in w.items():
        kinds["may" if r["may"] else "grad" if r["grad"] else "plain"] += 1
        if k in opened_on_a_sale:
            assert r["grad_amm"] and {c: v for c, v in g[k].items() if not c.startswith("net")} == {
                c: v for c, v in r.items() if not c.startswith("net")
            }, k
            assert all(abs(g[k][c] - v) < 1e-4 for c, v in r.items() if c.startswith("net")), k
        else:
            assert g[k] == r, k
    assert kinds == {"plain": 544, "grad": 74, "may": 16}


@pytest.fixture
def env(tmp_path):
    """A data dir whose hourly copy (snipetech.ro.db) is the fixture slice written as a tape, its last trade at 21 Nov
    01:00 sharp (the day is covered), its coverage records whole over 20 and 21 Nov, and the slice laid out as the
    vendor's files of a whole day (tests/copylist_tape.vendor_files)."""
    data = tmp_path / "data"
    data.mkdir()
    last = trade(1, 471950000, 0, mint="Later", ts=NEED)  # outside the curve window [D 00:00, D+1 01:00)
    tape_from_vendor(data / "snipetech.ro.db", [FIX / "pfd_slice.parquet"], [FIX / "amm_slice.parquet"], [last])
    pfd = vendor_files(tmp_path / "pfd", DAY.isoformat())
    return {
        "db": str(data / "snipetech.db"),
        "ro": data / "snipetech.ro.db",
        "pfd": str(pfd),
        "root": data / "copylist",
    }


def run(env, capsys, *argv, ok=0):
    code = cli.main(["--db", env["db"], "copylist", *argv])
    cap = capsys.readouterr()
    assert code == ok, cap.err
    return cap


def _hour(h: int) -> str:
    return datetime.fromtimestamp(DAY0 + 3600 * h, UTC).strftime("%Y-%m-%d %H:00")


def test_build_from_tape(env, capsys):
    out = json.loads(run(env, capsys, "build", "--day", "2026-11-20", "--source", "tape", "--json").out)
    ro = env["ro"]
    assert out["source"] == "tape" and out["tape"]["path"] == str(ro)  # the hourly copy next to the database
    assert out["tape"]["last_trade_ts"] == NEED and out["tape"]["last_trade"] == "2026-11-21 01:00:00 UTC"
    t = prep_curve(from_tape(ro, DAY0, NEED))
    want = day_copies(t, tx_index(t), set(), amm_from_tape(ro, completes(t), DAY0, AMM_END), day=DAY)
    got = store.read_copies(env["root"], DAY)
    assert got.num_rows == want.num_rows == out["copies_rows"] == 634 and got.to_pylist() == want.to_pylist()
    assert store.read_counts(env["root"], DAY) is not None and out["curve_rows"] == len(t) == 3872
    assert out["left_out_data_end"] == 0 and out["companion_days"] == []
    # the hours of the day with no curve trade on the tape are named (a recorder gap), the others read
    raw = pq.read_table(FIX / "pfd_slice.parquet")
    ts = raw.filter(pc.equal(raw["event_type"], "swap"))["timestamp"].to_numpy()
    seen = set(((ts - DAY0) // 3600).astype(int).tolist())
    assert out["hours"]["curve"]["read"] == [_hour(h) for h in range(25) if h in seen]
    assert out["hours"]["curve"]["missing"] == [_hour(h) for h in range(25) if h not in seen]
    assert "2026-11-21 00:00" in out["hours"]["curve"]["missing"] and len(out["hours"]["curve"]["read"]) > 10
    text = run(env, capsys, "build", "--day", "2026-11-20", "--source", "tape").out
    assert str(ro) in text and "2026-11-21 00:00" in text and "2026-11-21 01:00:00 UTC" in text
    # --db names another file; the same copies
    other = env["root"].parent / "elsewhere.db"
    shutil.copy(ro, other)
    ro.unlink()
    again = json.loads(run(env, capsys, "build", "--day", "2026-11-20", "--source", "tape", "--db", str(other),
                           "--json").out)  # fmt: skip
    assert again["tape"]["path"] == str(other) and store.read_copies(env["root"], DAY).to_pylist() == want.to_pylist()


def test_build_refuses_an_uncovered_day(env, capsys):
    short = write_tape(env["root"].parent / "short.db", [trade(1, 100, 0, ts=NEED - 1)])  # ends 21 Nov 00:59:59
    cap = run(env, capsys, "build", "--day", "2026-11-20", "--source", "tape", "--db", str(short), ok=2)
    assert "2026-11-21 00:00" in cap.err and "2026-11-21 01:00" in cap.err and str(short) in cap.err
    assert not env["root"].exists()
    cap = run(env, capsys, "build", "--day", "2026-11-21", "--source", "tape", ok=2)  # the copy ends 21 Nov 01:00
    assert "2026-11-21 01:00" in cap.err and "2026-11-22 01:00" in cap.err
    empty = write_tape(env["root"].parent / "empty.db")
    assert "no trade" in run(env, capsys, "build", "--day", "2026-11-20", "--source", "tape", "--db", str(empty),
                             ok=2).err  # fmt: skip
    missing = env["root"].parent / "none.db"
    assert str(missing) in run(env, capsys, "build", "--day", "2026-11-20", "--source", "tape", "--db", str(missing),
                               ok=2).err  # fmt: skip
    env["ro"].unlink()  # no hourly copy: named, never the live database instead
    assert str(env["ro"]) in run(env, capsys, "build", "--day", "2026-11-20", "--source", "tape", ok=2).err
    assert not env["root"].exists() and not missing.exists()


def test_build_refuses_a_pruned_day(env, capsys):
    """The file's prune record says where the recorder has cut the tape (live.PRUNE_KEY's cutoff, since 5 Dec): a day
    whose 00:00 UTC is before it is no longer whole there, so its build is refused (exit 2, nothing written) with the
    cut's hour named, and `copylist check` refuses it too. A day starting at the cutoff builds; a file with no cutoff
    (no prune record, or one written before 5 Dec) builds as before (test_build_from_tape)."""
    from snipetech import live as L
    from snipetech.copylist.frame import tape_cutoff

    def prune_record(data):
        st = Store(env["ro"])
        st.set_coverage(L.PRUNE_KEY, data)
        st.close()

    assert tape_cutoff(env["ro"]) is None  # no prune record
    prune_record({"walked": DAY0, "pruned": DAY0})  # the record of the code before
    assert tape_cutoff(env["ro"]) is None
    prune_record({"walked": DAY0, "pruned": DAY0, "cutoff": DAY0 + 3659})  # cut at 20 Nov 01:00:59
    assert tape_cutoff(env["ro"]) == DAY0 + 3659
    cap = run(env, capsys, "build", "--day", "2026-11-20", "--source", "tape", ok=2)
    assert "2026-11-20 01:00" in cap.err and str(env["ro"]) in cap.err and "2026-11-20" in cap.err
    assert not env["root"].exists()
    cap = run(env, capsys, "check", "--day", "2026-11-20", "--pfd-dir", env["pfd"], ok=2)
    assert "2026-11-20 01:00" in cap.err and str(env["ro"]) in cap.err
    assert not env["root"].exists()
    prune_record({"cutoff": DAY0})  # the day starts at the cut: whole
    out = json.loads(run(env, capsys, "build", "--day", "2026-11-20", "--source", "tape", "--json").out)
    assert out["copies_rows"] == 634


def _cover(path, spans=None, runs=None):
    """Rewrite the tape file's coverage records: `tape` (the recorder's gap-free spans), `tape:amm_recent` (its runs)."""
    st = Store(path)
    if spans is not None:
        st.set_coverage("tape", {"spans": spans})
    if runs is not None:
        st.set_coverage(AMM_RECENT_KEY, {"runs": runs})
    st.close()


def _build_tape(env, capsys, *more, ok=0):
    cap = run(env, capsys, "build", "--day", "2026-11-20", "--source", "tape", *more, "--json", ok=ok)
    return json.loads(cap.out) if ok == 0 else cap


HOLE = (DAY0 + 5 * 3600 + 1800, DAY0 + 5 * 3600 + 2400)  # 20 Nov 05:30-05:40


def test_a_hole_in_the_tape_leaves_its_copies_out(env, capsys):
    """A 10-minute hole in the recorder's spans (20 Nov 05:30-05:40): the copies whose stretch (the leader's block
    time to our sale's) touches it are left out, the rest are the copies of the same tape without the hole; the
    copies' metadata says what is missing, and the day is partial."""
    _build_tape(env, capsys)
    whole = store.read_copies(env["root"], DAY)
    assert whole.num_rows == 634 and whole.schema.metadata[b"left_out_gap"] == b"0"
    a, b = HOLE
    _cover(env["ro"], spans=[[DAY0 - 3600, a], [b, AMM_END]])
    out = _build_tape(env, capsys)
    st = stretches(prep_curve(from_tape(env["ro"], DAY0, NEED)), whole)
    gone = {k for k, (s, e) in st.items() if a <= e and b >= s}
    assert len(gone) == 10 and out["left_out_gap"] == 10 and out["left_out_amm_gap"] == 0
    assert out["uncovered_secs"] == 600 and out["amm_uncovered_secs"] == 0 and out["holes"] == [[a, b]]
    got = store.read_copies(env["root"], DAY)
    assert out["copies_rows"] == 624 and got.to_pylist() == [r for r in whole.to_pylist() if copy_key(r) not in gone]
    meta = got.schema.metadata
    assert (meta[b"left_out_gap"], meta[b"left_out_amm_gap"], meta[b"uncovered_secs"]) == (b"10", b"0", b"600")
    assert json.loads(meta[b"holes"]) == [[a, b]] and meta[b"left_out_data_end"] == b"0"
    text = run(env, capsys, "build", "--day", "2026-11-20", "--source", "tape").out
    assert "2026-11-20 05:30:00 to 2026-11-20 05:40:00" in text and "10" in text


def test_a_tape_missing_more_than_an_hour_is_refused(env, capsys):
    """Spans that miss 61 minutes of the day (05:00-05:31 and 10:00-10:30): refused before a lab slot, nothing written,
    the total and the holes named. A tape with no `tape` record holds nothing whole: refused the same way. Holes past
    the day (in the next day's first hour, which the build also reads) do not count toward the hour."""
    h1, h2 = [DAY0 + 5 * 3600, DAY0 + 5 * 3600 + 1860], [DAY0 + 10 * 3600, DAY0 + 10 * 3600 + 1800]
    _cover(env["ro"], spans=[[DAY0 - 3600, h1[0]], [h1[1], h2[0]], [h2[1], AMM_END]])
    cap = _build_tape(env, capsys, ok=2)
    assert "3660" in cap.err and str(env["ro"]) in cap.err and len(cap.err.strip().splitlines()) == 1
    assert "2026-11-20 05:00:00 to 2026-11-20 05:31:00" in cap.err
    assert "2026-11-20 10:00:00 to 2026-11-20 10:30:00" in cap.err and not env["root"].exists()
    cap = run(env, capsys, "check", "--day", "2026-11-20", "--pfd-dir", env["pfd"], ok=2)  # check refuses it too
    assert "3660" in cap.err and not env["root"].exists()
    bare = write_tape(env["root"].parent / "bare.db", [trade(1, 100, 0, ts=DAY0 + 50), trade(2, 101, 0, ts=NEED)],
                      spans=None)  # fmt: skip
    cap = _build_tape(env, capsys, "--db", str(bare), ok=2)
    assert "86400" in cap.err and "no `tape` coverage record" in cap.err and str(bare) in cap.err
    assert "2026-11-20 00:00:00 to 2026-11-21 00:00:00" in cap.err and not env["root"].exists()
    # 61 minutes missing from 21 Nov 00:00 on: past the day, so it is built; the hole is recorded all the same
    _cover(env["ro"], spans=[[DAY0 - 3600, NEED - 3600], [NEED + 60, AMM_END]])
    out = _build_tape(env, capsys)
    assert out["uncovered_secs"] == 0 and out["holes"] == [[NEED - 3600, NEED]]
    # by hand, --max-hole-secs raises the bar for the tape as for the files: the 61 minutes build as partial
    _cover(env["ro"], spans=[[DAY0 - 3600, h1[0]], [h1[1], h2[0]], [h2[1], AMM_END]])
    refused = _build_tape(env, capsys, "--max-hole-secs", "3659", ok=2)
    assert "3660" in refused.err and "more than the 3659 s" in refused.err
    assert store.read_copies(env["root"], DAY).schema.metadata[b"uncovered_secs"] == b"0"  # the build before, kept
    out = _build_tape(env, capsys, "--max-hole-secs", "3660")
    assert out["uncovered_secs"] == 3660 and out["holes"] == [h1, h2] and out["max_hole_secs"] == 3660


def test_a_pumpswap_skip_leaves_a_graduated_copy_out(env, capsys):
    """A `tape:amm_recent` run whose skipped stretch covers the sale of the day's first graduated copy (coin
    Cso97i..., its copies sold 20 Nov 05:38:40 by the slice's next slot): its PumpSwap stretch, from its coin's first
    complete slot to its sale + 1 s, is not covered, so it is left out (left_out_amm_gap); the graduated copies of the
    other coins, inside the run and clear of the stretch, are kept."""
    _build_tape(env, capsys)
    whole = store.read_copies(env["root"], DAY)
    t = prep_curve(from_tape(env["ro"], DAY0, NEED))
    done, at, st = completes(t), block_times(t), stretches(t, whole)
    grads = [r for r in whole.to_pylist() if r["grad"]]
    pick = min(grads, key=lambda r: (r["ts"], copy_key(r)))
    sale = st[copy_key(pick)][1]
    skip = [sale - 5, sale + 5]
    _cover(env["ro"], runs=[{"run": "r", "from": DAY0 - 3600, "to": AMM_END, "secs": 2 * 86400, "skipped": [skip],
                             "slot_secs": 0.2145}])  # fmt: skip
    out = _build_tape(env, capsys)
    gone = {copy_key(r) for r in grads if at(done[r["mint"]]) <= skip[1] and skip[0] <= st[copy_key(r)][1] + 1.0}
    assert copy_key(pick) in gone and len(gone) == 2 and len(grads) == 76
    assert out["left_out_amm_gap"] == 2 and out["left_out_gap"] == 0 and out["amm_uncovered_secs"] == 10
    assert out["uncovered_secs"] == 0 and out["holes"] == []
    got = store.read_copies(env["root"], DAY)
    assert got.to_pylist() == [r for r in whole.to_pylist() if copy_key(r) not in gone]
    assert sum(r["grad"] for r in got.to_pylist()) == 74


def test_check_leaves_out_what_either_side_left_out(env, capsys):
    """check compares what both sources hold whole: a copy either side left out for a gap is taken out of both sides
    before the comparison, and each side's counts are reported."""
    a, b = HOLE
    _cover(env["ro"], spans=[[DAY0 - 3600, a], [b, AMM_END]])  # the tape: a 10-minute hole, 10 copies
    out = json.loads(run(env, capsys, "check", "--day", "2026-11-20", "--pfd-dir", env["pfd"], "--json").out)
    assert (out["pfd"]["left_out_gap"], out["tape"]["left_out_gap"]) == (0, 10)
    assert (out["pfd"]["uncovered_secs"], out["tape"]["uncovered_secs"]) == (0, 600)
    assert (out["pfd"]["copies_rows"], out["tape"]["copies_rows"], out["left_out_before_compare"]) == (634, 624, 10)
    c = out["compare"]
    assert (c["rows_a"], c["rows_b"], c["matched"], c["only_a"], c["only_b"]) == (624, 624, 624, 0, 0)
    text = run(env, capsys, "check", "--day", "2026-11-20", "--pfd-dir", env["pfd"]).out
    assert "left out" in text and "10" in text
    # the other way round: the files miss 05:00-06:00 (16 copies), the tape is whole
    _cover(env["ro"], spans=[[DAY0 - 3600, AMM_END]])
    (Path(env["pfd"]) / "pump_fun" / "pump_fun_2026-11-20_05.parquet").unlink()
    out = json.loads(run(env, capsys, "check", "--day", "2026-11-20", "--pfd-dir", env["pfd"], "--json").out)
    assert (out["pfd"]["left_out_gap"], out["tape"]["left_out_gap"], out["left_out_before_compare"]) == (16, 0, 16)
    c = out["compare"]
    assert (c["rows_a"], c["rows_b"], c["matched"], c["only_a"], c["only_b"]) == (618, 618, 618, 0, 0)


def test_a_tape_file_sqlite_cannot_read_is_named(env, capsys):
    """A --db file SQLite cannot read as a tape is a one-line refusal naming it (exit 2, nothing written), in build and
    in check: not a database, no trades table, no coverage table, an index a query names missing (the curve's
    trades_ts, the PumpSwap side's trades_mint)."""
    folder = env["root"].parent
    junk = folder / "junk.db"
    junk.write_bytes(b"not a database " * 100)
    no_trades = folder / "no_trades.db"
    with contextlib.closing(sqlite3.connect(no_trades)) as con:
        con.execute("CREATE TABLE coverage (key TEXT PRIMARY KEY, data TEXT NOT NULL, updated INTEGER)")

    def changed(name, sql):
        path = folder / name
        shutil.copy(env["ro"], path)
        with contextlib.closing(sqlite3.connect(path)) as con:
            con.execute(sql)
            con.commit()
        return path

    cases = [
        (junk, "not a database"),
        (no_trades, "trades"),
        (changed("no_coverage.db", "DROP TABLE coverage"), "coverage"),
        (changed("no_ts_index.db", "DROP INDEX trades_ts"), "trades_ts"),
        (changed("no_mint_index.db", "DROP INDEX trades_mint"), "trades_mint"),
    ]
    for path, words in cases:
        for argv in (("build", "--source", "tape"), ("check", "--pfd-dir", env["pfd"])):
            cap = run(env, capsys, *argv, "--day", "2026-11-20", "--db", str(path), ok=2)
            lines = cap.err.strip().splitlines()
            assert len(lines) == 1 and str(path) in lines[0] and words in lines[0], cap.err
    assert not env["root"].exists()


def test_only_sqlites_refusal_of_the_file_is_a_refusal(tmp_path):
    """The tape opener turns SQLite's refusal of the file into a ValueError naming it; a mistake in the reader's own
    SQL (ProgrammingError) and any other error keep their own type, and their traceback."""
    from snipetech.copylist.frame import _tape

    path = write_tape(tmp_path / "tape.db")
    with pytest.raises(ValueError, match=f"{path}.*no such table: absent"), _tape(path) as con:
        con.execute("SELECT * FROM absent")
    with pytest.raises(sqlite3.ProgrammingError), _tape(path) as con:
        con.execute("SELECT ?", ())
    with pytest.raises(KeyError), _tape(path):
        raise KeyError("a bug elsewhere")


def _copies(rows) -> pa.Table:
    w, m, s, land, n, g, y = zip(*rows)
    return pa.table(
        {
            "wallet": list(w),
            "mint": list(m),
            "slot": pa.array(s, pa.int64()),
            "landing": list(land),
            "net1": pa.array(n, pa.float32()),
            "grad": list(g),
            "may": list(y),
        }
    )


def test_check_reports_matches_and_misses(env, capsys, monkeypatch):
    a = _copies(
        [
            ("W1", "M1", 10, "C1", 0.5, False, False),  # only in a
            ("W2", "M1", 10, "C1", 0.25, False, False),  # 0.25 apart
            ("W2", "M1", 10, "A1", 0.1, False, False),  # 0.0004 apart: the same
            ("W3", "M2", 20, "C1", -0.1, False, False),  # 0.6 apart: the largest
            ("W4", "M3", 30, "C1", 0.3, True, False),  # graduated (on one side is enough)
            ("W5", "M4", 40, "C1", 0.2, False, True),  # a mayhem coin
            ("W6", "M5", 50, "C1", None, False, False),  # priced on one side only
        ]
    )
    b = _copies(
        [
            ("W2", "M1", 10, "C1", 0.0, False, False),
            ("W2", "M1", 10, "A1", 0.1004, False, False),
            ("W3", "M2", 20, "C1", 0.5, False, False),
            ("W4", "M3", 30, "C1", 0.1, False, False),
            ("W5", "M4", 40, "C1", 0.2, False, True),
            ("W6", "M5", 50, "C1", 0.05, False, False),
            ("W7", "M6", 60, "A1", 0.0, False, False),  # only in b
        ]
    )
    r = compare(a, b, top=2)
    json.dumps(r)  # plain Python types
    assert (r["rows_a"], r["rows_b"], r["matched"], r["only_a"], r["only_b"]) == (7, 7, 6, 1, 1)
    assert r["examples_only_a"] == [["W1", "M1", 10, "C1"]] and r["examples_only_b"] == [["W7", "M6", 60, "A1"]]
    plain, grad, may = (r["groups"][k] for k in ("plain", "grad", "may"))
    assert (plain["rows"], plain["net1_differ"], plain["net1_null_one_side"]) == (4, 3, 1)
    assert [x["key"] for x in plain["top"]] == [["W6", "M5", 50, "C1"], ["W3", "M2", 20, "C1"]]  # null first
    assert plain["top"][0]["a"] is None and plain["top"][0]["b"] == pytest.approx(0.05)
    top = plain["top"][1]
    assert (top["a"], top["b"], top["diff"]) == (pytest.approx(-0.1), pytest.approx(0.5), pytest.approx(-0.6))
    assert (grad["rows"], grad["net1_differ"], [x["key"] for x in grad["top"]]) == (1, 1, [["W4", "M3", 30, "C1"]])
    assert (may["rows"], may["net1_differ"], may["top"]) == (1, 0, [])
    same = compare(a, a)
    assert same["matched"] == 7 and same["only_a"] == same["only_b"] == 0
    assert all(g["net1_differ"] == 0 and g["top"] == [] for g in same["groups"].values())
    many = compare(_copies([(f"V{i}", "M", i, "C1", 0.0, False, False) for i in range(8, 0, -1)]), b)
    assert many["only_a"] == 8 and many["examples_only_a"] == [[f"V{i}", "M", i, "C1"] for i in range(1, 6)]
    # the command: both readers' copies of the day with the same companions, under one lab slot; nothing written
    held = []

    @contextlib.contextmanager
    def fake_lock(data_dir, *a, **k):
        held.append(Path(data_dir))
        yield None

    monkeypatch.setattr(ll, "lab_lock", fake_lock)
    # a companion pair of the slice's wallets (the follower's buy right behind the leader's moves one plain copy)
    lead, follow = "CYJ21gMngPJeEZLYMiQbMLYxjJXeg42ebe9ZWhEhwjiM", "4EgokYuqZZJU1nZe5BDREfrmPUNDnA1S6GUfTUQEQymz"
    pairs = DayCounts(np.array([lead]), np.array([follow]), np.array([9]), np.array([lead]), np.array([9]))
    store.write_counts(env["root"], date(2026, 11, 19), pairs)
    out = json.loads(run(env, capsys, "check", "--day", "2026-11-20", "--pfd-dir", env["pfd"], "--json").out)
    assert held == [Path(env["db"]).resolve().parent]
    assert out["a"] == "pfd" and out["b"] == "tape" and out["companion_days"] == ["2026-11-19"]
    assert out["companion_pairs"] == 1  # the same pair on both sides: a copy it moves matches
    assert out["pfd"]["curve_rows"] == out["tape"]["curve_rows"] == 3872
    assert out["pfd"]["copies_rows"] == out["tape"]["copies_rows"] == 634 and out["tape"]["path"] == str(env["ro"])
    c = out["compare"]
    assert (c["matched"], c["only_a"], c["only_b"]) == (634, 0, 0)
    assert {k: g["rows"] for k, g in c["groups"].items()} == {"plain": 544, "grad": 74, "may": 16}
    # the same nets in every group: the recorded real SOL prices the mayhem coins, the opening rows the pools
    assert all(g["net1_differ"] == g["net1_null_one_side"] == 0 for g in c["groups"].values())
    assert sorted(p.name for p in env["root"].iterdir()) == ["pairs_2026-11-19.parquet"]  # nothing written
    text = run(env, capsys, "check", "--day", "2026-11-20", "--pfd-dir", env["pfd"]).out
    assert "634" in text and "only" in text and not text.lstrip().startswith("{")
    assert cli.batch_name("copylist", "check") == "copylist check" in cli.BATCH_COMMANDS
    # the same coverage rules as build: an uncovered tape, or no curve file, is refused
    short = write_tape(env["root"].parent / "short.db", [trade(1, 100, 0, ts=NEED - 1)])
    cap = run(env, capsys, "check", "--day", "2026-11-20", "--pfd-dir", env["pfd"], "--db", str(short), ok=2)
    assert "2026-11-21 01:00" in cap.err and str(short) in cap.err
    assert "pump_fun" in run(env, capsys, "check", "--day", "2026-11-20", ok=2).err
