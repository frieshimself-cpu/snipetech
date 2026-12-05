"""One day's copies: each big buy copied one trade behind (C1) and from the next block (A1), sold 10 s later
(numpy and pyarrow only).

The port of the research's `pass2x` (docs/research/code/ct5/ct5_place_size.py) with its strict reading, and of
`amm_reprice` (ct5_market.py), the PumpSwap sale of a coin that completes its curve before the sale.

A leader buy is a coin transaction whose own wallet (its first row's) nets coins and pays 0.95 SOL or more in its buys
(SOL and fee), inside the day. His run is that transaction and the next ones of his block that are his own or a
companion's, at most 12. Our places, counted in the coin's transactions:
    C1  behind the first one after his run, in his block or the next slot (behind his run when there is none);
        our slot is that transaction's
    A1  behind the first one after his block, in the next two slots (behind his block when there is none); our slot
        is that transaction's, his slot + 1 at the earliest
B SOL buys T = V s / (S + s) coins (s = B / (1 + CF)) on the curve as it is after that transaction. They are sold SALE
slots later into the curve as recorded after its last row before the sale's slot (strict): S T / (V + T), capped at
its real SOL, less CF. When the curve completes before that, they are sold on the coin's pool (less its fee rate), or
at the curve's last state when it has no pool rows. Costs:
    profit = sold - B - OKT;  net = profit - PLACE (B + profit)
The mixed reading (`net<tag>m`) keeps our buy in the curve and replays every later row of the coin up to the sale on
it: a buy adds its own SOL, a sale its own coins; the real SOL is capped as the strict one plus what was added.
A copy SALE slots or less after the last kept copy of the same leader, coin and place is dropped (once while held).
"""

from __future__ import annotations

import logging
import math
from datetime import UTC, date, datetime

import numpy as np
import pyarrow as pa

from snipetech.copylist.curve import CF, TxIndex, prep_amm
from snipetech.copylist.frame import STANDARD_SOL, AmmTrades, Trades

log = logging.getLogger(__name__)

OKT = 0.0075  # OKTech's round trip at its minimum bid, SOL
PLACE = 0.0097  # the sale's place behind others: a share of size + profit
SLOT_S = 0.2145  # seconds a slot
LEADER_MIN = 0.95e9  # what a leader buy pays at least, SOL and fee, lamports
RUN_MAX = 12  # transactions a run may take behind the leader
MAYHEM_TOL = 1e6  # a swap further than this from STANDARD_SOL (vs - rs) marks a mayhem coin, lamports
LANDINGS = ("A1", "C1")  # in the research's sort order
NONE = np.iinfo(np.int64).max


def size_tag(size: float) -> str:
    """A size's column tag, as the research's: 1 SOL "1", 0.2 SOL "02", 0.5 SOL "05", 2 SOL "2"."""
    return "1" if size == 1.0 else "02" if size == 0.2 else f"{size:g}".replace(".", "")


def schema(sizes=(0.2, 1.0, 2.0), left_out: int = 0) -> pa.Schema:
    """day_copies' columns; the metadata `left_out_data_end` counts the copies left out at the data's end."""
    cols = [
        ("wallet", pa.string()),
        ("mint", pa.string()),
        ("slot", pa.int64()),
        ("ts", pa.float64()),
        ("landing", pa.string()),
        ("lead_sol", pa.float64()),
        ("nbuy", pa.int64()),
        ("between", pa.int64()),
        ("n_after", pa.int64()),
        ("n_next", pa.int64()),
        ("our", pa.int64()),
        ("grad", pa.bool_()),
        ("grad_amm", pa.bool_()),
        ("may", pa.bool_()),
        ("launch", pa.bool_()),
        ("race_gap0", pa.bool_()),
    ]
    cols += [(f"net{size_tag(b)}", pa.float32()) for b in sizes]
    cols += [(f"net{size_tag(b)}m", pa.float32()) for b in sizes]
    return pa.schema(cols, metadata={"left_out_data_end": str(left_out)})


