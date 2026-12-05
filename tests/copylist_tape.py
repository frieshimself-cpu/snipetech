"""Tape files for the copylist tests: made-up trades, the 19 Nov tape fixture, and the vendor's fixture slice written
as the recorder writes the tape (the tape reader's rulings 1b and 3 inverted)."""

import csv
from pathlib import Path

import numpy as np
from solders.signature import Signature

from snipetech.copylist.curve import prep_amm
from snipetech.copylist.frame import Trades, amm_from_pumpfundata, completes, from_pumpfundata
from snipetech.models import Completion, Launch, Migration, Trade
from snipetech.store import Store

PACK_19NOV = Path(__file__).parent / "fixtures" / "graduation_pack_19nov_tape.tsv"


def sig_of(sig8: int) -> str:
    """A valid signature whose first 8 bytes are sig8: `frame._sig_id` reads sig8 back."""
    return str(Signature(int(sig8).to_bytes(8, "big", signed=True) + bytes(56)))


def trade(sig8, slot, pos, ev=0, *, mint="M", user="U", buy=True, quote=1_000_000, base=10_000, fee=12_500,
          q_after=31_000_000_000, b_after=10**15, r_base_after=7 * 10**14, ts=None, venue="curve",
          r_quote_after=None) -> Trade:  # fmt: skip
    return Trade(sig=sig_of(sig8), ev=ev, slot=slot, pos=pos, ts=slot if ts is None else ts, mint=mint, venue=venue,
                 user=user, is_buy=buy, quote=quote, base=base, fee=fee, fee_bps=0, q_after=q_after, b_after=b_after,
                 r_base_after=r_base_after, r_quote_after=r_quote_after)  # fmt: skip


def launch(mint, slot, sig8, ts=None, mayhem=False) -> Launch:
    return Launch(mint=mint, user="", creator="", name="", symbol="", uri="", bonding_curve="", slot=slot,
                  ts=slot if ts is None else ts, sig=sig_of(sig8), mayhem=mayhem)  # fmt: skip


def write_tape(path, trades=(), launches=(), completions=(), migrations=()) -> Path:
    """A tape file as the hourly copy is: written by Store, then closed (its WAL folded into the file)."""
    st = Store(path)
    st.add_trades(trades)
    st.add_launches(launches)
    st.add_completions(completions)
    st.add_migrations(migrations)
    st.close()
    return Path(path)


def pack_19nov() -> list[Trade]:
    """tests/fixtures/graduation_pack_19nov_tape.tsv as the server recorded it (as tests/test_lab.py reads it)."""
    with open(PACK_19NOV, newline="") as fh:
        return [
            Trade(sig=t["sig"], ev=int(t["ev"]), slot=int(t["slot"]), pos=int(t["pos"]), ts=int(t["ts"]),
                  mint=t["mint"], venue=t["venue"], user=t["user"], is_buy=t["is_buy"] == "1", quote=int(t["quote"]),
                  base=int(t["base"]), fee=int(t["fee"]), fee_bps=int(t["fee_bps"]), q_after=int(t["q_after"]),
                  b_after=int(t["b_after"]), r_base_after=int(t["r_base_after"] or 0), ix=t["ix"])
            for t in csv.DictReader(fh, delimiter="\t")
        ]  # fmt: skip


def _cumcount(keys: np.ndarray) -> np.ndarray:
    """Per row: how many earlier rows have the same key."""
    order = np.argsort(keys, kind="stable")
    k = keys[order]
    start = np.r_[True, k[1:] != k[:-1]][: len(k)]
    idx = np.arange(len(k))
    out = np.empty(len(k), np.int64)
    out[order] = idx - np.maximum.accumulate(np.where(start, idx, 0))
    return out


def _first_of_run(group: np.ndarray, place: np.ndarray) -> np.ndarray:
    """Per row: the place of the first row of its run (consecutive rows with the same group)."""
    start = np.r_[True, group[1:] != group[:-1]][: len(group)]
    return place[np.flatnonzero(start)][np.cumsum(start) - 1]


