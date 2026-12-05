from dataclasses import fields
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest
from solders.keypair import Keypair

from snipetech.copylist.frame import WSOL, AmmTrades, Trades, amm_from_pumpfundata, completes, from_pumpfundata

SLICE = Path(__file__).parent / "fixtures" / "copylist" / "pfd_slice.parquet"


def _raw():
    return pq.read_table(SLICE)


def _curve_rows(raw):
    keep = pc.and_(
        pc.equal(raw["lamports_mint"], WSOL),
        pc.is_in(raw["event_type"], pa.array(["create", "swap", "bonding_complete"])),
    )
    return raw.filter(keep)


def test_reads_slice_rows_and_codes():
    t = from_pumpfundata([SLICE])
    raw = _curve_rows(_raw())
    assert isinstance(t, Trades)
    assert len(t) == raw.num_rows > 0
    assert set(t.mints[t.m]) == set(raw["token_mint"].to_pylist())
    assert set(t.wallets[t.w]) - {""} <= set(raw["user_wallet"].drop_null().to_pylist())
    assert list(t.mints) == sorted(t.mints)
    assert list(t.wallets) == sorted(t.wallets)
    assert t.m.dtype == np.int32 and t.w.dtype == np.int32 and t.s.dtype == np.int64
    assert t.sol.dtype == np.float64 and t.buy.dtype == bool and t.et.dtype == np.int8
    assert t.cid is None


def test_sorted_by_mint_slot_row():
    t = from_pumpfundata([SLICE])
    raw = _curve_rows(_raw())
    order = np.lexsort((raw["row"].to_numpy(), raw["slot_number"].to_numpy(), np.array(raw["token_mint"].to_pylist())))
    assert (t.o == raw["row"].to_numpy()[order]).all()
    assert (t.s == raw["slot_number"].to_numpy()[order]).all()
    assert (t.sig == raw["sig8"].to_numpy()[order]).all()
    assert (np.diff(t.m) >= 0).all()
    same = np.diff(t.m) == 0
    assert (np.diff(t.s)[same] >= 0).all()


def test_event_codes_and_buy_flag():
    t = from_pumpfundata([SLICE])
    raw = _curve_rows(_raw())
    order = np.lexsort((raw["row"].to_numpy(), raw["slot_number"].to_numpy(), np.array(raw["token_mint"].to_pylist())))
    ev = np.array(raw["event_type"].to_pylist())[order]
    assert (t.et[ev == "create"] == 0).all() and (t.et[ev == "swap"] == 1).all()
    assert (t.et[ev == "bonding_complete"] == 2).all()
    act = np.array([a == "buy" for a in raw["action"].to_pylist()])[order]
    assert (t.buy == act).all()
    assert t.buy.any() and (~t.buy).any()


def test_take_carries_columns_and_cid():
    t = from_pumpfundata([SLICE])
    t.cid = np.arange(len(t), dtype=np.int64)
    u = t.take(np.array([3, 1]))
    assert len(u) == 2 and list(u.cid) == [3, 1] and list(u.o) == [t.o[3], t.o[1]]
    assert u.mints is t.mints


def test_vendor_file_gets_slim_ids(tmp_path):
    sigs = [str(Keypair().sign_message(b"a")), str(Keypair().sign_message(b"b"))]
    tbl = pa.table(
        {
            "lamports_mint": [WSOL, WSOL],
            "event_type": ["swap", "swap"],
            "token_mint": ["MintA", "MintA"],
            "slot_number": [5, 5],
            "timestamp": [1.0, 1.0],
            "action": ["sell", None],
            "token_amount": [10, None],
            "lamports_amount": [20, None],
            "user_wallet": ["W1", None],
            "is_mayhem_mode": [None, True],
            "signature": sigs,
        }
    )
    p = tmp_path / "v.parquet"
    pq.write_table(tbl, p)
    t = from_pumpfundata([p])
    from solders.signature import Signature

    want = [int.from_bytes(bytes(Signature.from_string(s))[:8], "big", signed=True) for s in sigs]
    assert list(t.sig) == want
    assert list(t.o) == [0, 1]
    assert list(t.buy) == [False, False]
    assert list(t.may) == [False, True]
    assert list(t.tok) == [10.0, 0.0] and list(t.sol) == [20.0, 0.0]
    assert list(t.wallets[t.w]) == ["W1", ""]


