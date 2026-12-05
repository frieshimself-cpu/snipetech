import logging
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest

from snipetech.copylist.curve import TxIndex, chain_blocks, prep_amm, prep_curve, tx_index
from snipetech.copylist.frame import AmmTrades, Trades, from_pumpfundata

FIX = Path(__file__).parent / "fixtures" / "copylist"
CREATE, SWAP, COMPLETE = 0, 1, 2
LIQUIDITY = 2  # a PumpSwap row's event: 0 create, 1 swap, 2 liquidity
BUY, SELL, DEPOSIT, WITHDRAW = 1, 2, 3, 4


def _trades(rows, mints=("MintA", "MintB", "MintC")):
    """A Trades from (mint code, slot, o, sig, event, buy, tok, vt) rows, given in the reader's order."""
    m, s, o, sig, et, buy, tok, vt = (np.array(c) for c in zip(*rows))
    n = len(rows)
    zero = np.zeros(n)
    return Trades(
        m=m.astype(np.int32),
        s=s.astype(np.int64),
        o=o.astype(np.int64),
        sig=sig.astype(np.int64),
        w=np.zeros(n, np.int32),
        et=et.astype(np.int8),
        buy=buy.astype(bool),
        sol=zero,
        tok=tok.astype(np.float64),
        fee=zero,
        vs=zero,
        vt=vt.astype(np.float64),
        rs=zero,
        rt=zero,
        ts=zero,
        may=np.zeros(n, bool),
        mints=np.array(mints),
        wallets=np.array([""]),
    )


def test_chain_orders_a_shuffled_slot():
    # the curve's token reserve after each row: the create leaves 1000, buys of 10, 20 and 30 coins take it to 990,
    # 970 and 940; the slot's three buys come in the order 30, 10, 20
    t = _trades(
        [
            (0, 100, 1, 1, CREATE, False, 0, 1000),
            (0, 101, 1, 4, SWAP, True, 30, 940),
            (0, 101, 2, 2, SWAP, True, 10, 990),
            (0, 101, 3, 3, SWAP, True, 20, 970),
        ]
    )
    u = prep_curve(t)
    assert list(u.vt) == [1000, 990, 970, 940]
    assert list(u.sig) == [1, 2, 3, 4]
    assert u.cid.dtype == np.int32 and list(u.cid) == [0, 0, 0, 0]
    assert t.cid is None and list(t.sig) == [1, 4, 2, 3]  # a new table; t is left as it was


def test_slots_stay_in_order():
    # create 1000, buys of 10, 5, 15 and 30 coins: 990, 985, 970, 940. In its slot the create comes first and the
    # complete last; slot 101's buy of 30 chains after slot 102's buy of 15 but stays in its own slot.
    t = _trades(
        [
            (0, 100, 1, 1, SWAP, True, 10, 990),
            (0, 100, 2, 2, CREATE, False, 0, 1000),
            (0, 101, 1, 3, SWAP, True, 30, 940),
            (0, 101, 2, 4, SWAP, True, 5, 985),
            (0, 102, 1, 5, COMPLETE, False, 0, 970),
            (0, 102, 2, 6, SWAP, True, 15, 970),
            (2, 200, 1, 7, SWAP, False, 5, 505),
        ]
    )
    u = prep_curve(t)
    assert list(u.sig) == [2, 1, 4, 3, 6, 5, 7]
    assert list(u.s) == [100, 100, 101, 101, 102, 102, 200]
    assert list(u.cid) == [0, 0, 0, 0, 0, 0, 1]  # dense, in mint order
    assert list(u.mints[u.m]) == ["MintA"] * 6 + ["MintC"]


def test_one_transaction_with_two_rows():
    t = _trades(
        [
            (0, 100, 1, 7, SWAP, True, 0, 0),
            (0, 100, 2, 7, SWAP, True, 0, 0),  # same slot and sig: the same transaction
            (0, 100, 3, 8, SWAP, True, 0, 0),
            (0, 101, 1, 8, SWAP, True, 0, 0),  # same sig in the next slot: a new transaction and block
            (2, 101, 1, 8, SWAP, True, 0, 0),  # same slot and sig, another coin: a new transaction and block
            (2, 101, 2, 9, SWAP, True, 0, 0),
        ]
    )
    ix = tx_index(prep_curve(t))
    assert isinstance(ix, TxIndex)
    assert list(ix.tx) == [0, 0, 1, 2, 3, 4]
    assert list(ix.tf) == [0, 2, 3, 4, 5]
    assert list(ix.tl) == [1, 2, 3, 4, 5]
    assert list(ix.blast) == [1, 1, 2, 4, 4]
    assert list(ix.tg) == [0, 0, 0, 1, 1]
    assert ix.key.dtype == np.int64
    assert list(ix.key) == [100, 100, 100, 101, (1 << 33) | 101, (1 << 33) | 101]


