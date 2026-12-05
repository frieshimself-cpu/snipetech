"""The copy list's tape reader (frame.from_tape, frame.amm_from_tape), the comparison of the two readers
(check.compare), and `copylist build --source tape` and `copylist check`."""

import contextlib
import json
import shutil
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest

from snipetech import cli
from snipetech.analysis import lab_lock as ll
from snipetech.copylist import store
from snipetech.copylist.check import compare
from snipetech.copylist.companions import DayCounts
from snipetech.copylist.copies import day_copies
from snipetech.copylist.curve import prep_amm, prep_curve, tx_index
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

from .copylist_tape import launch, pack_19nov, sig_of, tape_from_vendor, trade, write_tape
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


def test_real_sol_from_virtual(tmp_path):
    """The tape keeps no real SOL: rs = vs - 30 SOL on every swap row (exact on a standard curve; on a mayhem curve
    it is not the real SOL). The other amounts are the tape's own: sol = quote, tok = base, vs / vt = the reserves
    after the trade, rt = the real coins left."""
    rows = [
        trade(1, 100, 0, q_after=30_000_000_000, quote=5, base=6, fee=7, b_after=8, r_base_after=9),
        trade(2, 100, 1, q_after=31_500_000_000, buy=False),
        trade(3, 101, 0, q_after=45_000_000_123, mint="N"),
    ]
    t = from_tape(write_tape(tmp_path / "tape.db", rows), 0, 1000)
    assert (t.et == 1).all()
    assert list(t.vs) == [30e9, 31.5e9, 45_000_000_123.0]
    assert list(t.rs) == [0.0, 1.5e9, 15_000_000_123.0]
    np.testing.assert_array_equal(t.rs, t.vs - 30e9)
    assert (t.sol[0], t.tok[0], t.fee[0], t.vt[0], t.rt[0]) == (5.0, 6.0, 7.0, 8.0, 9.0)
    assert list(t.buy) == [True, False, True] and list(t.ts) == [100.0, 100.0, 101.0]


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
    assert isinstance(a, AmmTrades) and len(a) == 31
    assert list(a.pools) == [mint] and list(a.mints) == [mint]  # no migration on the tape: the coin's own pool
    assert list(a.sig) == [_sig_id(r.sig) for r in amm] and list(a.o) == list(range(31))
    assert list(a.tok) == [r.base for r in amm] and list(a.fee) == [r.fee for r in amm]
    assert list(a.act) == [1 if r.is_buy else 2 for r in amm] and list(a.buy) == [r.is_buy for r in amm]
    # what the trader paid on a buy, or got on a sale: the vendor's convention, so the fee rate is fee over the gross
    assert list(a.sol) == [r.quote + r.fee if r.is_buy else r.quote - r.fee for r in amm]
    assert (a.et == 1).all() and not a.may.any() and a.vtA is None
    # the pool before each row: the row before's after; before the first (a buy), its own after less its trade
    first = amm[0]
    assert first.is_buy and first.ix == "post_complete_buy"
    assert (a.vt[0], a.vs[0]) == (first.b_after + first.base, first.q_after - first.quote)
    assert list(a.vt[1:]) == [r.b_after for r in amm[:-1]] and list(a.vs[1:]) == [r.q_after for r in amm[:-1]]
    np.testing.assert_array_equal(a.rs, a.vs)
    assert list(a.wallets[a.w]) == [r.user for r in amm]
    # the coin's PumpSwap rows from its complete to POOL_SLOTS after it, and inside the time window
    end = curve[-1].slot
    assert len(amm_from_tape(db, {mint: end + 1}, t0, t1)) == 30  # the pool's first buy is in the complete's slot
    assert len(amm_from_tape(db, {mint: end - 6000}, t0, t1)) == 1  # its complete + 6000 slots: that buy alone
    assert len(amm_from_tape(db, completes(t), t0, max(r.ts for r in amm))) == 28  # the last second's 3 rows out