def test_a_null_mint_row_is_dropped(tmp_path):
    """A vendor row with no token_mint belongs to no coin: the file reads as the same file without it (it once took the
    first coin's code and joined that coin's chain)."""
    sigs = [str(Keypair().sign_message(bytes([i]))) for i in range(3)]
    cols = {
        "lamports_mint": [WSOL] * 3,
        "event_type": ["swap"] * 3,
        "token_mint": ["MintA", None, "MintB"],
        "slot_number": [5, 5, 6],
        "timestamp": [1.0, 1.0, 2.0],
        "action": ["buy", "buy", "sell"],
        "token_amount": [10, 11, 12],
        "lamports_amount": [20, 21, 22],
        "user_wallet": ["W1", "W2", "W3"],
        "is_mayhem_mode": [False] * 3,
        "signature": sigs,
    }
    with_null, without = tmp_path / "with.parquet", tmp_path / "without.parquet"
    pq.write_table(pa.table(cols), with_null)
    pq.write_table(pa.table({k: [v[0], v[2]] for k, v in cols.items()}), without)
    a, b = from_pumpfundata([with_null]), from_pumpfundata([without])
    assert len(a) == len(b) == 2
    for f in fields(Trades):
        if f.name not in ("o", "cid"):
            assert getattr(a, f.name).tolist() == getattr(b, f.name).tolist(), f.name
    assert list(np.argsort(a.o)) == list(np.argsort(b.o))  # o is the place in the file: the same order


def test_nothing_to_read_or_a_needed_column_missing_is_refused(tmp_path):
    """No file to read, or a file lacking a column the reader needs (a transaction id: signature, or the slim files'
    sig8), is a ValueError that says so and names the file."""
    with pytest.raises(ValueError, match="no PumpFunData curve file"):
        from_pumpfundata([])
    with pytest.raises(ValueError, match="no PumpSwap file"):
        amm_from_pumpfundata([], {})
    cols = {"lamports_mint": [WSOL], "event_type": ["swap"], "token_mint": ["MintA"], "slot_number": [5],
            "timestamp": [1.0], "action": ["buy"], "user_wallet": ["W1"]}  # fmt: skip
    p = tmp_path / "no_id.parquet"
    pq.write_table(pa.table(cols), p)
    with pytest.raises(ValueError, match=f"{p}.*signature"):
        from_pumpfundata([p])
    pq.write_table(pa.table({**cols, "sig8": [7], "row": [0]}), p)  # a slim file: its own ids
    assert list(from_pumpfundata([p]).sig) == [7]


def test_completes_is_each_coins_first_complete_slot():
    raw = _curve_rows(_raw())
    done = raw.filter(pc.equal(raw["event_type"], "bonding_complete"))
    want = {}
    for m, s in zip(done["token_mint"].to_pylist(), done["slot_number"].to_pylist()):
        want[m] = min(s, want.get(m, s))
    t = from_pumpfundata([SLICE])
    assert completes(t) == want and len(want) == 4
    assert all(type(v) is int for v in completes(t).values())
    t.et[t.et == 2] = 1
    assert completes(t) == {}


def _amm_file(path, rows):
    """A PumpSwap file from (lamports mint, event, mint, pool, slot, action, row) rows; amounts follow the row."""
    lm, ev, mint, pool, slot, action, row = zip(*rows)
    n = len(rows)
    tbl = pa.table(
        {
            "lamports_mint": list(lm),
            "event_type": list(ev),
            "token_mint": list(mint),
            "pool_address": list(pool),
            "slot_number": pa.array(slot, pa.int64()),
            "timestamp": pa.array([1.0] * n),
            "virtual_token_reserve": pa.array([1000 * r for r in row], pa.uint64()),
            "virtual_lamports_reserve": pa.array([2000 * r for r in row], pa.uint64()),
            "real_token_reserve": pa.array([3000 * r for r in row], pa.uint64()),
            "real_lamports_reserve": pa.array([4000 * r for r in row], pa.uint64()),
            "action": list(action),
            "token_amount": pa.array([10 * r for r in row], pa.uint64()),
            "lamports_amount": pa.array([20 * r for r in row], pa.uint64()),
            "fee_lamports": pa.array([r for r in row], pa.uint64()),
            "user_wallet": [f"W{r}" for r in row],
            "is_mayhem_mode": [False] * n,
            "sig8": pa.array([100 + r for r in row], pa.int64()),
            "row": pa.array(row, pa.int32()),
        }
    )
    pq.write_table(tbl, path)
    return path


