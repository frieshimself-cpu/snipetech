"""The trades table of the copy list, read from PumpFunData files (numpy and pyarrow only)."""

from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from solders.signature import Signature

WSOL = "So11111111111111111111111111111111111111112"
EVENTS = {"create": 0, "swap": 1, "bonding_complete": 2}
FLOATS = ("sol", "tok", "fee", "vs", "vt", "rs", "rt", "ts")
SOURCE = {  # trades column -> PumpFunData column
    "sol": "lamports_amount",
    "tok": "token_amount",
    "fee": "fee_lamports",
    "vs": "virtual_lamports_reserve",
    "vt": "virtual_token_reserve",
    "rs": "real_lamports_reserve",
    "rt": "real_token_reserve",
    "ts": "timestamp",
}


@dataclass
class Trades:
    """One row per trade, sorted by (mint, slot, o). `o` is the order inside the slot, not a place in the block."""

    m: np.ndarray  # int32 coin code (index into mints)
    s: np.ndarray  # int64 slot
    o: np.ndarray  # int64 order key inside the slot
    sig: np.ndarray  # int64 transaction id
    w: np.ndarray  # int32 wallet code (index into wallets)
    et: np.ndarray  # int8: 0 create, 1 swap, 2 bonding_complete
    buy: np.ndarray
    sol: np.ndarray
    tok: np.ndarray
    fee: np.ndarray
    vs: np.ndarray
    vt: np.ndarray
    rs: np.ndarray
    rt: np.ndarray
    ts: np.ndarray
    may: np.ndarray
    mints: np.ndarray
    wallets: np.ndarray
    cid: np.ndarray | None = None

    def __len__(self) -> int:
        return len(self.m)

    def take(self, idx) -> Trades:
        """The rows at idx (positions or a boolean mask); the code tables are shared."""
        cols = {
            f.name: (getattr(self, f.name) if f.name in ("mints", "wallets") else _pick(getattr(self, f.name), idx))
            for f in fields(self)
        }
        return Trades(**cols)


def _pick(a, idx):
    return None if a is None else a[idx]


def _col(tbl: pa.Table, name: str, dtype, fill):
    if name not in tbl.column_names:
        return np.full(tbl.num_rows, fill, dtype)
    c = tbl[name].combine_chunks()
    return c.fill_null(fill).to_numpy(zero_copy_only=False).astype(dtype, copy=False)


def _sig_id(sig: str) -> int:
    return int.from_bytes(bytes(Signature.from_string(sig))[:8], "big", signed=True)


def _read_one(path: Path) -> dict:
    names = set(pq.read_schema(path).names)
    want = ["lamports_mint", "event_type", "token_mint", "slot_number", "action", "user_wallet", "is_mayhem_mode"]
    want += ["sig8", "row", "signature"] + list(SOURCE.values())
    tbl = pq.read_table(path, columns=[c for c in want if c in names])
    n0 = tbl.num_rows
    order = np.arange(n0, dtype=np.int64)
    keep = pc.and_(pc.equal(tbl["lamports_mint"], WSOL), pc.is_in(tbl["event_type"], pa.array(list(EVENTS))))
    keep = keep.to_numpy(zero_copy_only=False).astype(bool)
    tbl = tbl.filter(pa.array(keep))
    out = {
        "mint": np.array(tbl["token_mint"].to_pylist(), dtype=object),
        "s": _col(tbl, "slot_number", np.int64, 0),
        "o": _col(tbl, "row", np.int64, 0) if "row" in names else order[keep],
        "et": np.array([EVENTS[e] for e in tbl["event_type"].to_pylist()], np.int8),
        "buy": np.array([a == "buy" for a in tbl["action"].to_pylist()], bool),
        "wallet": np.array(["" if w is None else w for w in tbl["user_wallet"].to_pylist()], dtype=object),
        "may": _col(tbl, "is_mayhem_mode", bool, False),
    }
    if "sig8" in names:
        out["sig"] = _col(tbl, "sig8", np.int64, 0)
    else:
        out["sig"] = np.array([_sig_id(x) for x in tbl["signature"].to_pylist()], np.int64)
    for k, src in SOURCE.items():
        out[k] = _col(tbl, src, np.float64, 0)
    return out


def from_pumpfundata(paths: list[Path]) -> Trades:
    """Read PumpFunData files (vendor or slim) into one table, sorted by mint, slot, row.

    Keeps the rows paid in WSOL whose event is create, swap or bonding_complete, as the research loader does.
    """
    parts = [_read_one(Path(p)) for p in paths]
    cat = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
    mints, m = np.unique(cat["mint"].astype(str), return_inverse=True)
    wallets, w = np.unique(cat["wallet"].astype(str), return_inverse=True)
    order = np.lexsort((cat["o"], cat["s"], m))  # stable: ties keep path order
    cols = {k: cat[k][order] for k in ("s", "o", "sig", "et", "buy", "may", *FLOATS)}
    return Trades(m=m.astype(np.int32)[order], w=w.astype(np.int32)[order], mints=mints, wallets=wallets, **cols)
