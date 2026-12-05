"""Each coin's curve rows in block order, and their transactions; each pool's PumpSwap rows likewise (numpy only).

The port of the research's `prep_curve`, `chain_blocks`, `tx_index` and `prep_amm`
(docs/research/code/ct5/engine_lead.py). PumpFunData gives no place in the block: a slot's rows come in the vendor
file's order. The curve's reserves after each row give the order back: a swap's token reserve before it (after +
coins bought, or - coins sold) is the previous row's reserve after.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace

import numpy as np

from snipetech.copylist.frame import AmmTrades, Trades

log = logging.getLogger(__name__)

CF = 0.0125  # the curve's fee on each side; also a pool's fee rate where its swaps show none


def chain_blocks(key_blk, X, Xa, first_in_group, lead=None):
    """Put each block's rows in chain order: a row's value before (X) is the previous row's value after (Xa).

    key_blk: the block of each row (rows sorted by it); first_in_group: the row starts a new chain (a new coin or
    pool); lead (optional): the row can only come first in its group (a pool's create or opening row). Only a block
    of two rows or more with a break in the chain (more than 0.5 apart, at its first row or inside it) is re-ordered.
    It goes on from where the block before it ends (after that block's own re-ordering), or from nothing when it
    starts a group, except that a block starting a group with a lead row keeps that row first and goes on from its
    Xa; the next row is the first that fits within 0.5, else the first head (an X that no remaining row's Xa equals),
    else the first remaining. Returns (perm, n_suspect, n_fixed): the rows in perm's order are in chain order.
    """
    n = len(X)
    perm = np.arange(n)
    if n == 0:
        return perm, 0, 0
    newb = np.r_[True, key_blk[1:] != key_blk[:-1]]
    bst = np.flatnonzero(newb)
    ben = np.r_[bst[1:], n]
    bad = np.zeros(n, bool)
    bad[1:] = ~first_in_group[1:] & (np.abs(X[1:] - Xa[:-1]) > 0.5)
    bid = np.cumsum(newb) - 1
    sus = np.zeros(len(bst), bool)
    sus[bid[bad]] = True
    sus &= (ben - bst) > 1
    tail = {}
    n_fixed = 0
    for g in np.flatnonzero(sus).tolist():
        st, en = int(bst[g]), int(ben[g])
        rem = list(range(st, en))
        cur = None if first_in_group[st] else tail.get(g - 1, Xa[st - 1])
        seq = []
        if first_in_group[st] and lead is not None and lead[st]:
            seq.append(rem.pop(0))
            cur = Xa[st]
        while rem:
            pick = None
            if cur is not None:
                for i in rem:
                    if abs(X[i] - cur) <= 0.5:
                        pick = i
                        break
            if pick is None:
                outs = {Xa[i] for i in rem}
                heads = [i for i in rem if X[i] not in outs]
                pick = heads[0] if heads else rem[0]
            seq.append(pick)
            rem.remove(pick)
            cur = Xa[pick]
        tail[g] = cur
        if seq != list(range(st, en)):
            perm[st:en] = seq
            n_fixed += 1
    return perm, int(sus.sum()), n_fixed


def _factorize(codes: np.ndarray) -> np.ndarray:
    """Dense int32 codes in order of first appearance, as pandas.factorize gives them."""
    _, first, inv = np.unique(codes, return_index=True, return_inverse=True)
    rank = np.empty(len(first), np.int32)
    rank[np.argsort(first)] = np.arange(len(first), dtype=np.int32)
    return rank[inv]


def prep_curve(t: Trades) -> Trades:
    """A new table: each coin's rows in block order, with `cid` (int32) filled.

    Coins are numbered in order of first appearance; `t` is sorted by mint, so in mint order. Inside a slot the
    create comes first and the complete last, each sub-block in `o` order, then chain_blocks puts the slot's swaps in
    the order of the token reserve.
    """
    cid = _factorize(t.m)
    rank = np.where(t.et == 0, 0, np.where(t.et == 1, 1, 2))  # create, swap, complete
    order = np.lexsort((t.o, rank, t.s, cid))  # stable: ties keep t's order
    c, s, r, et = cid[order], t.s[order], rank[order], t.et[order]
    vt, tok, buy = t.vt[order], t.tok[order], t.buy[order]
    X = np.where(et == 1, np.where(buy, vt + tok, vt - tok), vt)  # reserve before (creates, completes: as recorded)
    blk = (c.astype(np.int64) << 33) | s | (r.astype(np.int64) << 60)
    first = np.r_[True, c[1:] != c[:-1]]
    perm, n_suspect, n_fixed = chain_blocks(blk, X, vt, first)
    log.info("curve chain: suspect blocks %d, re-ordered %d", n_suspect, n_fixed)
    return replace(t, cid=cid).take(order[perm])


@dataclass
class TxIndex:
    """The transactions of a table in block order (after prep_curve), as the research's tx_index dict.

    A block is a coin's rows in one slot; a transaction is a run of rows of one block with the same `sig`.
    """

    tx: np.ndarray  # per row: its transaction
    key: np.ndarray  # per row: (coin << 33) | slot, int64
    tf: np.ndarray  # per transaction: its first row
    tl: np.ndarray  # per transaction: its last row
    blast: np.ndarray  # per transaction: the last transaction of its block
    tg: np.ndarray  # per transaction: its coin


def tx_index(t: Trades) -> TxIndex:
    """The transactions of `t`, whose rows are in block order (prep_curve's output)."""
    g, s, sig = t.cid, t.s, t.sig
    n = len(g)
    if n == 0:
        none = np.zeros(0, np.int64)
        return TxIndex(tx=none, key=none, tf=none, tl=none, blast=none, tg=g[:0])
    newb = np.r_[True, (g[1:] != g[:-1]) | (s[1:] != s[:-1])]
    newt = newb | np.r_[True, sig[1:] != sig[:-1]]
    tx = np.cumsum(newt) - 1
    tf = np.flatnonzero(newt)
    tl = np.r_[tf[1:] - 1, n - 1]
    blk = (np.cumsum(newb) - 1)[tf]
    blast = np.searchsorted(blk, blk, side="right") - 1  # blk is sorted: the last transaction with the same block
    return TxIndex(tx=tx, key=(g.astype(np.int64) << 33) | s, tf=tf, tl=tl, blast=blast, tg=g[tf])


def _ffill(v: np.ndarray, start: np.ndarray) -> np.ndarray:
    """v with each NaN replaced by the last number before it in its group; `start`: the row opens a group."""
    idx = np.arange(len(v))
    last = np.maximum.accumulate(np.where(np.isnan(v), -1, idx))
    opens = np.maximum.accumulate(np.where(start, idx, 0))
    return np.where(last >= opens, v[np.maximum(last, 0)], np.nan)


def prep_amm(a: AmmTrades) -> AmmTrades:
    """A new table: each pool's rows in block order, with the pool after each row and the pool's fee rate.

    PumpSwap rows carry the pool before the row. Rows are sorted by pool, slot, o; chain_blocks orders each (pool,
    slot) block by the coin reserve: the row's after is its before - coins bought (+ sold) for a swap, + coins deposited
    (- withdrawn) for liquidity; a create row (the tape's opening row) that comes first in its pool stays first, as it
    can only come first. After the row (vtA, vsA, rsA): the next row's before in the pool; for the pool's last
    row, from its own amounts (a swap by constant product, its real SOL moving as the virtual; liquidity adds or takes
    its coins and SOL); real SOL never below 0. The fee rate fr: a swap's fee over its gross SOL (a buy's SOL, a sale's
    SOL and fee) when between 0.1 % and 3 %, carried forward, then back, within the pool; CF where the pool has none.
    """
    order = np.lexsort((a.o, a.s, a.p))
    p, s, et, act, vt, tok = (x[order] for x in (a.p, a.s, a.et, a.act, a.vt, a.tok))
    buy, wd = act == 1, act == 4
    after = np.where(
        et == 1, np.where(buy, vt - tok, vt + tok), np.where(et == 2, np.where(wd, vt - tok, vt + tok), vt)
    )
    first = np.r_[True, p[1:] != p[:-1]][: len(p)]
    perm, n_suspect, n_fixed = chain_blocks((p.astype(np.int64) << 33) | s, vt, after, first, lead=et == 0)
    log.info("amm chain: suspect blocks %d, re-ordered %d", n_suspect, n_fixed)
    b = a.take(order[perm])
    p, et, vt, vs, rs, tok, sol, fee = b.p, b.et, b.vt, b.vs, b.rs, b.tok, b.sol, b.fee
    buy, wd = b.act == 1, b.act == 4
    nxt = np.r_[p[1:] == p[:-1], False][: len(p)]
    vtA, vsA, rsA = vt.copy(), vs.copy(), rs.copy()
    i = np.flatnonzero(nxt)
    vtA[i], vsA[i], rsA[i] = vt[i + 1], vs[i + 1], rs[i + 1]
    sw = ~nxt & (et == 1)
    vt_sw = np.where(buy, vt - tok, vt + tok)
    vs_sw = vs * vt / np.maximum(vt_sw, 1)
    vtA[sw], vsA[sw], rsA[sw] = vt_sw[sw], vs_sw[sw], np.maximum(rs + (vs_sw - vs), 0)[sw]
    lq = ~nxt & (et == 2)
    sg = np.where(wd, -1.0, 1.0)
    vtA[lq], vsA[lq], rsA[lq] = (vt + sg * tok)[lq], (vs + sg * sol)[lq], np.maximum(rs + sg * sol, 0)[lq]
    fr = np.where(et == 1, fee / np.maximum(np.where(buy, sol, sol + fee), 1), np.nan)
    fr = np.where((fr > 0.001) & (fr < 0.03), fr, np.nan)
    fr = _ffill(fr, np.r_[True, ~nxt[:-1]][: len(p)])
    fr = _ffill(fr[::-1], ~nxt[::-1])[::-1]
    return replace(b, vtA=vtA, vsA=vsA, rsA=rsA, fr=np.where(np.isnan(fr), CF, fr))
