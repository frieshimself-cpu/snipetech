"""The trades table of the copy list, read from PumpFunData files or from the tape (numpy, pyarrow and sqlite3 only)."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from dataclasses import dataclass, fields, replace
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from solders.signature import Signature

log = logging.getLogger(__name__)

WSOL = "So11111111111111111111111111111111111111112"
EVENTS = {"create": 0, "swap": 1, "bonding_complete": 2}
AMM_EVENTS = {"create": 0, "swap": 1, "liquidity": 2}
ACTIONS = {"buy": 1, "sell": 2, "deposit": 3, "withdraw": 4}  # any other action: 0
POOL_SLOTS = 6000  # a coin's PumpSwap rows read from its curve's complete to this many slots after it
STANDARD_SOL = 30e9  # a standard curve's virtual SOL less its real SOL, lamports
CURVE_START = (STANDARD_SOL, 1.073e15, 0.0, 7.931e14)  # vs, vt, rs, rt of a new curve, as the vendor's create rows
TAPE_CHUNK = 100_000  # tape rows fetched at a time: about 0.7 kB each as Python rows, 0.1 kB as columns
TAPE_COLS = "mint, slot, pos, ev, sig, user, is_buy, quote, base, fee, q_after, b_after, r_base_after, ts"
# the day's curve trades by the time index (as Store.trade_pieces: left to choose, the planner may walk another)
CURVE_SQL = f"SELECT {TAPE_COLS} FROM trades INDEXED BY trades_ts WHERE ts >= ? AND ts < ? AND venue = 'curve'"
# one coin's PumpSwap trades by the coin index, from its complete to POOL_SLOTS slots after it
AMM_SQL = (
    f"SELECT {TAPE_COLS} FROM trades INDEXED BY trades_mint "
    "WHERE mint = ? AND slot >= ? AND slot <= ? AND venue = 'amm' AND ts >= ? AND ts < ?"
)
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


def _tape(db_path: Path) -> sqlite3.Connection:
    """The tape file, opened read-only and immutable (the hourly copy: nothing writes it while it is read)."""
    path = Path(db_path)
    if not path.is_file():
        raise FileNotFoundError(f"no tape file {path}")
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)


def tape_end(db_path: Path) -> int | None:
    """The time of the tape file's last trade, by the time index; None when it holds no trade."""
    with closing(_tape(db_path)) as con:
        (end,) = con.execute("SELECT MAX(ts) FROM trades").fetchone()
    return None if end is None else int(end)


def _columns(rows: list[tuple], n: int) -> list[tuple]:
    return list(zip(*rows)) if rows else [()] * n


def _strings(kind: str, values) -> dict:
    codes, names = _encode(pa.array(values, pa.string()))
    return {kind + "_codes": codes, kind + "_names": names}


def _trade_cols(rows: list[tuple]) -> dict:
    """Tape trades (TAPE_COLS) as columns: sol = quote, tok = base, fee, vs / vt = the reserves after the trade
    (q_after / b_after), rt = r_base_after, buy = is_buy, sig = the transaction id; pos and ev for the order."""
    mint, slot, pos, ev, sig, user, buy, quote, base, fee, q_after, b_after, r_base, ts = _columns(rows, 14)
    return {
        **_strings("mint", mint),
        **_strings("wallet", user),
        "s": np.array(slot, np.int64),
        "pos": np.array(pos, np.int64),
        "ev": np.array(ev, np.int64),
        "sig": np.fromiter(map(_sig_id, sig), np.int64, len(rows)),
        "buy": np.array(buy, bool),
        "sol": np.array(quote, np.float64),
        "tok": np.array(base, np.float64),
        "fee": np.array(fee, np.float64),
        "vs": np.array(q_after, np.float64),
        "vt": np.array(b_after, np.float64),
        "rt": np.array(r_base, np.float64),
        "ts": np.array(ts, np.float64),
    }


def _curve_part(rows: list[tuple]) -> dict:
    """A chunk of the tape's curve trades as swap rows; rs = vs - STANDARD_SOL (the tape keeps no real SOL)."""
    out = _trade_cols(rows)
    out["et"] = np.ones(len(rows), np.int8)
    out["rs"] = out["vs"] - STANDARD_SOL
    return out


