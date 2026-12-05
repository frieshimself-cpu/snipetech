"""The daily list rule: who is listed on a day (numpy and pyarrow only).

The port of the research's `load_land` (launch copies priced at their A1 row), `run` and its rule
(docs/research/code/ct5/ct5_place_list.py), chosen with the strict 1 SOL net. A wallet is listed on a day when, in the
`window` days before it, it has at least `nmin` choice rows and their mean strict net1 is above `mmin`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc


@dataclass(frozen=True)
class Rule:
    window: int
    nmin: int
    mmin: float

    @classmethod
    def parse(cls, text: str) -> Rule:
        """ "7:20:0.10" -> Rule(7, 20, 0.10); ValueError on anything else."""
        parts = str(text).split(":")
        if len(parts) != 3:
            raise ValueError(f"a rule is window:nmin:mmin, e.g. 7:20:0.10, not {text!r}")
        try:
            return cls(int(parts[0]), int(parts[1]), float(parts[2]))
        except ValueError:
            raise ValueError(f"a rule is window:nmin:mmin, e.g. 7:20:0.10, not {text!r}") from None


RULES = {"7d10": Rule(7, 20, 0.10), "14d10": Rule(14, 20, 0.10), "7d05": Rule(7, 20, 0.05)}


@dataclass(frozen=True)
class Listed:
    wallet: str
    copies: int
    mean: float


def _codes(col: pa.ChunkedArray) -> np.ndarray:
    return pc.dictionary_encode(col).combine_chunks().indices.to_numpy(zero_copy_only=False).astype(np.int64)


def choice_rows(copies: pa.Table) -> pa.Table:
    """The C1 rows; a launch C1 row takes its A1 row's between, nets and race_gap0 (the first A1 row of its wallet,
    coin and slot, nulls without one). Rows without a strict net1 are dropped; the table's order is kept."""
    c1 = copies.filter(pc.equal(copies["landing"], "C1"))
    if c1.num_rows == 0:
        return c1
    launch = pc.fill_null(c1["launch"], False).to_numpy(zero_copy_only=False).astype(bool)
    if launch.any():
        a1 = copies.filter(pc.equal(copies["landing"], "A1"))
        src = _a1_source(c1, a1, launch)
        take = pa.array(np.where(src < 0, 0, src), mask=src < 0, type=pa.int64())
        mask = pa.array(launch)
        names = c1.column_names
        for name in names:
            if name == "between" or name == "race_gap0" or name.startswith("net"):
                if a1.num_rows == 0:
                    new = pa.nulls(c1.num_rows, c1.schema.field(name).type)
                else:
                    new = pc.take(a1[name], take).combine_chunks()
                c1 = c1.set_column(names.index(name), c1.schema.field(name), pc.if_else(mask, new, c1[name]))
    return c1.filter(pc.is_valid(c1["net1"]))


def _a1_source(c1: pa.Table, a1: pa.Table, launch: np.ndarray) -> np.ndarray:
    """For each C1 row the index of the first A1 row with its wallet, coin and slot (-1: none; -1 for non-launch)."""
    n1, na = c1.num_rows, a1.num_rows
    src = np.full(n1, -1, np.int64)
    if na == 0:
        return src
    both = pa.concat_arrays([c1["wallet"].combine_chunks(), a1["wallet"].combine_chunks()])
    mboth = pa.concat_arrays([c1["mint"].combine_chunks(), a1["mint"].combine_chunks()])
    wc, mc = _codes(pa.chunked_array([both])), _codes(pa.chunked_array([mboth]))
    key = wc * (int(mc.max()) + 1) + mc
    slot = np.concatenate([c1["slot"].to_numpy(), a1["slot"].to_numpy()])
    order = np.lexsort((slot, key))
    ks, ss = key[order], slot[order]
    new = np.ones(len(order), bool)
    new[1:] = (ks[1:] != ks[:-1]) | (ss[1:] != ss[:-1])
    gid = np.empty(len(order), np.int64)
    gid[order] = np.cumsum(new) - 1
    g1, ga = gid[:n1], gid[n1:]
    first = np.full(int(gid.max()) + 1, -1, np.int64)
    uniq, at = np.unique(ga, return_index=True)  # the first A1 row of each key
    first[uniq] = at
    src = first[g1]
    src[~launch] = -1
    return src


def choose(days: dict[date, pa.Table], day: date, rule: Rule) -> list[Listed]:
    """The wallets listed on `day`: the choice rows of the days from day - window up to the day before, per wallet
    copies >= nmin and mean strict net1 > mmin; the largest summed net1 first, ties by address."""
    parts = []
    for i in range(rule.window, 0, -1):
        t = days.get(day - timedelta(days=i))
        if t is not None and t.num_rows:
            rows = choice_rows(t)
            if rows.num_rows:
                parts.append(rows.select(["wallet", "net1"]))
    if not parts:
        return []
    allrows = pa.concat_tables(parts)
    net = allrows["net1"].cast(pa.float64())
    agg = (
        pa.table({"wallet": allrows["wallet"], "net1": net})
        .group_by("wallet")
        .aggregate([("net1", "sum"), ("net1", "count")])
    )
    wallets = agg["wallet"].to_pylist()
    total = agg["net1_sum"].to_numpy(zero_copy_only=False).astype(np.float64)
    count = agg["net1_count"].to_numpy(zero_copy_only=False).astype(np.int64)
    mean = total / count
    ok = np.flatnonzero((count >= rule.nmin) & (mean > rule.mmin))
    if not len(ok):
        return []
    names = np.array([wallets[i] for i in ok], dtype=object)
    by_addr = np.argsort(names, kind="stable")
    ok = ok[by_addr]
    pick = ok[np.argsort(-total[ok], kind="stable")]
    return [Listed(wallets[i], int(count[i]), float(mean[i])) for i in pick]
