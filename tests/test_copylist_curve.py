import logging
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from snipetech.copylist.curve import TxIndex, chain_blocks, prep_curve, tx_index
from snipetech.copylist.frame import Trades, from_pumpfundata

FIX = Path(__file__).parent / "fixtures" / "copylist"
CREATE, SWAP, COMPLETE = 0, 1, 2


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


def test_empty_table():
    t = _trades([(0, 100, 1, 1, SWAP, True, 0, 0)]).take(np.zeros(0, np.int64))
    u = prep_curve(t)
    assert len(u) == 0 and u.cid.dtype == np.int32
    ix = tx_index(u)
    assert len(ix.tx) == len(ix.key) == len(ix.tf) == len(ix.tl) == len(ix.blast) == len(ix.tg) == 0
