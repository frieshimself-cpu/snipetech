"""When each layer of a claim position sells, and at which recorded spot (the research's szlib.hold / ladder / fill_tp).

A position is one or more layers (one OKTech claim sniper each), bought one after another at the landing. Each layer sells
its own tokens by its own exit:

* Timer — everything `secs` after the buy, at the last spot the tape saw by then;
* Ladder — `pieces` equal parts, the first `start` s after the buy, then every `step` s (the claim bot sells 10 parts
  from 3 s, 2 s apart);
* FillTakeProfit — OKTech's take-profit: each stage sells its share of the position once the pool's price, with all
  our SOL still in it, is `gain` above the layer's own average buy price, at the end of the block after the one that
  crossed it; what no stage sold goes `hold` s after the buy.

Spots are recorded spots (the pool without us); model.sale_proceeds adds back what is still ours."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import NamedTuple

from ..sim.exits import stage_pairs
from .events import Trade
from .model import pool_k


@dataclass(frozen=True)
class Timer:
    secs: float

    def __post_init__(self):
        if not self.secs > 0:
            raise ValueError(f"a timer sells after more than 0 s, not {self.secs:g}")

    def describe(self) -> str:
        return f"everything {self.secs:g} s after the buy"


@dataclass(frozen=True)
class Ladder:
    start: float
    step: float
    pieces: int

    def __post_init__(self):
        if self.pieces < 1 or self.start < 0 or self.step < 0 or (self.pieces > 1 and self.step <= 0):
            raise ValueError(f"a ladder sells 1 or more pieces from 0 s or later, a step above 0 apart, not {self}")

    def describe(self) -> str:
        last = self.start + (self.pieces - 1) * self.step
        return (f"{self.pieces} equal parts, the first {self.start:g} s after the buy, then every {self.step:g} s "
                f"(the last at {last:g} s)")  # fmt: skip


@dataclass(frozen=True)
class FillTakeProfit:
    stages: tuple[tuple[float, float], ...]  # (gain over the layer's own average buy price, share of the position)
    hold: float = 10.0

    def __post_init__(self):
        object.__setattr__(self, "stages", stage_pairs(self.stages, "take-profit stages"))
        if not self.stages or not self.hold > 0:
            raise ValueError("a take-profit needs at least one stage and a hold above 0 s")

    def describe(self) -> str:
        parts = ", ".join(f"{share:.0%} at +{gain:.0%}" for gain, share in self.stages)
        return f"{parts} over our own buy price; what is left {self.hold:g} s after the buy"


Exit = Timer | Ladder | FillTakeProfit


class Sale(NamedTuple):
    sec: float  # seconds after the claim (a take-profit: the trade that crossed its level)
    layer: int
    share: float  # of the layer's own tokens
    spot: float  # the recorded spot it sells at


def spot_at_sec(rest: Sequence[Trade], sec: float, default: float) -> float:
    """The spot after the last trade by `sec` seconds after the claim (`default` when there is none)."""
    upto = [t for t in rest if t.sec <= sec]
    return upto[-1].spot if upto else default


def spot_after_block(rest: Sequence[Trade], block: int, default: float) -> float:
    """The spot at the end of `block` (after its last trade; `default` when nothing traded by then)."""
    spot = default
    for t in rest:
        if t.block > block:
            break
        spot = t.spot
    return spot


def _sell(left: list[float], ours: list[float], i: int, share: float) -> float:
    """Take `share` of layer i's position off what it holds; its SOL in the pool goes down in proportion."""
    f = min(share, left[i])
    left[i] -= f
    ours[i] *= (1 - f / (left[i] + f)) if left[i] + f > 0 else 0.0
    return f


def layer_sales(exits: Sequence[Exit], sizes: Sequence[float], tokens: Sequence[float], rest: Sequence[Trade],
                t_in: float, entry_spot: float, venue: str | None = None) -> list[Sale]:  # fmt: skip
    """Every sale of every layer, in time order. `sizes` and `tokens` are each layer's SOL and tokens, `rest` the trades
    after our landing, `t_in` the seconds after the claim our buy lands, `entry_spot` the recorded spot it fills at,
    `venue` the pool's (model.pool_k)."""
    sales: list[Sale] = []
    timed: list[tuple[float, int, float]] = []
    for i, ex in enumerate(exits):
        if isinstance(ex, Timer):
            timed.append((t_in + ex.secs, i, 1.0))
        elif isinstance(ex, Ladder):
            timed.extend((t_in + ex.start + j * ex.step, i, 1.0 / ex.pieces) for j in range(ex.pieces))
        elif not isinstance(ex, FillTakeProfit):
            raise TypeError(f"not a claim exit: {ex!r}")
    sales.extend(Sale(sec, i, share, spot_at_sec(rest, sec, entry_spot)) for sec, i, share in timed)
    tps = [i for i, ex in enumerate(exits) if isinstance(ex, FillTakeProfit)]
    if tps:
        k = pool_k(entry_spot, venue)
        ours, left = list(sizes), [1.0] * len(exits)
        stage = dict.fromkeys(tps, 0)
        due, p = sorted(timed), 0
        for t in rest:
            while p < len(due) and due[p][0] < t.sec:  # a timed sale before this trade takes its SOL out of the pool
                _sell(left, ours, due[p][1], due[p][2])
                p += 1
            live = [i for i in tps if stage[i] < len(exits[i].stages) and t.sec <= t_in + exits[i].hold]
            if not live:
                if all(stage[i] >= len(exits[i].stages) or t.sec > t_in + exits[i].hold for i in tps):
                    break
                continue
            x = math.sqrt(t.spot * k) + sum(ours)
            mark = x * x / k
            for i in live:
                gain, share = exits[i].stages[stage[i]]
                if mark >= sizes[i] / tokens[i] * (1 + gain):
                    f = _sell(left, ours, i, share)
                    sales.append(Sale(t.sec, i, f, spot_after_block(rest, t.block + 1, entry_spot)))
                    stage[i] += 1
        for i in tps:
            if left[i] > 1e-9:
                end = t_in + exits[i].hold
                sales.append(Sale(end, i, left[i], spot_at_sec(rest, end, entry_spot)))
    return sorted(sales, key=lambda s: s.sec)