def test_amm_from_tape_gives_back_the_tape(tmp_path):
    """prep_amm on amm_from_tape gives back the tape's own pool after each row (b_after, q_after) on every row but each
    pool's last, whose after prep_amm computes by constant product, short of the pool's fee. The pool is the coin's
    migration pool, else the coin itself. Nothing to read: an empty table."""
    pool_n = [
        trade(1, 471417970, 5, mint="N", venue="amm", quote=10**9, base=10**12, fee=10**7, q_after=8 * 10**10,
              b_after=10**14, r_base_after=0),
        trade(2, 471417980, 1, mint="N", venue="amm", buy=False, quote=10**8, base=10**11, fee=10**6,
              q_after=79_900_100_000, b_after=10**14 + 10**11, r_base_after=0),
    ]  # fmt: skip
    db, rows = _fixture_tape(tmp_path / "tape.db", migration="Pool1111", extra=pool_n)
    amm = sorted([r for r in rows if r.venue == "amm"], key=lambda r: (r.slot, r.pos, r.ev))
    mint = amm[0].mint
    t0, t1 = 0, 2 * 10**9
    a = amm_from_tape(db, {mint: amm[0].slot, "N": 471417960, "Gone": 5}, t0, t1)
    assert sorted(a.pools.tolist()) == ["N", "Pool1111"] and len(a) == 33
    assert set(a.pools[a.p[a.mints[a.m] == mint]]) == {"Pool1111"} and set(a.pools[a.p[a.mints[a.m] == "N"]]) == {"N"}
    b = prep_amm(a)
    on = b.pools[b.p] == "Pool1111"
    assert list(b.sig[on]) == [_sig_id(r.sig) for r in amm]  # nothing re-ordered
    assert list(b.vtA[on][:-1]) == [r.b_after for r in amm[:-1]]
    assert list(b.vsA[on][:-1]) == [r.q_after for r in amm[:-1]]
    assert b.vtA[on][-1] == amm[-1].b_after and b.vsA[on][-1] < amm[-1].q_after  # the last: the fee left out
    n = b.pools[b.p] == "N"
    assert list(b.vtA[n][:1]) == [10**14] and list(b.vsA[n][:1]) == [8 * 10**10]
    assert b.fr[on][0] == pytest.approx(amm[0].fee / (amm[0].quote + amm[0].fee))
    for nothing in ({"Gone": 5}, {}):
        e = amm_from_tape(db, nothing, t0, t1)
        assert isinstance(e, AmmTrades) and len(e) == 0 and len(e.pools) == 0


def _by_key(table):
    key = ("wallet", "mint", "slot", "landing")
    return {tuple(r[k] for k in key): r for r in table.to_pylist()}


