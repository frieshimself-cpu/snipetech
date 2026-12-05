"""The trades table of the copy list, read from PumpFunData files (numpy and pyarrow only)."""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from solders.signature import Signature

WSOL = "So11111111111111111111111111111111111111112"
EVENTS = {"create": 0, "swap": 1, "bonding_complete": 2}
AMM_EVENTS = {"create": 0, "swap": 1, "liquidity": 2}
ACTIONS = {"buy": 1, "sell": 2, "deposit": 3, "withdraw": 4}  # any other action: 0
POOL_SLOTS = 6000  # a coin's PumpSwap rows read from its curve's complete to this many slots after it
FLOATS = ("sol", "tok", "fee", "vs", "vt", "rs", "rt", "ts")
SHARED = ("mints", "wallets", "pools")  # code tables, not columns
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

    def take(self, idx):
        """The rows at idx (positions or a boolean mask), as a table of the same kind; the code tables are shared."""
        return replace(
            self, **{f.name: _pick(getattr(self, f.name), idx) for f in fields(self) if f.name not in SHARED}
        )


@dataclass(kw_only=True)
class AmmTrades(Trades):
    """PumpSwap rows: Trades' columns, but vs, vt and rs are the pool before the row, and et is 0 create, 1 swap,
    2 liquidity. Sorted by pool, slot, o; prep_amm fills the pool after each row and its fee rate."""

    p: np.ndarray  # int32 pool code (index into pools)
    pools: np.ndarray
    act: np.ndarray  # int8: 1 buy, 2 sell, 3 deposit, 4 withdraw, 0 other
    vtA: np.ndarray | None = None  # prep_amm: the pool after the row, raw coins
    vsA: np.ndarray | None = None  # ... virtual SOL, lamports
    rsA: np.ndarray | None = None  # ... real SOL, lamports
    fr: np.ndarray | None = None  # prep_amm: the pool's fee rate


def _pick(a, idx):
    return None if a is None else a[idx]


def _mask(cond) -> np.ndarray:
    return cond.fill_null(False).to_numpy(zero_copy_only=False).astype(bool)


def _col(tbl: pa.Table, name: str, dtype, fill):
    if name not in tbl.column_names:
        return np.full(tbl.num_rows, fill, dtype)
    c = tbl[name].combine_chunks()
    return c.fill_null(fill).to_numpy(zero_copy_only=False).astype(dtype, copy=False)


def _encode(col) -> tuple[np.ndarray, np.ndarray]:
    """(int codes, distinct strings) of a string column; the strings are in no particular order."""
    d = pc.dictionary_encode(col.combine_chunks() if hasattr(col, "combine_chunks") else col)
    codes = d.indices.fill_null(0).to_numpy(zero_copy_only=False).astype(np.int64, copy=False)
    return codes, np.array(d.dictionary.to_pylist(), dtype=str)


def _merge(parts: list[dict], kind: str) -> tuple[np.ndarray, np.ndarray]:
    """Codes of all files' rows into the sorted distinct strings of all files."""
    names, inv = np.unique(np.concatenate([p[kind + "_names"] for p in parts]), return_inverse=True)
    out, at = [], 0
    for p in parts:
        k = len(p[kind + "_names"])
        out.append(inv[at : at + k][p[kind + "_codes"]])
        at += k
    return names, np.concatenate(out)


def _sig_id(sig: str) -> int:
    return int.from_bytes(bytes(Signature.from_string(sig))[:8], "big", signed=True)


def _load(path: Path, extra: tuple[str, ...] = ()) -> tuple[pa.Table, set[str]]:
    names = set(pq.read_schema(path).names)
    want = ["lamports_mint", "event_type", "token_mint", "slot_number", "action", "user_wallet", "is_mayhem_mode"]
    want += ["sig8", "row", "signature", *extra, *SOURCE.values()]
    return pq.read_table(path, columns=[c for c in want if c in names]), names


def _rows(tbl: pa.Table, at: np.ndarray, names: set[str], events: dict[str, int]) -> dict:
    """The columns of a file's kept rows; `at` is their places in the file (the order when it has no `row`)."""
    mint_codes, mint_names = _encode(tbl["token_mint"])
    wallet_codes, wallet_names = _encode(tbl["user_wallet"].cast(pa.string()).fill_null(""))
    event_codes, event_names = _encode(tbl["event_type"])
    et_of = np.array([events[e] for e in event_names], np.int8)
    out = {
        "mint_codes": mint_codes,
        "mint_names": mint_names,
        "wallet_codes": wallet_codes,
        "wallet_names": wallet_names,
        "s": _col(tbl, "slot_number", np.int64, 0),
        "o": _col(tbl, "row", np.int64, 0) if "row" in names else at,
        "et": et_of[event_codes] if len(event_codes) else np.zeros(0, np.int8),
        "buy": _mask(pc.equal(tbl["action"], "buy")),
        "may": _col(tbl, "is_mayhem_mode", bool, False),
    }
    if "sig8" in names:
        out["sig"] = _col(tbl, "sig8", np.int64, 0)
    else:
        out["sig"] = np.array([_sig_id(x) for x in tbl["signature"].to_pylist()], np.int64)
    for k, src in SOURCE.items():
        out[k] = _col(tbl, src, np.float64, 0)
    return out