def _event_part(rows: list[tuple], et: int) -> dict:
    """Launches (et 0) or completions (et 2), rows of (mint, slot, ts, sig), as the vendor's create and complete rows:
    no wallet, no amounts, a create the standard starting curve, a complete every reserve 0; at place 0."""
    mint, slot, ts, sig = _columns(rows, 4)
    n = len(rows)
    vs, vt, rs, rt = CURVE_START if et == 0 else (0.0, 0.0, 0.0, 0.0)
    return {
        **_strings("mint", mint),
        **_strings("wallet", [""] * n),
        "s": np.array(slot, np.int64),
        "pos": np.zeros(n, np.int64),
        "ev": np.zeros(n, np.int64),
        "sig": np.fromiter(map(_sig_id, sig), np.int64, n),
        "et": np.full(n, et, np.int8),
        "buy": np.zeros(n, bool),
        **{k: np.zeros(n) for k in ("sol", "tok", "fee")},
        **{k: np.full(n, v) for k, v in zip(("vs", "vt", "rs", "rt"), (vs, vt, rs, rt))},
        "ts": np.array(ts, np.float64),
    }


def _mayhem(con: sqlite3.Connection, mints: np.ndarray) -> np.ndarray:
    """Per mint: the tape's launch of the coin was in mayhem mode (False when the tape has no launch for it)."""
    names, found = mints.tolist(), set()
    for i in range(0, len(names), 500):
        part = names[i : i + 500]
        sql = f"SELECT mint FROM launches WHERE mayhem AND mint IN ({','.join('?' * len(part))})"
        found.update(r[0] for r in con.execute(sql, part))
    return np.array([x in found for x in names], bool)


def from_tape(db_path: Path, t0: int, t1: int) -> Trades:
    """Read the tape (the recorder's SQLite file, opened read-only and immutable: the hourly copy) from t0 to t1 into
    the trades table, as from_pumpfundata reads the vendor's files.

    Rows: the curve trades with t0 <= ts < t1 (sol = quote, tok = base, fee, vs / vt = q_after / b_after, rt =
    r_base_after; the tape keeps no real SOL, so rs = vs - 30 SOL: exact on a standard curve; on a mayhem one, whose
    vs - rs runs from 0.01 to 2,000 SOL, it is not the real SOL and often below 0, so a mayhem coin's strict sale cap
    differs from the vendor's, by far at times); the launches in the window as create rows and the completions in it
    as complete rows, as the vendor's (no wallet, no amounts; a create the standard starting curve, a complete every
    reserve 0). A launch only for a coin with a curve trade in the window: the tape's launches hold LaunchLab coins
    and curves quoted in another token too, whose trades are not here (a pump.fun coin nobody traded gives a copy
    nothing either). `may`: the coin's launch was in mayhem mode, on every row of the coin, its launch in the window
    or not (no launch on the tape: False).

    Order: by mint, slot, pos (the transaction's place in its block; creates and completes at 0, prep_curve ranks
    them first and last in their slot), transaction id, ev (the event's place in its transaction); `o` counts the rows
    in that order, one key that keeps a transaction's rows together where two transactions share a pos. A pos is the
    block index from the stream or the RPC, or an arrival or listing counter (the logs fallback, the backfill): the
    table does not say which, so no row is counted as without a block place; prep_curve's chain repair re-orders a
    block whose stored order breaks the coin reserve, and its log line counts those blocks.
    """
    t0, t1 = int(t0), int(t1)
    with closing(_tape(db_path)) as con:
        cur, parts = con.execute(CURVE_SQL, (t0, t1)), []
        while rows := cur.fetchmany(TAPE_CHUNK):
            parts.append(_curve_part(rows))
        traded = set(np.concatenate([p["mint_names"] for p in parts]).tolist()) if parts else set()
        made = con.execute("SELECT mint, slot, ts, sig FROM launches WHERE ts >= ? AND ts < ?", (t0, t1)).fetchall()
        done = con.execute("SELECT mint, slot, ts, sig FROM completions WHERE ts >= ? AND ts < ?", (t0, t1)).fetchall()
        parts += [_event_part([r for r in made if r[0] in traded], 0), _event_part(done, 2)]
        mints, m = _merge(parts, "mint")
        wallets, w = _merge(parts, "wallet")
        may = _mayhem(con, mints)
    keys = ("s", "pos", "sig", "ev", "et", "buy", *FLOATS)
    cat = {k: np.concatenate([p[k] for p in parts]) for k in keys}
    del parts
    order = np.lexsort((cat["ev"], cat["sig"], cat["pos"], cat["s"], m))
    m = m[order]
    log.info("tape curve: %d rows, %d coins, %s to %s", len(order), len(mints), t0, t1)
    return Trades(
        m=m.astype(np.int32),
        w=w.astype(np.int32)[order],
        o=np.arange(len(order), dtype=np.int64),
        may=may[m],
        mints=mints,
        wallets=wallets,
        **{k: cat[k][order] for k in ("s", "sig", "et", "buy", *FLOATS)},
    )


