"""Traders: wallets that buy the same coins in the same slots are one operator (numpy and pyarrow only)."""

from __future__ import annotations

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc


def _codes(col) -> tuple[np.ndarray, list]:
    d = pc.dictionary_encode(col).combine_chunks()
    return d.indices.to_numpy(zero_copy_only=False).astype(np.int64), d.dictionary.to_pylist()


def group_traders(copies: pa.Table, min_shared: int = 10, share: float = 0.5) -> dict[str, str]:
    """Wallet -> trader id (the smallest address of its group). Two wallets are one trader when they share at least
    `min_shared` distinct (coin, slot) buys and at least `share` of the smaller one's; groups are the connected
    components of that relation. Every wallet of the table has an entry."""
    wcode, wallets = _codes(copies["wallet"])
    if not wallets:
        return {}
    mcode, _ = _codes(copies["mint"])
    slot = copies["slot"].to_numpy(zero_copy_only=False).astype(np.int64)
    order = np.lexsort((slot, mcode))
    ms, ss = mcode[order], slot[order]
    new = np.ones(len(order), bool)
    new[1:] = (ms[1:] != ms[:-1]) | (ss[1:] != ss[:-1])
    gid = np.empty(len(order), np.int64)
    gid[order] = np.cumsum(new) - 1
    ng, nw = int(gid.max()) + 1, len(wallets)
    pair = np.unique(wcode * ng + gid)  # distinct (wallet, coin and slot), sorted by wallet
    w, g = pair // ng, pair % ng
    n = np.bincount(w, minlength=nw)
    o = np.argsort(g, kind="stable")
    w, g = w[o], g[o]
    start = np.flatnonzero(np.r_[True, g[1:] != g[:-1]])
    size = np.diff(np.r_[start, len(g)])
    end = np.repeat(start + size, size)  # each row's group end
    after = end - np.arange(len(g)) - 1  # rows behind it in its group
    left = np.repeat(np.arange(len(g)), after)
    cs = np.cumsum(after) - after
    right = left + 1 + (np.arange(int(after.sum())) - np.repeat(cs, after))
    a, b = np.minimum(w[left], w[right]), np.maximum(w[left], w[right])
    keys, shared = np.unique(a * nw + b, return_counts=True)
    ka, kb = keys // nw, keys % nw
    ok = (shared >= min_shared) & (shared >= share * np.minimum(n[ka], n[kb]))
    parent = list(range(nw))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for x, y in zip(ka[ok].tolist(), kb[ok].tolist(), strict=True):
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[ry] = rx
    best: dict[int, str] = {}
    for i, name in enumerate(wallets):
        r = find(i)
        if r not in best or name < best[r]:
            best[r] = name
    return {name: best[find(i)] for i, name in enumerate(wallets)}
