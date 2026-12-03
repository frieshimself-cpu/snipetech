"""A claim plan as OKTech runs it, scored claim by claim and day by day.

OKTech's ClaimSniper takes one buy amount a sniper and only a minimum claim (`claimMinSol`), so a plan is a list of
layers, one sniper each: on a first claim of at least a layer's minimum, that layer buys its own amount and sells by its
own exit. A big claim fires every layer below it, so its position is the sum of their amounts, and the layers buy one
after another at the landing. Whether two snipers both fire on one claim is not yet seen live (playbook § 2e).

A claim is bought only if the spot at the landing is at most `max_rise` above the claim price (OKTech's slippage refuses
the rest; the research's 20 %), and scored in world `world`: "A" as recorded, "C" with the snipers that only ever buy
first left out where we land ahead of them (events.without_late_first_buyers).

Costs: `round_trip` of the size (pump.fun both ways); each sniper that buys pays its bids once a claim (`bids`: the
buy's tip and priority, and its sale's; research run 2 found no figure had charged the buy's own transaction, 7.5 % of a
0.1 SOL buy); each sale after a layer's first pays `sale_fee_sol`. `slippage` is what to set in OKTech's app (None: the
`max_rise`), wider than `max_rise` when our own buy moves the pool too."""

from __future__ import annotations

import collections
import datetime
import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from .events import Claim, without_late_first_buyers
from .exits import Exit, layer_sales
from .landing import Landing, entry
from .model import BUY_PRIORITY_SOL, BUY_TIP_SOL, ROUND_TRIP, SALE_FEE_SOL, sale_proceeds, tokens_for


@dataclass(frozen=True)
class Layer:
    min_claim: float  # SOL: buys on every first claim of at least this much
    buy_sol: float
    exit: Exit


@dataclass(frozen=True)
class Plan:
    name: str
    landing: Landing
    layers: tuple[Layer, ...]
    max_rise: float | None = 0.2
    world: str = "C"
    round_trip: float = ROUND_TRIP
    sale_fee_sol: float = SALE_FEE_SOL
    note: str = ""
    tip_sol: float = BUY_TIP_SOL  # each buy's tip: scored here and the default of its OKTech settings
    bids_sol: float | None = None  # a sniper's bids for a buy and its first sale; None: from tip_sol (`bids`)
    slippage: float | None = None  # to set in OKTech's app; None: max_rise (20 % when that is None)

    def __post_init__(self):
        if not self.layers:
            raise ValueError("a plan needs at least one layer")
        if self.world not in ("A", "C"):
            raise ValueError(f"world is A or C, not {self.world!r}")
        if any(x.buy_sol <= 0 for x in self.layers):
            raise ValueError("every layer buys more than 0 SOL")

    def biggest_buy(self) -> float:
        return sum(x.buy_sol for x in self.layers)

    def bids(self) -> float:
        """SOL of OKTech bids one sniper pays on a claim it buys: the buy's tip and priority, and its sale."""
        if self.bids_sol is not None:
            return self.bids_sol
        return self.tip_sol + BUY_PRIORITY_SOL + SALE_FEE_SOL

    def oktech_slippage(self) -> float:
        if self.slippage is not None:
            return self.slippage
        return self.max_rise if self.max_rise is not None else 0.2


def layers_from_bands(bands: Iterable[tuple[float, float]], exit_: Exit) -> tuple[Layer, ...]:
    """(smallest claim, total SOL bought on such a claim) by band -> layers buying the difference at each step."""
    out, before = [], 0.0
    for min_claim, size in sorted(bands):
        if size < before:
            raise ValueError(f"a bigger claim buys at least as much: {size:g} SOL after {before:g} SOL")
        if size > before:
            out.append(Layer(min_claim, size - before, exit_))
        before = size
    return tuple(out)


def score(plan: Plan, claim: Claim) -> float | None:
    """SOL made on this claim after costs, or None when the plan does not buy it."""
    layers = [x for x in plan.layers if claim.claim_sol >= x.min_claim]
    if not layers:
        return None
    e = entry(claim, plan.landing)
    if plan.max_rise is not None and e.rise > plan.max_rise:
        return None
    seen = (without_late_first_buyers(claim, e.n_ahead) or claim) if plan.world == "C" else claim
    rest = seen.trades[e.n_ahead :]
    sizes = [x.buy_sol for x in layers]
    toks, total = [], 0.0
    v = claim.venue
    for s in sizes:
        before = tokens_for(total, e.spot, v)
        total += s
        toks.append(tokens_for(total, e.spot, v) - before)
    all_tokens = tokens_for(total, e.spot, v)
    sales = layer_sales([x.exit for x in layers], sizes, toks, rest, e.t_in, e.spot, v)
    got = sale_proceeds(total, e.spot, [(s.share * toks[s.layer] / all_tokens, s.spot) for s in sales], v)
    per_layer = collections.Counter(s.layer for s in sales)
    extra = sum(max(n - 1, 0) for n in per_layer.values())
    return got - total * (1 + plan.round_trip) - plan.bids() * len(layers) - plan.sale_fee_sol * extra


def _days(first: str, last: str) -> list[str]:
    d0, d1 = datetime.date.fromisoformat(first), datetime.date.fromisoformat(last)
    return [(d0 + datetime.timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]


def daily_summary(points: Sequence[tuple[str, float]], first_day: str, last_day: str) -> dict:
    """(ISO time, SOL) results -> the days from first_day to last_day; a day with no trade counts as 0."""
    by: dict[str, float] = collections.defaultdict(float)
    for t, v in points:
        if first_day <= t[:10] <= last_day:
            by[t[:10]] += v
    days = _days(first_day, last_day)
    vals = [by.get(d, 0.0) for d in days]
    weeks: dict[tuple[int, int], float] = collections.defaultdict(float)
    for d, v in zip(days, vals):
        weeks[tuple(datetime.date.fromisoformat(d).isocalendar()[:2])] += v
    return {
        "first_day": first_day, "last_day": last_day, "days": len(days), "traded": len(by),
        "up": sum(v > 0 for v in vals), "down": sum(v < 0 for v in vals), "total": sum(vals),
        "mean": statistics.mean(vals), "median": statistics.median(vals), "worst": min(vals), "best": max(vals),
        "weeks": len(weeks), "weeks_up": sum(v > 0 for v in weeks.values()),
    }  # fmt: skip