def test_amm_reader_keeps_the_coins_rows_after_its_complete(tmp_path):
    f1 = _amm_file(
        tmp_path / "h1.parquet",
        [
            (WSOL, "swap", "MintA", "Q1", 6120, "buy", 6),  # the coin's complete + 6000: kept
            (WSOL, "create", "MintA", "Q1", 120, None, 5),  # the coin's complete: kept
            (WSOL, "swap", "MintA", "Q1", 6121, "sell", 7),  # too late
            (WSOL, "swap", "MintA", "Q1", 119, "sell", 8),  # before its complete
            ("USDC", "swap", "MintA", "Q1", 130, "buy", 10),  # not paid in SOL
            (WSOL, "swap", "MintB", "Q9", 130, "buy", 11),  # a coin that did not complete
            (WSOL, "pool_fee", "MintA", "Q1", 140, None, 12),  # an event not read
            (WSOL, "swap", "MintA", None, 140, "buy", 13),  # no pool
            (WSOL, "swap", "MintA", "Q1", 130, "sell", 2),
        ],
    )
    f2 = _amm_file(
        tmp_path / "h2.parquet",
        [
            (WSOL, "liquidity", "MintA", "Q0", 131, "withdraw", 3),
            (WSOL, "liquidity", "MintA", "Q0", 130, "deposit", 9),
            (WSOL, "liquidity", "MintA", "Q0", 132, "collect", 4),
        ],
    )
    a = amm_from_pumpfundata([f1, f2], {"MintA": 120, "MintC": 5})
    assert isinstance(a, AmmTrades) and len(a) == 6
    assert list(a.pools[a.p]) == ["Q0", "Q0", "Q0", "Q1", "Q1", "Q1"]  # sorted by pool, slot, row
    assert list(a.s) == [130, 131, 132, 120, 130, 6120]
    assert list(a.o) == [9, 3, 4, 5, 2, 6]
    assert list(a.et) == [2, 2, 2, 0, 1, 1]  # create 0, swap 1, liquidity 2
    assert list(a.act) == [3, 4, 0, 0, 2, 1]  # buy 1, sell 2, deposit 3, withdraw 4, else 0
    assert list(a.buy) == [False, False, False, False, False, True]
    assert list(a.mints[a.m]) == ["MintA"] * 6 and list(a.wallets[a.w]) == ["W9", "W3", "W4", "W5", "W2", "W6"]
    assert list(a.vt) == [9000, 3000, 4000, 5000, 2000, 6000] and list(a.vs) == [18000, 6000, 8000, 10000, 4000, 12000]
    assert list(a.rs) == [36000, 12000, 16000, 20000, 8000, 24000] and list(a.sig) == [109, 103, 104, 105, 102, 106]
    assert list(a.tok) == [90, 30, 40, 50, 20, 60] and list(a.fee) == [9, 3, 4, 5, 2, 6]
    assert a.p.dtype == np.int32 and a.act.dtype == np.int8 and a.vtA is None and a.fr is None


def test_amm_reader_on_fixture():
    t = from_pumpfundata([SLICE])
    done = completes(t)
    a = amm_from_pumpfundata([SLICE.parent / "amm_slice.parquet"], done)
    raw = pq.read_table(SLICE.parent / "amm_slice.parquet")
    cs = np.array([done[m] for m in raw["token_mint"].to_pylist()])
    s = raw["slot_number"].to_numpy()
    assert len(a) == int(((s >= cs) & (s <= cs + 6000)).sum()) > 0
    assert len(a.pools) == 4 and set(a.mints) == set(done)
    key = (a.p.astype(np.int64) << 33) | a.s
    assert (np.diff(key) >= 0).all()