def test_matches_reference_on_slice(caplog):
    t = from_pumpfundata([FIX / "pfd_slice.parquet"])
    with caplog.at_level(logging.INFO, logger="snipetech.copylist.curve"):
        u = prep_curve(t)
    want = pq.read_table(FIX / "expected_order.parquet")
    assert len(u) == want.num_rows == 3872
    assert list(u.mints[u.m]) == want["token_mint"].to_pylist()
    assert (u.s == want["slot_number"].to_numpy()).all()
    assert (u.o == want["row"].to_numpy()).all()
    assert "re-ordered 3" in caplog.text  # the research re-ordered three blocks of the slice
    ix = tx_index(u)
    assert (np.diff(ix.key) >= 0).all()  # sorted, for searches by (coin, slot)


def test_chain_takes_the_first_row_within_half_a_coin():
    # the block (rows 1-3) goes on from row 0's 100: row 1 is 0.6 off, row 2 is 0.5 off (fits), row 3 0.4 (fits)
    key = np.array([0, 1, 1, 1])
    X = np.array([100.0, 100.6, 100.5, 99.6])
    Xa = np.array([100.0, 101.6, 99.6, 100.6])
    first = np.array([True, False, False, False])
    perm, n_suspect, n_fixed = chain_blocks(key, X, Xa, first)
    assert list(perm) == [0, 2, 3, 1]
    assert (n_suspect, n_fixed) == (1, 1)


def test_chain_without_a_fit_takes_the_first_head_else_the_first_row():
    # a new coin starts at row 1, so nothing to go on from: the first head (no remaining row ends at its 20)
    key = np.array([0, 1, 1, 1])
    X = np.array([0.0, 2.0, 20.0, 10.0])
    Xa = np.array([10.0, 3.0, 2.0, 11.0])
    perm, _, _ = chain_blocks(key, X, Xa, np.array([True, True, False, False]))
    assert list(perm) == [0, 2, 1, 3]
    # after row 3, rows 1 and 2 each end where the other starts: no head, so the first remaining row
    X = np.array([100.0, 7.0, 8.0, 100.0])
    Xa = np.array([100.0, 8.0, 7.0, 50.0])
    perm, _, _ = chain_blocks(key, X, Xa, np.array([True, False, False, False]))
    assert list(perm) == [0, 3, 1, 2]


def test_chain_goes_on_from_the_reordered_block_before():
    # block 1 (rows 1-2) chains as 2, 1 and so ends at 80, not at row 2's 90: block 2 goes on from 80
    key = np.array([0, 1, 1, 2, 2])
    X = np.array([100.0, 90.0, 100.0, 90.0, 80.0])
    Xa = np.array([100.0, 80.0, 90.0, 60.0, 90.0])
    first = np.array([True, False, False, False, False])
    perm, n_suspect, n_fixed = chain_blocks(key, X, Xa, first)
    assert list(perm) == [0, 2, 1, 4, 3]
    assert (n_suspect, n_fixed) == (2, 2)


def test_chain_starts_a_group_at_its_lead_row():
    # one block that starts a group: a lead row (a pool's opening row: 100 before and after), then 100 -> 90, 90 -> 85
    # and 80 -> 75. A row between the last two is missing, so the block is suspect, and the lead row is no head (its
    # own after equals its before), nor are the next two: without `lead`, the block starts at its first head, 80
    key = np.zeros(4, np.int64)
    X = np.array([100.0, 100.0, 90.0, 80.0])
    Xa = np.array([100.0, 90.0, 85.0, 75.0])
    first = np.array([True, False, False, False])
    perm, n_suspect, n_fixed = chain_blocks(key, X, Xa, first)
    assert list(perm) == [3, 0, 1, 2] and (n_suspect, n_fixed) == (1, 1)
    lead = np.array([True, False, False, False])
    perm, n_suspect, n_fixed = chain_blocks(key, X, Xa, first, lead=lead)
    assert list(perm) == [0, 1, 2, 3] and (n_suspect, n_fixed) == (1, 0)  # the lead row, then on from its 100
    o = [0, 3, 1, 2]  # on from its 100: the row that fits it comes before an earlier head (80 -> 75)
    perm, _, _ = chain_blocks(key, X[o], Xa[o], first, lead=lead)
    assert list(perm) == [0, 2, 3, 1]
    # a lead row that is not the block's first row, or a block that does not start a group: as without `lead`
    perm, _, _ = chain_blocks(key, X[[1, 0, 2, 3]], Xa[[1, 0, 2, 3]], first, lead=lead[[1, 0, 2, 3]])
    assert list(perm) == [3, 0, 2, 1]
    key, X, Xa = np.r_[0, key + 1], np.r_[0.0, X], np.r_[90.0, Xa]  # a block before ends at 90
    perm, _, _ = chain_blocks(key, X, Xa, np.r_[True, False, first[1:]], lead=np.r_[False, lead])
    assert list(perm) == [0, 3, 4, 1, 2]


