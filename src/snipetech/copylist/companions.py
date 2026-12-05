"""Companions known on the day: wallets that habitually buy right behind a leader in his block (numpy only).

The port of the research's `tx_big_buyer`, `pass1` and the threshold of `companions()`
(docs/research/code/ct5/ct5_market.py). A leader's coin counts once per (leader, coin): his first buy of 0.1 SOL or
more. A follower of that coin is the big buyer of one of the next 5 transactions still in the leader's block.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pyarrow as pa

from snipetech.copylist.curve import TxIndex
from snipetech.copylist.frame import Trades

BIG_BUY = 0.1e9  # lamports
AHEAD = 5  # transactions behind the leader that make a follower
MIN_COINS = 5
MIN_SHARE = 0.5
SCHEMA = pa.schema([("leader", pa.string()), ("follower", pa.string()), ("n", pa.int64())])


@dataclass
class DayCounts:
    """One day's counts by wallet address: n coins per (leader, follower), and the coins of each leader."""

    leader: np.ndarray  # per pair
    follower: np.ndarray  # per pair
    n: np.ndarray  # per pair: coins where the follower was behind the leader
    coin_leader: np.ndarray  # per leader
    coins: np.ndarray  # per leader: his coins with a big first buy

    def to_table(self) -> pa.Table:
        """One table: a row per pair, then a row per leader with a null follower and n = his coins."""
        leader = np.concatenate([self.leader, self.coin_leader]).tolist()
        follower = self.follower.tolist() + [None] * len(self.coin_leader)
        n = np.concatenate([self.n, self.coins]).astype(np.int64)
        return pa.table(
            {
                "leader": pa.array(leader, pa.string()),
                "follower": pa.array(follower, pa.string()),
                "n": pa.array(n, pa.int64()),
            },
            schema=SCHEMA,
        )

    @classmethod
    def from_table(cls, table: pa.Table) -> DayCounts:
        leader = np.array(table["leader"].to_pylist(), dtype=str)
        follower = table["follower"].to_pylist()
        n = np.array(table["n"].to_pylist(), np.int64)
        isc = np.array([f is None for f in follower], bool)
        return cls(
            leader=leader[~isc],
            follower=np.array([f for f in follower if f is not None], dtype=str),
            n=n[~isc],
            coin_leader=leader[isc],
            coins=n[isc],
        )


def tx_big_buyer(t: Trades, ix: TxIndex) -> tuple[np.ndarray, np.ndarray]:
    """(per transaction: the wallet code of its first big buy, -1 if none; per row: the row is a big buy)."""
    big = t.buy & (t.et == 1) & (t.sol >= BIG_BUY)
    out = np.full(len(ix.tf), -1, np.int64)
    r = np.flatnonzero(big)
    tt, first = np.unique(ix.tx[r], return_index=True)  # rows are in transaction order: first occurrence
    out[tt] = t.w[r[first]]
    return out, big


def day_counts(t: Trades, ix: TxIndex) -> DayCounts:
    """The counts of one day; `t` is prep_curve's table and `ix` its tx_index."""
    nw = max(len(t.wallets), 1)
    bigw, big = tx_big_buyer(t, ix)
    r = np.flatnonzero(big)
    # the leader's first big row per (wallet, coin), in table order
    _, first = np.unique((t.cid[r].astype(np.int64) << 32) | t.w[r], return_index=True)
    mom = np.sort(first)  # keep table order
    lw = t.w[r[mom]].astype(np.int64)
    tr = ix.tx[r[mom]]
    mi_all, f_all = [], []
    for o in range(1, AHEAD + 1):
        tt = tr + o
        ok = tt <= ix.blast[tr]
        f = np.where(ok, bigw[np.minimum(tt, len(bigw) - 1)], -1) if len(bigw) else np.zeros(0, np.int64)
        m = ok & (f != -1) & (f != lw)
        mi_all.append(np.flatnonzero(m))
        f_all.append(f[m])
    mi, f = np.concatenate(mi_all), np.concatenate(f_all)
    mi, f = np.divmod(np.unique(mi * nw + f), nw)  # one follower once per (leader, coin)
    pk, n = np.unique(lw[mi] * nw + f, return_counts=True)
    pl, pf = np.divmod(pk, nw)
    cl, cn = np.unique(lw, return_counts=True)
    names = t.wallets
    return DayCounts(
        leader=names[pl].astype(str),
        follower=names[pf].astype(str),
        n=n.astype(np.int64),
        coin_leader=names[cl].astype(str),
        coins=cn.astype(np.int64),
    )


def companion_keys(days: list[DayCounts]) -> set[tuple[str, str]]:
    """Pairs whose n summed over `days` is at least max(5, half the leader's coins summed over the same days)."""
    pairs: dict[tuple[str, str], int] = {}
    coins: dict[str, int] = {}
    for d in days:
        for a, b, n in zip(d.leader.tolist(), d.follower.tolist(), d.n.tolist()):
            pairs[(a, b)] = pairs.get((a, b), 0) + n
        for a, c in zip(d.coin_leader.tolist(), d.coins.tolist()):
            coins[a] = coins.get(a, 0) + c
    return {k for k, n in pairs.items() if n >= max(MIN_COINS, MIN_SHARE * coins.get(k[0], 0))}
