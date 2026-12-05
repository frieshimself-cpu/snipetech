"""What a day's source holds whole, and the copies left out where it does not (numpy and pyarrow only).

A curve hole is a stretch of block time in which the source may not hold every curve trade; a PumpSwap gap one in which
it may not hold every PumpSwap trade of a coin that just left its curve. The tape says where it holds them: its
coverage records `tape` (the recorder's gap-free stretches, live.LiveWatcher._mark_tape) and `tape:amm_recent`
(amm_tape.amm_recent_covers). The vendor's files say it by the hours they have. The CLI works out a day's holes before
it takes a lab slot (and refuses a day with more than an hour of them); `leave_out` takes out the copies they touch, and
`marked` writes what was missing into the copies' schema metadata, beside `left_out_data_end`.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from datetime import UTC, datetime

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from snipetech.amm_tape import missing_spans
from snipetech.analysis.lab import SELL_SLOT_SECS
from snipetech.copylist.copies import SLOT_S
from snipetech.copylist.frame import Trades

KEY = ("wallet", "mint", "slot", "landing")  # one copy (copylist.check.KEY)
HOLES_KEPT = 50  # holes written into a day's metadata
SAID = 5  # holes named in a sentence
COUNTS = ("left_out_data_end", "left_out_gap", "left_out_amm_gap", "uncovered_secs", "amm_uncovered_secs")


def _number(x) -> bool:
    return isinstance(x, int | float) and not isinstance(x, bool)


def tape_holes(record: dict | None, t0: float, t1: float) -> list[list[float]]:
    """The curve holes of a tape file in [t0, t1]: what the merged spans of its coverage record `tape` leave out
    (amm_tape.missing_spans). No record, or none of its spans well formed: one hole, the whole window."""
    raw = (record or {}).get("spans")
    spans = [
        [float(s[0]), float(s[1])]
        for s in (raw if isinstance(raw, list) else [])
        if isinstance(s, list | tuple) and len(s) == 2 and _number(s[0]) and _number(s[1])
    ]
    return [[float(a), float(b)] for a, b in missing_spans(spans, float(t0), float(t1))]


def clip(holes, lo: float, hi: float) -> list[list[float]]:
    """The parts of the holes inside [lo, hi]."""
    return [[max(a, lo), min(b, hi)] for a, b in holes if min(b, hi) > max(a, lo)]


def secs_inside(holes, lo: float, hi: float) -> float:
    """How many seconds of [lo, hi] the holes take."""
    return float(sum(b - a for a, b in clip(holes, lo, hi)))


def amm_hours_cover(have, start: float, end: float) -> bool:
    """Whether the vendor's PumpSwap files hold [start, end] whole: every UTC hour it touches has its file among those
    the source reads (`have`: the starts of those hours, unix seconds)."""
    return all(h * 3600 in have for h in range(int(start // 3600), int(end // 3600) + 1))


def in_words(holes) -> str:
    """The holes as UTC times, at most SAID of them, then how many more."""

    def at(x: float) -> str:
        return datetime.fromtimestamp(x, UTC).strftime("%Y-%m-%d %H:%M:%S")

    said = ", ".join(f"{at(a)} to {at(b)}" for a, b in holes[:SAID])
    return said + (f" and {len(holes) - SAID} more" if len(holes) > SAID else "")


def leave_out(
    copies: pa.Table,
    t: Trades,
    holes,
    amm_covers: Callable[[float, float], bool],
    done: dict[str, int],
    sale_s: float = 10.0,
) -> tuple[pa.Table, pa.Table]:
    """day_copies' copies less those the source may not hold whole, applied after once while held (a copy we would
    have held still blocks the coin's later copies; we only cannot price it).

    A slot's block time is the block time of the first slot at or after it that has a row in `t` (prep_curve's table
    of the day; all rows of a slot share one block time). A copy's stretch is [its `ts`, the leader's block time, the
    block time of its sale slot, our + ceil(sale_s / SLOT_S) as day_copies counts it]. Left out, in this order:
    - `gap`: a curve hole [a, b] touches the stretch (a <= end and b >= start);
    - `amm_gap`: a graduated copy whose coin's PumpSwap trades the source may not hold from the block time of its
      first complete slot (`done`: frame.completes) to the sale's block time + SELL_SLOT_SECS (`amm_covers(start,
      end)`, asked once per stretch).
    Returns (the kept copies, their schema kept; the left-out copies' KEY columns and `why`)."""
    n = copies.num_rows
    if not n:
        return copies, _left(copies, np.zeros(0, bool), np.zeros(0, bool))
    slots, first = np.unique(t.s, return_index=True)
    times = t.ts[first]

    def block_time(s: np.ndarray) -> np.ndarray:
        k = np.searchsorted(slots, s, "left")
        return np.where(k < len(slots), times[np.minimum(k, len(slots) - 1)], np.inf)

    start = copies["ts"].to_numpy(zero_copy_only=False).astype(np.float64)
    our = copies["our"].to_numpy(zero_copy_only=False).astype(np.int64)
    end = block_time(our + math.ceil(sale_s / SLOT_S))
    gap = np.zeros(n, bool)
    for a, b in holes:
        gap |= (a <= end) & (b >= start)
    amm_gap = np.zeros(n, bool)
    grad = pc.fill_null(copies["grad"], False).to_numpy(zero_copy_only=False).astype(bool)
    g = np.flatnonzero(grad & ~gap)
    if len(g):
        mints = copies["mint"].to_numpy(zero_copy_only=False)[g]
        cs = np.array([done.get(m, -1) for m in mints.tolist()], np.int64)
        lo = np.where(cs >= 0, block_time(np.maximum(cs, 0)), -np.inf)  # no complete slot: covers nothing
        pairs, inv = np.unique(np.stack([lo, end[g] + SELL_SLOT_SECS], 1), axis=0, return_inverse=True)
        held = np.array([np.isfinite(a) and np.isfinite(b) and amm_covers(float(a), float(b)) for a, b in pairs], bool)
        amm_gap[g] = ~held[inv.reshape(-1)]
    out = gap | amm_gap
    return copies.filter(pa.array(~out)), _left(copies, out, amm_gap)


def _left(copies: pa.Table, out: np.ndarray, amm_gap: np.ndarray) -> pa.Table:
    gone = copies.filter(pa.array(out, pa.bool_())).select(list(KEY))
    why = np.where(amm_gap[out], "amm_gap", "gap")
    return gone.append_column("why", pa.array(why.tolist(), pa.string())).replace_schema_metadata(None)


def marked(copies: pa.Table, left: pa.Table, *, uncovered_secs: float, amm_uncovered_secs: float, holes) -> pa.Table:
    """The copies with what their source missed in their schema metadata, beside `left_out_data_end` (strings):
    `left_out_gap` and `left_out_amm_gap` (the copies leave_out took out for each), `uncovered_secs` (the curve
    holes' seconds inside the day), `amm_uncovered_secs` (the PumpSwap side's) and `holes` (JSON: the curve holes in
    whole seconds, widened outward, at most HOLES_KEPT)."""
    why = left["why"].to_pylist() if left.num_rows else []
    meta = dict(copies.schema.metadata or {})
    meta.update(
        {
            b"left_out_gap": str(why.count("gap")).encode(),
            b"left_out_amm_gap": str(why.count("amm_gap")).encode(),
            b"uncovered_secs": str(round(uncovered_secs)).encode(),
            b"amm_uncovered_secs": str(round(amm_uncovered_secs)).encode(),
            b"holes": json.dumps([[math.floor(a), math.ceil(b)] for a, b in holes[:HOLES_KEPT]]).encode(),
        }
    )
    return copies.replace_schema_metadata(meta)


def counts(table: pa.Table) -> dict:
    """A day's own coverage numbers from its copies' metadata (COUNTS), None for a key the build did not write."""
    meta = table.schema.metadata or {}
    out = {}
    for k in COUNTS:
        raw = meta.get(k.encode())
        out[k] = None if raw is None else int(raw)
    return out


def partial(table: pa.Table) -> dict | None:
    """What a day lacks, when its metadata shows a curve hole inside the day or a copy left out for one or for a
    PumpSwap gap: {uncovered_secs, left_out_gap, left_out_amm_gap}. None for a whole day, and for a build from before
    these keys."""
    c = counts(table)
    keys = ("uncovered_secs", "left_out_gap", "left_out_amm_gap")
    if any(c[k] is None for k in keys) or not any(c[k] for k in keys):
        return None
    return {k: c[k] for k in keys}