def test_empty_table():
    t = _trades([(0, 100, 1, 1, SWAP, True, 0, 0)]).take(np.zeros(0, np.int64))
    u = prep_curve(t)
    assert len(u) == 0 and u.cid.dtype == np.int32
    ix = tx_index(u)
    assert len(ix.tx) == len(ix.key) == len(ix.tf) == len(ix.tl) == len(ix.blast) == len(ix.tg) == 0


def _pools(rows):
    """AmmTrades from (pool, slot, o, event, act, tok, sol, fee, vt, vs, rs) rows; the reserves are the pool before
    the row."""
    pool, s, o, et, act, tok, sol, fee, vt, vs, rs = zip(*rows)
    names = sorted(set(pool))
    n = len(rows)
    f = np.array
    act = f(act, np.int8)
    return AmmTrades(
        m=np.zeros(n, np.int32),
        s=f(s, np.int64),
        o=f(o, np.int64),
        sig=np.arange(n, dtype=np.int64),
        w=np.zeros(n, np.int32),
        et=f(et, np.int8),
        buy=act == BUY,
        sol=f(sol, np.float64),
        tok=f(tok, np.float64),
        fee=f(fee, np.float64),
        vs=f(vs, np.float64),
        vt=f(vt, np.float64),
        rs=f(rs, np.float64),
        rt=np.zeros(n),
        ts=np.zeros(n),
        may=np.zeros(n, bool),
        mints=f(["MintA"]),
        wallets=f([""]),
        p=f([names.index(x) for x in pool], np.int32),
        pools=f(names),
        act=act,
    )


def test_prep_amm_after_states():
    a = _pools(
        [
            ("P1", 10, 1, CREATE, 0, 0, 0, 0, 1000e6, 50e9, 50e9),
            ("P1", 11, 1, SWAP, BUY, 10e6, 1e9, 0, 1000e6, 50e9, 50e9),
            ("P1", 12, 1, LIQUIDITY, DEPOSIT, 100e6, 5e9, 0, 990e6, 51e9, 51e9),
            ("P2", 20, 1, SWAP, SELL, 20e6, 0.98e9, 0, 500e6, 25e9, 25e9),
            ("P2", 21, 1, LIQUIDITY, WITHDRAW, 50e6, 3e9, 0, 520e6, 24e9, 2e9),
            ("P3", 30, 1, SWAP, BUY, 10e6, 1e9, 0, 1000e6, 50e9, 10e9),
            ("P4", 40, 1, SWAP, SELL, 10e6, 0.5e9, 0, 1000e6, 50e9, 0.1e9),
            ("P5", 50, 1, CREATE, 0, 0, 0, 0, 7e6, 8e9, 9e9),
        ]
    )
    b = prep_amm(a)
    assert isinstance(b, AmmTrades) and a.vtA is None
    after = list(zip(b.vtA, b.vsA, b.rsA))
    assert after[0] == (1000e6, 50e9, 50e9)  # a row with a next row in its pool: that row's before
    assert after[1] == (990e6, 51e9, 51e9)
    assert after[2] == (1090e6, 56e9, 56e9)  # the pool's last row, a deposit: its coins and SOL added
    assert after[3] == (520e6, 24e9, 2e9)
    assert after[4] == (470e6, 21e9, 0.0)  # a withdrawal: taken away, the real SOL never below 0
    # the last row a swap: coins out (a buy) or in (a sale), virtual SOL by constant product, real SOL moving as much
    assert after[5][0] == 990e6 and after[5][1:] == pytest.approx((50e9 * 1000 / 990, 10e9 + 50e9 * 10 / 990))
    assert after[6][0] == 1010e6 and after[6][1] == pytest.approx(50e9 * 1000 / 1010) and after[6][2] == 0.0
    assert after[7] == (7e6, 8e9, 9e9)  # a lone create: the pool as it was