def day_copies(
    t: Trades,
    ix: TxIndex,
    comp: set[tuple[str, str]],
    amm: AmmTrades | None,
    *,
    day: date,
    sizes=(0.2, 1.0, 2.0),
    sale_s: float = 10.0,
) -> pa.Table:
    """Every kept copy of the day's leader buys at C1 and A1: one row per copy and place.

    t: prep_curve's table (the day's files and the next day's first hour); ix: its tx_index; comp: companion pairs
    (leader, follower) by address, a pair with a wallet absent from t ignored; amm: the PumpSwap rows of the coins that
    complete the curve (amm_from_pumpfundata), prepared here. Leader buys are those with ts in the UTC day. Columns
    as schema(): `slot` and `ts` the leader's, `our` our buy's slot, `between` 1 when a transaction is between his run
    (C1) or block (A1) and our buy, `n_after` his block's transactions after his run, `n_next` the coin's transactions
    in the next slot, `nbuy` his earlier net buys of the coin in t, `grad` the curve completes before the sale,
    `grad_amm` sold on the coin's pool, `may` a mayhem coin, `launch` his slot is the coin's create slot in t,
    `race_gap0` the transaction right after our place completes the curve (and it completes before the sale), and
    the strict nets `net<tag>` per size, null where our coins would exceed the curve's real coins, and the mixed nets
    `net<tag>m` (`mixed_vs`; the strict net for a coin that leaves the curve before the sale and for a mayhem
    coin). A copy whose sale (our + SALE) is after t's last slot is left out before once while held and counted in
    the schema's metadata.
    """
    sale = math.ceil(sale_s / SLOT_S)
    if not len(t):
        return schema(sizes).empty_table()
    ktf = ix.key[ix.tf]
    if t.cid is None or (np.diff(ktf) < 0).any():
        raise ValueError("day_copies needs prep_curve's table and its tx_index")
    tt, lw, lc, lsol, nbuy, lts = _leaders(t, ix, day)
    if not len(tt):
        log.info("%s: no leader buys", day)
        return schema(sizes).empty_table()
    may, comp_row, create_slot, mint = _coins(t)
    wtx = t.w[ix.tf]
    rend = _run_end(tt, lw, wtx, ix.blast, _pairs(t.wallets, comp), len(t.wallets))
    slot_l, bl = t.s[ix.tf[tt]], ix.blast[tt]
    c64 = lc.astype(np.int64) << 33
    lim1 = np.searchsorted(ktf, c64 | (slot_l + 1), "right") - 1  # the coin's last transaction up to his slot + 1
    lim2 = np.searchsorted(ktf, c64 | (slot_l + 2), "right") - 1  # ... up to his slot + 2
    vs, vt, rs, rt = t.vs / 1e9, t.vt, t.rs / 1e9, t.rt
    parts = []
    for k, land in enumerate(LANDINGS):
        if land == "C1":
            t2 = np.minimum(rend + 1, lim1)
            our, between = t.s[ix.tf[t2]], t2 - rend
        else:
            t2 = np.minimum(bl + 1, lim2)
            our, between = np.maximum(t.s[ix.tf[t2]], slot_l + 1), t2 - bl
        j = ix.tl[t2]
        i = np.flatnonzero((j < comp_row[lc]) & (vs[j] > 0) & (vt[j] > 0) & (t.et[j] != 2))
        parts.append((i, np.full(len(i), k), t2[i], our[i], between[i], j[i]))
    i, land, t2, our, between, j = (np.concatenate(x) for x in zip(*parts))
    c = lc[i]
    # the sale: the curve after its last row before the sale's slot, or its last state before its complete
    x = np.maximum(np.searchsorted(ix.key, (c.astype(np.int64) << 33) | (our + sale - 1), "right") - 1, j)
    grad = x >= comp_row[c]
    x = np.maximum(np.where(grad, comp_row[c] - 1, x), j)
    tok, net, net_m = {}, {}, {}
    for b in sizes:
        s_in = b / (1 + CF)
        T = vt[j] * s_in / (vs[j] + s_in)
        fits = T < rt[j]
        sold = np.minimum(vs[x] * T / (vt[x] + T), rs[x]) * (1 - CF)
        profit = sold - b - OKT
        tok[b] = np.where(fits, T, np.nan)
        net[b] = np.where(fits, profit - PLACE * (b + profit), np.nan)
        with np.errstate(all="ignore"):  # rows of complete coins carry zero reserves: they end up strict anyway
            vs_m = mixed_vs(vs, vt, j, x, s_in)
            k = vs[j] * vt[j]
            sold_m = np.minimum(vs_m - k / (k / vs_m + T), rs[x] + (vs_m - vs[x])) * (1 - CF)
        profit_m = sold_m - b - OKT
        net_m[b] = np.where(fits, profit_m - PLACE * (b + profit_m), np.nan)
    grad_amm = np.zeros(len(i), bool)
    g = np.flatnonzero(grad)
    if len(g) and amm is not None and len(amm):
        has, pool_net = _pool_sales(t.mints[mint], amm, c[g], our[g], {b: tok[b][g] for b in sizes}, sale, sizes)
        grad_amm[g[has]] = True
        for b in sizes:
            net[b][g[has]] = pool_net[b]
    strict_only = grad | may[c]  # coins that left the curve before the sale, and mayhem coins: the strict net
    for b in sizes:
        net_m[b] = np.where(strict_only, net[b], net_m[b])
    done_tx = np.full(len(comp_row), -1, np.int64)
    done = comp_row < len(t)
    done_tx[done] = ix.tx[comp_row[done]]
    race = grad & (done_tx[c] == t2 + 1)
    late = our + sale > int(t.s.max())
    n_late = int(late.sum())
    # once while held, per leader, coin and place, in the order of our slot (then of the leader's transaction)
    order = np.flatnonzero(~late)
    w_, c_, land_, our_ = lw[i[order]], c[order], land[order], our[order]
    srt = np.lexsort((tt[i[order]], our_, land_, c_, w_))
    w_, c_, land_, our_ = w_[srt], c_[srt], land_[srt], our_[srt]
    opens = np.r_[True, (w_[1:] != w_[:-1]) | (c_[1:] != c_[:-1]) | (land_[1:] != land_[:-1])][: len(srt)]
    r = order[srt[_once_while_held(opens, our_, sale)]]
    ir, cr = i[r], c[r]
    cols = {
        "wallet": t.wallets[lw[ir]],
        "mint": t.mints[mint[cr]],
        "slot": slot_l[ir],
        "ts": lts[ir],
        "landing": np.array(LANDINGS)[land[r]],
        "lead_sol": lsol[ir],
        "nbuy": nbuy[ir],
        "between": between[r],
        "n_after": (bl - rend)[ir],
        "n_next": (lim1 - bl)[ir],
        "our": our[r],
        "grad": grad[r],
        "grad_amm": grad_amm[r],
        "may": may[cr],
        "launch": slot_l[ir] == create_slot[cr],
        "race_gap0": race[r],
    }
    cols.update({f"net{size_tag(b)}": net[b][r].astype(np.float32) for b in sizes})
    cols.update({f"net{size_tag(b)}m": net_m[b][r].astype(np.float32) for b in sizes})
    out = schema(sizes, n_late)
    log.info("%s: %d leader buys, %d copies kept, %d left out at the data's end", day, len(tt), len(r), n_late)
    return pa.Table.from_arrays([pa.array(cols[f.name], f.type, from_pandas=True) for f in out], schema=out)