def _migration_pools(con: sqlite3.Connection, mints: list[str]) -> dict[str, str]:
    """mint -> the PumpSwap pool its migration names, for the coins the tape has a migration of."""
    out: dict[str, str] = {}
    for i in range(0, len(mints), 500):
        part = mints[i : i + 500]
        sql = f"SELECT mint, pool FROM migrations WHERE mint IN ({','.join('?' * len(part))})"
        out.update({mint: pool for mint, pool in con.execute(sql, part) if pool})
    return out


def amm_from_tape(db_path: Path, completes: dict[str, int], t0: int, t1: int) -> AmmTrades:
    """Read the tape's PumpSwap trades as amm_from_pumpfundata reads the vendor's: the coins in `completes` (mint ->
    slot of its complete on the curve), from that slot to POOL_SLOTS slots after it, with t0 <= ts < t1.

    The pool: the coin's migration pool, else the mint itself. The tape does not record which pool a trade was on, so
    a coin traded on two pools at once has them mixed into one. Per pool, rows in order of slot, pos, transaction id,
    ev, `o` counting them; the tape has no liquidity rows (et 1, act 1 buy or 2 sale; may False). sol is what the
    trader paid (quote + fee) or got (quote - fee), so prep_amm's fee rate is the fee over the gross; tok = base. The
    pool before each row: the row before's after (vt = its b_after, vs = rs = its q_after); before the pool's first
    row, that row's after less its trade (its fee part ignored). prep_amm then gives back the tape's own after-states
    on every row but each pool's last, whose after it computes by constant product, short of the pool's fee. Nothing
    to read: an empty table.
    """
    t0, t1, parts = int(t0), int(t1), []
    with closing(_tape(db_path)) as con:
        for mint, cs in sorted(completes.items()):
            rows = con.execute(AMM_SQL, (mint, int(cs), int(cs) + POOL_SLOTS, t0, t1)).fetchall()
            if rows:
                parts.append(_trade_cols(rows))  # a coin's rows at a time: few Python rows held at once
        parts = parts or [_trade_cols([])]
        mints, m = _merge(parts, "mint")
        pool_of = _migration_pools(con, mints.tolist())
    pools, pool_code = np.unique(np.array([pool_of.get(x, x) for x in mints.tolist()], dtype=str), return_inverse=True)
    wallets, w = _merge(parts, "wallet")
    keys = ("s", "pos", "ev", "sig", "buy", "sol", "tok", "fee", "vs", "vt", "rt", "ts")
    c = {k: np.concatenate([x[k] for x in parts]) for k in keys}
    del parts
    p = pool_code.reshape(-1)[m]
    order = np.lexsort((c["ev"], c["sig"], c["pos"], c["s"], p))
    p, m, w = p[order], m[order], w[order]
    c = {k: v[order] for k, v in c.items()}
    buy, base, quote, fee = c["buy"], c["tok"], c["sol"], c["fee"]
    first = np.r_[True, p[1:] != p[:-1]][: len(p)]
    vt = np.where(first, np.where(buy, c["vt"] + base, c["vt"] - base), np.r_[0.0, c["vt"][:-1]][: len(p)])
    vs = np.where(first, np.where(buy, c["vs"] - quote, c["vs"] + quote), np.r_[0.0, c["vs"][:-1]][: len(p)])
    n = len(p)
    log.info("tape PumpSwap: %d rows, %d pools", n, len(pools))
    return AmmTrades(
        m=m.astype(np.int32),
        s=c["s"],
        o=np.arange(n, dtype=np.int64),
        sig=c["sig"],
        w=w.astype(np.int32),
        et=np.ones(n, np.int8),
        buy=buy,
        sol=np.where(buy, quote + fee, quote - fee),
        tok=base,
        fee=fee,
        vs=vs,
        vt=vt,
        rs=vs.copy(),
        rt=c["rt"],
        ts=c["ts"],
        may=np.zeros(n, bool),
        mints=mints,
        wallets=wallets,
        p=p.astype(np.int32),
        pools=pools,
        act=np.where(buy, 1, 2).astype(np.int8),
    )