def test_prep_amm_fee_rate():
    a = _pools(
        [
            ("P1", 10, 1, CREATE, 0, 0, 0, 0, 1000e6, 50e9, 50e9),  # none of its own: the next one, carried back
            ("P1", 11, 1, SWAP, BUY, 1e6, 1e9, 2.5e6, 1000e6, 50e9, 50e9),  # a buy: fee over its SOL, 0.25 %
            ("P1", 12, 1, LIQUIDITY, DEPOSIT, 1e6, 1e9, 0, 999e6, 51e9, 51e9),  # carried forward
            ("P1", 13, 1, SWAP, SELL, 1e6, 0.99e9, 0.01e9, 1000e6, 52e9, 52e9),  # a sale: over its SOL and fee, 1 %
            ("P1", 14, 1, SWAP, BUY, 1e6, 1e9, 0.05e9, 1001e6, 51e9, 51e9),  # 5 % is no fee rate: carried forward
            ("P2", 20, 1, SWAP, BUY, 1e6, 1e9, 0.5e6, 1000e6, 50e9, 50e9),  # 0.05 % neither: the curve's 1.25 %
        ]
    )
    assert list(prep_amm(a).fr) == pytest.approx([0.0025, 0.0025, 0.0025, 0.01, 0.01, 0.0125])


def test_prep_amm_chains_a_shuffled_block():
    # the pool holds 1000 coins before slot 11's buys of 10 and 20 coins (1000 -> 990 -> 970); its file lists the
    # second buy first, and the rows come in no particular order
    a = _pools(
        [
            ("P1", 12, 1, SWAP, SELL, 5, 0.1e9, 0, 970, 52e9, 52e9),
            ("P1", 11, 1, SWAP, BUY, 20, 1e9, 0, 990, 51e9, 51e9),
            ("P1", 10, 1, CREATE, 0, 0, 0, 0, 1000, 50e9, 50e9),
            ("P1", 11, 2, SWAP, BUY, 10, 1e9, 0, 1000, 50e9, 50e9),
        ]
    )
    b = prep_amm(a)
    assert list(b.s) == [10, 11, 11, 12] and list(b.o) == [1, 2, 1, 1]
    assert list(b.vt) == [1000, 1000, 990, 970]
    assert list(b.vtA) == [1000, 990, 970, 975]


def test_prep_amm_keeps_a_pools_create_row_first():
    # P1's create row (1000 coins) comes first in its slot, then buys of 10 and 30 coins; the file misses a buy of 20
    # between them, so the slot's chain breaks: the create row stays first and the rows keep the file's order (before,
    # the slot started at the buy of 30, which took the create row's 1000 as its after). P2 opens with a deposit, no
    # create row: its slot is ordered as before, the sale that ends at the deposit's 500 coins first.
    a = _pools(
        [
            ("P1", 10, 1, CREATE, 0, 0, 0, 0, 1000, 50e9, 50e9),
            ("P1", 10, 2, SWAP, BUY, 10, 1e9, 0, 1000, 50e9, 50e9),
            ("P1", 10, 3, SWAP, BUY, 30, 1e9, 0, 970, 52e9, 52e9),
            ("P2", 20, 1, LIQUIDITY, DEPOSIT, 100, 5e9, 0, 500, 25e9, 25e9),
            ("P2", 20, 2, SWAP, BUY, 10, 1e9, 0, 600, 30e9, 30e9),
            ("P2", 20, 3, SWAP, SELL, 20, 1e9, 0, 480, 26e9, 26e9),
        ]
    )
    b = prep_amm(a)
    assert list(b.o) == [1, 2, 3, 3, 1, 2] and list(b.et[:3]) == [CREATE, SWAP, SWAP]
    assert list(b.vtA[:3]) == [1000, 970, 940]


def test_prep_amm_empty():
    a = _pools([("P1", 10, 1, CREATE, 0, 0, 0, 0, 1000, 50e9, 50e9)]).take(np.zeros(0, np.int64))
    b = prep_amm(a)
    assert len(b) == 0 and len(b.vtA) == len(b.vsA) == len(b.rsA) == len(b.fr) == 0