def test_tape_round_trip_of_the_fixture(tmp_path):
    """The fixture slice written as a tape (tests/copylist_tape.vendor_twin: rulings 1b and 3 inverted) reads back
    into the vendor reader's table, and into the same copies: every copy on both sides with the same places and
    flags, and every column of each copy of a standard coin that stays on the curve until its sale. This checks the
    plumbing (order, transactions, creates, completes); the tape's own field meanings are checked on real data."""
    curve, amm = FIX / "pfd_slice.parquet", FIX / "amm_slice.parquet"
    db = tape_from_vendor(tmp_path / "tape.db", [curve], [amm])
    tv = prep_curve(from_pumpfundata([curve]))
    tt = prep_curve(from_tape(db, DAY0, NEED))
    assert len(tt) == len(tv) and list(tt.mints) == list(tv.mints) and list(tt.wallets) == list(tv.wallets)
    for col in ("m", "s", "sig", "et", "buy", "sol", "tok", "fee", "vs", "vt", "rt", "ts", "cid"):
        np.testing.assert_array_equal(getattr(tt, col), getattr(tv, col), err_msg=col)
    np.testing.assert_array_equal(tt.w[tv.et != 2], tv.w[tv.et != 2])  # the vendor's complete rows name the buyer
    may = np.zeros(len(tv.mints), bool)
    may[tv.m[tv.may]] = True  # the vendor flags a coin's create row only
    np.testing.assert_array_equal(tt.may, may[tt.m])
    odd = np.zeros(len(tv.mints), bool)
    odd[tv.m[(tv.et == 1) & (np.abs(tv.vs - tv.rs - 30e9) > 1e6)]] = True
    assert (odd == may).all() and may.sum() == 4  # the slice's mayhem coins: their swaps' vs - rs wander
    std = (tv.et == 1) & ~may[tv.m]
    np.testing.assert_array_equal(tt.rs[std], tv.rs[std])  # vs - 30 SOL is the real SOL on every standard swap
    want = day_copies(tv, tx_index(tv), set(), amm_from_pumpfundata([amm], completes(tv)), day=DAY)
    got = day_copies(tt, tx_index(tt), set(), amm_from_tape(db, completes(tt), DAY0, AMM_END), day=DAY)
    assert got.schema == want.schema and got.schema.metadata == want.schema.metadata
    w, g = _by_key(want), _by_key(got)
    assert set(g) == set(w) and len(w) == want.num_rows == got.num_rows == 634
    nets = [c for c in want.column_names if c.startswith("net")]
    for k, r in w.items():
        assert {c: g[k][c] for c in r if c not in nets} == {c: v for c, v in r.items() if c not in nets}, k
    plain = [k for k, r in w.items() if not (r["may"] or r["grad"])]
    assert len(plain) > 300 and len(plain) < len(w)
    assert any(r["grad"] and not r["may"] for r in w.values()) and any(r["may"] for r in w.values())
    for k in plain:
        assert g[k] == w[k], k


@pytest.fixture
def env(tmp_path):
    """A data dir whose hourly copy (snipetech.ro.db) is the fixture slice written as a tape, its last trade at 21 Nov
    01:00 sharp (the day is covered), and the slice laid out as the vendor's files."""
    data = tmp_path / "data"
    data.mkdir()
    last = trade(1, 471950000, 0, mint="Later", ts=NEED)  # outside the curve window [D 00:00, D+1 01:00)
    tape_from_vendor(data / "snipetech.ro.db", [FIX / "pfd_slice.parquet"], [FIX / "amm_slice.parquet"], [last])
    pfd = tmp_path / "pfd"
    (pfd / "pump_fun").mkdir(parents=True)
    (pfd / "pump_amm").mkdir()
    shutil.copy(FIX / "pfd_slice.parquet", pfd / "pump_fun" / "pump_fun_2026-11-20_00.parquet")
    shutil.copy(FIX / "amm_slice.parquet", pfd / "pump_amm" / "pump_amm_2026-11-20_00.parquet")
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
    assert c["groups"]["plain"]["rows"] > 300 and c["groups"]["plain"]["net1_differ"] == 0
    assert c["groups"]["grad"]["rows"] > 0 and c["groups"]["may"]["rows"] > 0
    assert sum(g["rows"] for g in c["groups"].values()) == 634
    assert sorted(p.name for p in env["root"].iterdir()) == ["pairs_2026-11-19.parquet"]  # nothing written
    text = run(env, capsys, "check", "--day", "2026-11-20", "--pfd-dir", env["pfd"]).out
    assert "634" in text and "only" in text and not text.lstrip().startswith("{")
    assert cli.batch_name("copylist", "check") == "copylist check" in cli.BATCH_COMMANDS
    # the same coverage rules as build: an uncovered tape, or no curve file, is refused
    short = write_tape(env["root"].parent / "short.db", [trade(1, 100, 0, ts=NEED - 1)])
    cap = run(env, capsys, "check", "--day", "2026-11-20", "--pfd-dir", env["pfd"], "--db", str(short), ok=2)
    assert "2026-11-21 01:00" in cap.err and str(short) in cap.err
    assert "pump_fun" in run(env, capsys, "check", "--day", "2026-11-20", ok=2).err