def mixed_vs(vs, vt, j, x, s_in) -> np.ndarray:
    """Virtual SOL in the curve at the sale under the mixed reading: our buy of s_in SOL at row j, then each later row
    of the coin up to row x as it was recorded, a buy adding its own SOL, a sale adding its own coins (constant product
    from the state at j). Rows with a zero reserve are skipped. vs in SOL; one step per row offset, all copies at once.
    """
    k = vs[j] * vt[j]
    n_rows = (x - j).astype(np.int64)
    order = np.argsort(-n_rows, kind="stable")
    n_o, j_o, k_o = n_rows[order], j[order], k[order]
    v = (vs[j] + s_in)[order].copy()
    neg = -n_o
    for i in range(int(n_o[0]) if len(n_o) else 0):
        n = int(np.searchsorted(neg, -i, side="left"))  # the copies with more than i rows to replay
        r = j_o[:n] + 1 + i
        d_s = vs[r] - vs[r - 1]
        d_t = vt[r] - vt[r - 1]
        good = (vs[r] > 0) & (vs[r - 1] > 0) & (vt[r] > 0) & (vt[r - 1] > 0)
        vn, kn = v[:n], k_o[:n]
        with np.errstate(all="ignore"):
            new = np.where(d_s > 0, vn + d_s, np.where(d_t > 0, kn / (kn / vn + d_t), vn))
        v[:n] = np.where(good, new, vn)
    out = np.empty_like(v)
    out[order] = v
    return out