def _curve_twin(t: Trades) -> tuple[dict, list, list]:
    """A vendor-like curve table (rows by mint, slot, o) as the recorder writes it: each swap row a trade (quote = sol,
    base = tok, fee, q_after / b_after = vs / vt, r_base_after = rt, r_quote_after = rs), a create row a launch (its
    mayhem from the row), a coin's first complete row its completion. pos is the place of its transaction's first row
    (the vendor's row)."""
    sw = np.flatnonzero(t.et == 1)
    m, s, sig = t.m[sw], t.s[sw], t.sig[sw]
    run = np.cumsum(np.r_[True, (m[1:] != m[:-1]) | (s[1:] != s[:-1]) | (sig[1:] != sig[:-1])][: len(sw)])
    curve = {
        "venue": np.full(len(sw), "curve"),
        "sig8": sig,
        "slot": s,
        "pos": _first_of_run(run, t.o[sw]),
        "ts": t.ts[sw],
        "mint": t.mints[m],
        "user": t.wallets[t.w[sw]],
        "is_buy": t.buy[sw],
        "quote": t.sol[sw],
        "base": t.tok[sw],
        "fee": t.fee[sw],
        "q_after": t.vs[sw],
        "b_after": t.vt[sw],
        "r_base_after": t.rt[sw],
        "r_quote_after": t.rs[sw],
    }
    cr = np.flatnonzero(t.et == 0)
    cp = np.flatnonzero(t.et == 2)
    cp = cp[np.unique(t.m[cp], return_index=True)[1]]  # a coin's first complete row
    launches = [(str(t.mints[t.m[r]]), int(t.s[r]), int(t.ts[r]), int(t.sig[r]), bool(t.may[r])) for r in cr]
    return curve, launches, [(str(t.mints[t.m[r]]), int(t.s[r]), int(t.ts[r]), int(t.sig[r])) for r in cp]


def vendor_twin(curve_paths, amm_paths) -> dict:
    """The vendor's rows as the recorder writes them, as columns. Curve: `_curve_twin`. PumpSwap: the swap rows of each
    coin's main pool (most rows, the smaller pool code on a tie, as copies._pool_sales picks it) in prep_amm's block
    order, quote = sol - fee on a buy and sol + fee on a sale, q_after / b_after = prep_amm's vsA / vtA, r_quote_after
    none (NaN, written NULL: the recorder keeps none for PumpSwap), and a migration naming the pool, at its create row's
    slot, time and transaction (the pool's first row when it has none). pos is the place of its transaction's first row
    (prep_amm's order), ev the row's index among the rows of its signature (the tape's key is (sig, ev))."""
    t = from_pumpfundata(curve_paths)
    curve, launches, done_rows = _curve_twin(t)
    done = completes(t)
    a = prep_amm(amm_from_pumpfundata(amm_paths, done))
    npool = max(len(a.pools), 1)
    pk, n = np.unique(a.m.astype(np.int64) * npool + a.p, return_counts=True)
    pm, pp = np.divmod(pk, npool)
    best = np.lexsort((pp, -n, pm))
    first = np.r_[True, pm[best][1:] != pm[best][:-1]][: len(best)]
    main = np.full(len(a.mints), -1, np.int64)
    main[pm[best][first]] = pp[best][first]
    keep = np.flatnonzero((a.et == 1) & (a.p == main[a.m]))
    p, s2, sig2 = a.p[keep], a.s[keep], a.sig[keep]
    run2 = np.cumsum(np.r_[True, (p[1:] != p[:-1]) | (s2[1:] != s2[:-1]) | (sig2[1:] != sig2[:-1])][: len(keep)])
    buy = a.act[keep] == 1
    amm = {
        "venue": np.full(len(keep), "amm"),
        "sig8": sig2,
        "slot": s2,
        "pos": _first_of_run(run2, keep.astype(np.int64)),
        "ts": a.ts[keep],
        "mint": a.mints[a.m[keep]],
        "user": a.wallets[a.w[keep]],
        "is_buy": buy,
        "quote": np.where(buy, a.sol[keep] - a.fee[keep], a.sol[keep] + a.fee[keep]),
        "base": a.tok[keep],
        "fee": a.fee[keep],
        "q_after": a.vsA[keep],
        "b_after": a.vtA[keep],
        "r_base_after": np.zeros(len(keep)),
        "r_quote_after": np.full(len(keep), np.nan),
    }
    trades = {k: np.concatenate([curve[k], amm[k]]) for k in curve}
    trades["ev"] = _cumcount(trades["sig8"])
    moves = []
    for k in np.flatnonzero(main >= 0).tolist():
        rows = np.flatnonzero(a.p == main[k])
        made = rows[a.et[rows] == 0]
        r = int(made[0]) if len(made) else int(rows[0])  # the pool's create row, else its first
        sig8 = int(a.sig[r]) if len(made) else None
        moves.append((str(a.mints[k]), str(a.pools[main[k]]), int(a.s[r]), int(a.ts[r]), sig8))
    return {"trades": trades, "launches": launches, "completions": done_rows, "migrations": sorted(moves)}


