"""Each coin's curve rows in block order, and their transactions (numpy only).

The port of the research's `prep_curve`, `chain_blocks` and `tx_index` (docs/research/code/ct5/engine_lead.py).
PumpFunData gives no place in the block: a slot's rows come in the vendor file's order. The curve's reserves after
each row give the order back: a swap's token reserve before it (after + coins bought, or - coins sold) is the
previous row's reserve after.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace

import numpy as np

from snipetech.copylist.frame import Trades

log = logging.getLogger(__name__)


def chain_blocks(key_blk, X, Xa, first_in_group):
    """Put each block's rows in chain order: a row's value before (X) is the previous row's value after (Xa).

    key_blk: the block of each row (rows sorted by it); first_in_group: the row starts a new chain (a new coin or
    pool). Only a block of two rows or more with a break in the chain (more than 0.5 apart, at its first row or
    inside it) is re-ordered. It goes on from where the block before it ends (after that block's own re-ordering),
    or from nothing when it starts a group; the next row is the first that fits within 0.5, else the first head (an
    X that no remaining row's Xa equals), else the first remaining. Returns (perm, n_suspect, n_fixed): the rows in
    perm's order are in chain order.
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