def _leaders(t: Trades, ix: TxIndex, day: date):
    """The day's leader buys: (transaction, wallet, coin, SOL paid, earlier net buys, ts), in transaction order."""
    wtx = t.w[ix.tf]
    sw = np.flatnonzero((t.et == 1) & (t.w == wtx[ix.tx]))  # the swaps of each transaction's own wallet
    if not len(sw):
        e = np.zeros(0, np.int64)
        return e, e, e, e.astype(float), e, e.astype(float)
    tx = ix.tx[sw]
    opens = np.flatnonzero(np.r_[True, tx[1:] != tx[:-1]])
    tt = tx[opens]
    buy = t.buy[sw]
    nt = np.add.reduceat(np.where(buy, t.tok[sw], -t.tok[sw]), opens)
    cost = np.add.reduceat(np.where(buy, t.sol[sw] + t.fee[sw], 0.0), opens)
    lw, lc = wtx[tt], t.cid[ix.tf[tt]]
    nb = _earlier_buys(tt, lw, lc, nt > 0)
    day0 = datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp()
    ts = t.ts[ix.tf[tt]]
    sel = (nt > 0) & (cost >= LEADER_MIN) & (ts >= day0) & (ts < day0 + 86400)
    return tt[sel], lw[sel], lc[sel], cost[sel] / 1e9, nb[sel], ts[sel]


def _earlier_buys(tt, w, c, isbuy) -> np.ndarray:
    """Per transaction: the wallet's net buys of the coin in earlier transactions."""
    order = np.lexsort((tt, c, w))
    b = isbuy[order].astype(np.int64)
    before = np.cumsum(b) - b
    ws, cs = w[order], c[order]
    opens = np.r_[True, (ws[1:] != ws[:-1]) | (cs[1:] != cs[:-1])]
    out = np.empty(len(b), np.int64)
    out[order] = before - before[opens][np.cumsum(opens) - 1]
    return out


def _pairs(wallets: np.ndarray, comp: set[tuple[str, str]]) -> np.ndarray:
    """Companion pairs as leader * len(wallets) + follower codes, sorted; a pair with a wallet absent from the day is
    left out."""
    want = {x for pair in comp for x in pair}
    code = {x: k for k, x in enumerate(wallets.tolist()) if x in want}
    nw = len(wallets)
    return np.array(sorted(code[a] * nw + code[b] for a, b in comp if a in code and b in code), np.int64)


def _run_end(tt, lw, wtx, blast, pairs, nw) -> np.ndarray:
    """The last transaction of each leader's run: his own or a companion's transactions right behind him, in his block,
    at most RUN_MAX."""
    rend = tt.copy()
    active = np.ones(len(tt), bool)
    bl = blast[tt]
    for _ in range(RUN_MAX):
        nxt = rend + 1
        idx = np.flatnonzero(active & (nxt <= bl))
        wn = wtx[nxt[idx]]
        inrun = (wn == lw[idx]) | np.isin(lw[idx].astype(np.int64) * nw + wn, pairs)
        upd = idx[inrun]
        rend[upd] = nxt[upd]
        active[:] = False
        active[upd] = True
        if not len(upd):
            break
    return rend


