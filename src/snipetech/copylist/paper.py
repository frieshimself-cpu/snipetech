"""The paper: what a day's list would have made, each coin once (numpy and pyarrow only).

Rows are the listed wallets' choice rows (launch copies left out), valued at the mixed 1 SOL net less the checked
penalty; a race with no transaction between our place and the one that completes the curve (`race_gap0`) is a failed
buy that costs only the bid and a transaction fee. A coin already held (bought by an earlier copy of any listed wallet,
its sale not yet come) is not bought again.
"""

from __future__ import annotations

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from snipetech.copylist.rule import Listed, choice_rows

FEE = 0.000005  # the failed buy's transaction fee, SOL


def once_per_coin(rows: pa.Table, hold: int = 48) -> np.ndarray:
    """A bool mask aligned with `rows`: per coin, rows in slot order (ties by the table's order); one is kept when its
    slot is above `until` (-1 at first), and then until = slot + hold."""
    n = rows.num_rows
    keep = np.zeros(n, bool)
    if n == 0:
        return keep
    codes = pc.dictionary_encode(rows["mint"]).combine_chunks().indices.to_numpy(zero_copy_only=False)
    slot = rows["slot"].to_numpy(zero_copy_only=False).astype(np.int64)
    order = np.lexsort((slot, codes))  # stable
    m, s = codes[order], slot[order]
    until = np.full(int(m.max()) + 1, -1, np.int64)
    idx = np.arange(n)
    while len(idx):  # one round keeps the first row left of every coin
        first = np.ones(len(idx), bool)
        first[1:] = m[idx][1:] != m[idx][:-1]
        kept = idx[first]
        keep[order[kept]] = True
        until[m[kept]] = s[kept] + hold
        rest = idx[~first]
        idx = rest[s[rest] > until[m[rest]]]
    return keep


def paper_day(
    copies: pa.Table,
    listed: list[Listed],
    traders: dict[str, str],
    *,
    keep: str = "file",
    penalty: float = -0.0503,
    bid: float = 0.01,
) -> dict:
    """One day's paper for a list. `keep="trader"` keeps only each trader's listed wallet with the most window copies
    (ties: the smallest address); a wallet missing from `traders` is its own trader. The default penalty, -0.0503, is the
    checked one without the completion races: the paper prices each race itself as a failed buy, so the research's
    -0.056, which contains them, would count them twice."""
    if keep not in ("file", "trader"):
        raise ValueError(f"keep is 'file' or 'trader', not {keep!r}")
    names = [x.wallet for x in listed]
    rows = choice_rows(copies) if copies.num_rows else copies
    if rows.num_rows:
        rows = rows.filter(pc.is_in(rows["wallet"], value_set=pa.array(names, pa.string())))
    if keep == "trader" and rows.num_rows:
        chosen: dict[str, Listed] = {}
        for x in listed:
            t = traders.get(x.wallet, x.wallet)
            c = chosen.get(t)
            if c is None or (x.copies, c.wallet) > (c.copies, x.wallet):
                chosen[t] = x
        rows = rows.filter(
            pc.is_in(rows["wallet"], value_set=pa.array([c.wallet for c in chosen.values()], pa.string()))
        )
    isl = pc.fill_null(rows["launch"], False) if rows.num_rows else pa.array([], pa.bool_())
    launch_left_out = int(pc.sum(isl).as_py() or 0)
    if rows.num_rows:
        rows = rows.filter(pc.invert(isl))
    n = rows.num_rows
    race = (
        pc.fill_null(rows["race_gap0"], False).to_numpy(zero_copy_only=False).astype(bool) if n else np.zeros(0, bool)
    )
    net = rows["net1m"].cast(pa.float64()) if n else pa.array([], pa.float64())
    if n and net.null_count:
        raise ValueError("a copy row has no mixed net1: the table is broken")
    value = np.where(race, -(bid + FEE), net.to_numpy(zero_copy_only=False) + penalty) if n else np.zeros(0)
    once = once_per_coin(rows) if n else np.zeros(0, bool)
    sol_once = float(value[once].sum())
    top5: list[str] = []
    top5_sol = 0.0
    if once.any():
        who = rows["wallet"].to_numpy(zero_copy_only=False)[once]
        tid = np.array([traders.get(w, w) for w in who], dtype=object)
        ids, inv = np.unique(tid.astype(str), return_inverse=True)  # ids ascending
        sums = np.bincount(inv, weights=value[once], minlength=len(ids))
        pick = np.argsort(-sums, kind="stable")[:5]  # ties keep id order
        top5 = [str(ids[i]) for i in pick]
        top5_sol = float(sums[pick].sum())
    return {
        "copies": int(n),
        "sol_all": float(value.sum()),
        "copies_once": int(once.sum()),
        "sol_once": sol_once,
        "races_once": int((race & once).sum()),
        "launch_left_out": launch_left_out,
        "penalty": float(penalty),
        "bid": float(bid),
        "keep": keep,
        "top5": top5,
        "top5_sol": top5_sol,
        "top5_share": top5_sol / sol_once if sol_once > 0 else None,
    }