def twin_objects(twin: dict) -> tuple[list, list, list, list]:
    """vendor_twin's columns as the recorder's records (Trade, Launch, Completion, Migration); a NaN real SOL is a trade
    without one (None, written NULL)."""
    c = twin["trades"]
    real = [None if np.isnan(x) else round(x) for x in c["r_quote_after"].tolist()]
    trades = [
        Trade(sig=sig_of(c["sig8"][i]), ev=int(c["ev"][i]), slot=int(c["slot"][i]), pos=int(c["pos"][i]),
              ts=round(c["ts"][i]), mint=str(c["mint"][i]), venue=str(c["venue"][i]), user=str(c["user"][i]),
              is_buy=bool(c["is_buy"][i]), quote=round(c["quote"][i]), base=round(c["base"][i]),
              fee=round(c["fee"][i]), fee_bps=0, q_after=round(c["q_after"][i]), b_after=round(c["b_after"][i]),
              r_base_after=round(c["r_base_after"][i]), r_quote_after=real[i])
        for i in range(len(c["sig8"]))
    ]  # fmt: skip
    launches = [launch(mint, slot, sig8, ts=ts, mayhem=may) for mint, slot, ts, sig8, may in twin["launches"]]
    done = [Completion(mint, slot, ts, sig_of(sig8)) for mint, slot, ts, sig8 in twin["completions"]]
    moves = [Migration(mint, pool, slot, ts, "" if sig8 is None else sig_of(sig8))
             for mint, pool, slot, ts, sig8 in twin.get("migrations", ())]  # fmt: skip
    return trades, launches, done, moves


def tape_from_vendor(path, curve_paths, amm_paths, extra=()) -> Path:
    """The vendor's files written as a tape file (vendor_twin), plus `extra` trades."""
    trades, launches, done, moves = twin_objects(vendor_twin(curve_paths, amm_paths))
    return write_tape(path, [*trades, *extra], launches, done, moves)


def tape_from_trades(path, t: Trades, unrecorded=()) -> Path:
    """A vendor-like curve table (a made-up market: tests/test_copylist_copies.Curve) written as a tape file
    (`_curve_twin`), the real SOL as the vendor's, 0 included; the coins in `unrecorded` as rows the recorder wrote
    before it kept the real SOL (r_quote_after NULL)."""
    curve, launches, done = _curve_twin(t)
    curve["r_quote_after"] = np.where(np.isin(curve["mint"], list(unrecorded)), np.nan, curve["r_quote_after"])
    curve["ev"] = _cumcount(curve["sig8"])
    trades, launches, done, _ = twin_objects({"trades": curve, "launches": launches, "completions": done})
    return write_tape(path, trades, launches, done)