def _read_one(path: Path) -> dict:
    tbl, names = _load(path)
    keep = _mask(pc.and_(pc.equal(tbl["lamports_mint"], WSOL), pc.is_in(tbl["event_type"], pa.array(list(EVENTS)))))
    return _rows(tbl.filter(pa.array(keep)), np.flatnonzero(keep), names, EVENTS)


def from_pumpfundata(paths: list[Path]) -> Trades:
    """Read PumpFunData files (vendor or slim) into one table, sorted by mint, slot, row.

    Keeps the rows paid in WSOL whose event is create, swap or bonding_complete, as the research loader does.
    """
    parts = [_read_one(Path(p)) for p in paths]
    mints, m = _merge(parts, "mint")
    wallets, w = _merge(parts, "wallet")
    keys = ("s", "o", "sig", "et", "buy", "may", *FLOATS)
    cat = {k: np.concatenate([p[k] for p in parts]) for k in keys}
    order = np.lexsort((cat["o"], cat["s"], m))  # stable: ties keep path order
    cols = {k: cat[k][order] for k in ("s", "o", "sig", "et", "buy", "may", *FLOATS)}
    return Trades(m=m.astype(np.int32)[order], w=w.astype(np.int32)[order], mints=mints, wallets=wallets, **cols)


def completes(t: Trades) -> dict[str, int]:
    """The slot of each coin's first bonding_complete row: {mint: slot} of the coins that left the curve."""
    first = np.full(len(t.mints), np.iinfo(np.int64).max)
    r = t.et == 2
    np.minimum.at(first, t.m[r], t.s[r])
    done = np.flatnonzero(first < np.iinfo(np.int64).max)
    return dict(zip(t.mints[done].tolist(), first[done].tolist()))


def _read_amm_one(path: Path, completes: dict[str, int]) -> dict:
    tbl, names = _load(path, ("pool_address",))
    keep = pc.and_(pc.equal(tbl["lamports_mint"], WSOL), pc.is_in(tbl["event_type"], pa.array(list(AMM_EVENTS))))
    keep = pc.and_(keep, pc.is_in(tbl["token_mint"], pa.array(list(completes), pa.string())))
    keep = _mask(pc.and_(keep, pc.is_valid(tbl["pool_address"])))
    tbl, at = tbl.filter(pa.array(keep)), np.flatnonzero(keep)
    codes, mints = _encode(tbl["token_mint"])
    cs = np.array([completes[m] for m in mints.tolist()], np.int64)[codes] if len(codes) else np.zeros(0, np.int64)
    s = _col(tbl, "slot_number", np.int64, 0)
    win = (s >= cs) & (s <= cs + POOL_SLOTS)
    tbl, at = tbl.filter(pa.array(win)), at[win]
    out = _rows(tbl, at, names, AMM_EVENTS)
    out["pool_codes"], out["pool_names"] = _encode(tbl["pool_address"])
    act_codes, act_names = _encode(tbl["action"].fill_null(""))
    act_of = np.array([ACTIONS.get(a, 0) for a in act_names.tolist()], np.int8)
    out["act"] = act_of[act_codes] if len(act_codes) else np.zeros(0, np.int8)
    return out


def amm_from_pumpfundata(paths: list[Path], completes: dict[str, int]) -> AmmTrades:
    """Read PumpSwap files (vendor or slim) into one table, sorted by pool, slot, row.

    Keeps, as the research's `amm_reprice` loads them, the rows paid in WSOL whose event is create, swap or liquidity,
    of the coins in `completes` (mint -> slot of its first complete row on the curve), from that slot to POOL_SLOTS
    slots after it. The caller gives the day's files and the next day's 00 and 01 hours.
    """
    if not paths:
        raise ValueError("no PumpSwap files")
    parts = [_read_amm_one(Path(p), completes) for p in paths]
    mints, m = _merge(parts, "mint")
    wallets, w = _merge(parts, "wallet")
    pools, p = _merge(parts, "pool")
    keys = ("s", "o", "sig", "et", "buy", "may", "act", *FLOATS)
    cat = {k: np.concatenate([x[k] for x in parts]) for k in keys}
    order = np.lexsort((cat["o"], cat["s"], p))  # stable: ties keep path order
    return AmmTrades(
        m=m.astype(np.int32)[order],
        w=w.astype(np.int32)[order],
        p=p.astype(np.int32)[order],
        mints=mints,
        wallets=wallets,
        pools=pools,
        **{k: cat[k][order] for k in keys},
    )
