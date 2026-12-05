from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from solders.keypair import Keypair

from snipetech.copylist.frame import WSOL, Trades, from_pumpfundata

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