def _coins(t: Trades):
    """Per coin: mayhem, its first complete row (NONE: none), its create's slot (-1: none), its mint code.

    Mayhem: any row of the coin carries `may` (the vendor flags its create row, the tape every row of the coin, so a
    coin created on an earlier day is found too), or a swap's vs - rs is off STANDARD_SOL (the real SOL, the vendor's
    or the one the recorder kept; where the tape did not record it, rs is vs - STANDARD_SOL or NaN, and only the flag
    finds a mayhem coin, whose NaN rs makes its strict nets null).
    """
    ncoin = int(t.cid.max()) + 1
    may = np.zeros(ncoin, bool)
    may[t.cid[t.may]] = True
    may[t.cid[(t.et == 1) & (np.abs(t.vs - t.rs - STANDARD_SOL) > MAYHEM_TOL)]] = True
    comp_row, create_row = np.full(ncoin, NONE), np.full(ncoin, NONE)
    r = np.flatnonzero(t.et == 2)
    np.minimum.at(comp_row, t.cid[r], r)
    r = np.flatnonzero(t.et == 0)
    np.minimum.at(create_row, t.cid[r], r)
    create_slot = np.where(create_row < len(t), t.s[np.minimum(create_row, len(t) - 1)], -1)
    mint = np.zeros(ncoin, np.int64)
    mint[t.cid] = t.m
    return may, comp_row, create_slot, mint


def _pool_sales(coin_mints, amm: AmmTrades, c, our, tok, sale, sizes):
    """amm_reprice: copies of coins that completed the curve before the sale, sold on the coin's pool (the one with
    most rows) as it is after its last row up to the sale's slot - 1, never before its first row; capped at its real
    SOL; less its fee rate. Returns (has a pool, per size the nets of those that have)."""
    coins = np.unique(c)
    code = {x: k for k, x in enumerate(amm.mints.tolist())}
    am = np.array([code.get(x, -1) for x in coin_mints[coins].tolist()], np.int64)
    a = prep_amm(amm.take(np.isin(amm.m, am[am >= 0])))
    if not len(a):
        return np.zeros(len(c), bool), {b: np.zeros(0) for b in sizes}
    npool = len(a.pools)
    pk, n = np.unique(a.m.astype(np.int64) * npool + a.p, return_counts=True)
    pm, pp = np.divmod(pk, npool)
    best = np.lexsort((pp, -n, pm))  # per mint: most rows first, the smaller pool code on a tie
    pm, pp = pm[best], pp[best]
    first = np.r_[True, pm[1:] != pm[:-1]]
    pool_of = np.full(len(amm.mints), -1, np.int64)
    pool_of[pm[first]] = pp[first]
    pool = np.where(am >= 0, pool_of[np.maximum(am, 0)], -1)[np.searchsorted(coins, c)]
    has = pool >= 0
    pid = pool[has]
    af = np.searchsorted(a.p, pid, "left")  # the pool's first row
    tgt = np.maximum(our[has] + sale - 1, a.s[af])
    akey = (a.p.astype(np.int64) << 33) | a.s
    x = np.maximum(np.searchsorted(akey, (pid << 33) | tgt, "right") - 1, af)
    vt, vs, rs, fr = a.vtA[x], a.vsA[x] / 1e9, a.rsA[x] / 1e9, a.fr[x]
    nets = {}
    for b in sizes:
        T = tok[b][has]
        sold = np.minimum(vs * T / (vt + T), np.maximum(rs, 0)) * (1 - fr)
        profit = sold - b - OKT
        nets[b] = np.where(np.isnan(T), np.nan, profit - PLACE * (b + profit))
    return has, nets


def _once_while_held(opens: np.ndarray, our: np.ndarray, hold: int) -> np.ndarray:
    """Rows sorted by group, then our slot (opens: the row starts a group): keeps each group's first row, then each
    first row more than `hold` slots after the last kept one, as the research's loop does, one kept row per group a
    step."""
    n = len(our)
    keep = np.zeros(n, bool)
    if not n:
        return keep
    gid = np.cumsum(opens) - 1
    o = our - our.min()
    key = gid * (int(o.max()) + hold + 1) + o
    nxt = np.searchsorted(key, key + hold, "right")  # the first row more than hold after, in the group or past it
    cur = np.flatnonzero(opens)
    while len(cur):
        keep[cur] = True
        nx = nxt[cur]
        inside = nx < n
        inside[inside] = gid[nx[inside]] == gid[cur[inside]]
        cur = nx[inside]
    return keep
