"""OKTech ClaimSniper settings for a claim plan: one sniper per layer. Built and printed only; nothing here talks to
OKTech (creating or starting a sniper needs the owner's yes in chat, CLAUDE.md rule 1).

Known fields (docs/oktech-settings.md): `mode` "claimsniper", `claimGithubUsers`, `claimMintAddresses`,
`claimWalletClaims`, `claimMinSol`, and every mode's buying and auto-sell fields. Two switches of OKTech's form have no
known API name, so they are named in the notes for whoever sets the sniper up in OKTech's app: "Snipe Everything" (any
claim, not only listed users or coins) and "First Claim Only" (the first time a social user claims SOL)."""

from __future__ import annotations

from typing import Any

from ..config import Config
from ..fees import OKTECH_MIN_PRIORITY_SOL as MIN_PRIORITY_SOL
from ..fees import OKTECH_MIN_TIP_SOL as MIN_TIP_SOL
from ..fees import SELL_SENDS_PER_SALE
from ..oktech import MAX_STAGES, PlannedSniper, autosell, execution_params
from .exits import Exit, FillTakeProfit, Ladder, Timer
from .plan import Plan

# Our 86 buys of 20 Nov used 50,908 to 79,304 compute units; OKTech asks for 150,000 by default and a leader ranks a
# send by its fee per unit asked, so the same priority ranks 1.5 times higher at 100,000, for nothing (research run of
# 3 Dec, T6, checked). Whether ClaimSniper honours the field has not been seen yet: the landing test shows it.
CLAIM_COMPUTE_UNITS = 100_000
# The buy that uses up OKTech's cap has been left unsold (2 of 4 on 5-6 Nov, about 5 of 21 on 23 Nov) and refused sends
# spend shots too, so the cap sits well above the buys wanted and the sniper is stopped by hand while it holds nothing.
CLAIM_MAX_BUYS = 20


def _r(x: float, nd: int = 4) -> float:
    return float(round(x, nd))


def _ladder_autosell(ex: Ladder, notes: list[str], sell_tip: float, sell_priority: float) -> dict[str, Any]:
    if ex.pieces > MAX_STAGES:
        raise ValueError(f"OKTech takes at most {MAX_STAGES} stages: a ladder of {ex.pieces} pieces does not fit")
    share = 100.0 / ex.pieces
    stages = [
        {"gainPercent": None, "sellPercent": 100 if j == ex.pieces - 1 else _r(share, 2), "delaySellAllSeconds": 0,
         "sellAfterMs": round((ex.start + j * ex.step) * 1000)}
        for j in range(ex.pieces)
    ]  # fmt: skip
    notes.append(
        "the ladder goes out as timed stages (sellAfterMs each, the last one 100 %): OKTech's form takes a timed "
        "stage (the one-stage timer), but a ladder of them has never run, and whether a stage's sellPercent is a "
        "share of the original position or of what is left is not known (the last stage sells what is left either way)"
    )
    return {"enabled": True, "stages": stages, "sellTipAmount": _r(sell_tip, 6), "sellPriorityFeeSol": _r(sell_priority, 6),
            "sellAfterSeconds": _r(ex.start + (ex.pieces - 1) * ex.step, 1), "sellPercent": 100}  # fmt: skip


def exit_autosell(ex: Exit, notes: list[str], sell_tip: float = 0.002,
                  sell_priority: float = MIN_PRIORITY_SOL) -> dict[str, Any]:  # fmt: skip
    """A claim exit as OKTech's autoSell."""
    if isinstance(ex, Timer):
        out = autosell({"max_hold_secs": ex.secs}, notes, sell_tip_sol=sell_tip, sell_priority_sol=sell_priority)
    elif isinstance(ex, Ladder):
        out = _ladder_autosell(ex, notes, sell_tip, sell_priority)
    elif isinstance(ex, FillTakeProfit):
        (*first, (gain, share)) = ex.stages
        params = {"take_profit": gain, "tp_sell_fraction": share, "max_hold_secs": ex.hold}
        if first:
            params["tp_stages"] = list(first)
        out = autosell(params, notes, sell_tip_sol=sell_tip, sell_priority_sol=sell_priority)
    else:
        raise TypeError(f"not a claim exit: {ex!r}")
    assert out is not None  # every claim exit sells
    return out


def sales_of(ex: Exit) -> int:
    """The most sales an exit makes: each one pays its tip and, on itself and its failed duplicates, the priority."""
    if isinstance(ex, Ladder):
        return ex.pieces
    if isinstance(ex, FillTakeProfit):
        return len(ex.stages) + (0 if sum(share for _, share in ex.stages) >= 1 - 1e-9 else 1)
    return 1


def round_trip_fees(ex: Exit, tip: float, priority: float, sell_tip: float, sell_priority: float) -> float:
    """SOL of OKTech fees for one buy and its sales: tip + priority on the buy; on each sale its tip, and its priority
    on the landed send and on about 1.47 failed duplicates (docs/oktech-playbook.md, 1d). Pump.fun's own fee is apart."""
    return tip + priority + sales_of(ex) * (sell_tip + SELL_SENDS_PER_SALE * sell_priority)


def claim_snipers(plan: Plan, tip: float | None = None, priority: float = MIN_PRIORITY_SOL,
                  max_buys: int = CLAIM_MAX_BUYS, sell_tip: float = 0.002, sell_priority: float | None = None,
                  compute_units: int | None = CLAIM_COMPUTE_UNITS, cfg: Config | None = None) -> list[PlannedSniper]:  # fmt: skip
    """One `claimsniper` per layer, smallest claim first. `tip` / `priority` are each buy's bid (OKTech's minimums at
    least; `tip` None: the plan's own); `max_buys` is each sniper's cap on buys (OKTech's totalSnipes, not a hard limit:
    4 buys on a cap of 3 on 12 Nov). A sale goes out at the buy's priority at least (`sell_priority` None: the buy's):
    OKTech sends it at the buy's priority when the sale's is set lower (46 of 47 sends since 8 Nov)."""
    cfg = cfg or Config()
    tip = plan.tip_sol if tip is None else tip
    prio, tip_amount = _r(max(MIN_PRIORITY_SOL, float(priority))), _r(max(MIN_TIP_SOL, float(tip)))
    slippage = round(100 * plan.oktech_slippage())
    asked_sell = prio if sell_priority is None else float(sell_priority)
    sell_prio = _r(max(prio, asked_sell), 6)
    layers = sorted(plan.layers, key=lambda x: x.min_claim)
    out, total = [], 0.0
    for n, layer in enumerate(layers, 1):
        notes: list[str] = []
        if prio > float(priority) or tip_amount > float(tip):
            notes.append(f"the bid is raised to OKTech's minimums: priority {prio:g} SOL, tip {tip_amount:g} SOL")
        if sell_prio > asked_sell:
            notes.append(f"a sale's priority below the buy's priority is not used: OKTech sends the sale at the buy's "
                         f"{prio:g} SOL (46 of 47 sends since 8 Nov), so the sale goes out at {sell_prio:g}")  # fmt: skip
        sell = exit_autosell(layer.exit, notes, sell_tip, sell_prio)
        caps = max(1, min(100, int(max_buys)))
        config: dict[str, Any] = {
            "mode": "claimsniper", "claimMinSol": layer.min_claim,
            "claimGithubUsers": [], "claimMintAddresses": [], "claimWalletClaims": [],
            "buyAmount": _r(layer.buy_sol), "priorityFee": prio, "tipAmount": tip_amount,
            "singleSnipe": True, "totalSnipes": caps, "autoSell": sell,
            "extraParams": execution_params(compute_units=compute_units),
        }  # fmt: skip
        if cfg.oktech.preconf:
            config["preconf"] = True
        total += layer.buy_sol
        fees = round_trip_fees(layer.exit, tip_amount, prio, sell_tip, sell_prio)
        notes += [
            "set in OKTech's app (no known API name): 'Snipe Everything' on and 'First Claim Only' on",
            (
                f"slippage {slippage} % in OKTech's app (no known API name): "
                + (
                    "the plan buys only up to that much above the claim price (the research found the limit barely "
                    "matters between 5 % and 50 % at small sizes)"
                    if plan.slippage is None
                    else f"our own {layer.buy_sol:g} SOL buy moves a small pool too, and at 20 % about a third of "
                    "10 SOL buys were refused (research run 2, T5)"
                )
            ),
            (
                f"scored at the landing '{plan.landing.name}', in world {plan.world}: the landing test says whether "
                "OKTech gets there"
            ),
        ]
        summary = [
            (
                f"buys {layer.buy_sol:g} SOL on every first claim of {layer.min_claim:g} SOL or more "
                f"(plan {plan.name}, sniper {n} of {len(layers)})"
            ),
            (
                f"with the snipers below it, a claim of {layer.min_claim:g} SOL or more buys {total:g} SOL in all; "
                f"the most one claim buys is {plan.biggest_buy():g} SOL"
            ),
            f"sells {layer.exit.describe()}",
            (
                f"fees: priority {prio:g} + tip {tip_amount:g} SOL a buy; a sale {sell_tip:g} tip + {sell_prio:g} "
                f"priority, the priority paid again by about 1.47 failed duplicate sends; about {fees:.2g} SOL a "
                f"round trip, {100 * fees / layer.buy_sol:.2g} % of the {layer.buy_sol:g} SOL buy, before pump.fun's "
                f"1.25 % a side; compute units {compute_units or 'OKTech default'}, no seed account"
                + (", preconfs requested" if config.get("preconf") else "")
            ),
            (
                f"stops after {caps} buys at most (not a hard limit: OKTech bought 4 on a cap of 3 on 12 Nov); the buy "
                "that uses up the cap has been left unsold, so stop the sniper by hand once it has the buys wanted "
                "and holds nothing"
            ),
        ]
        name = f"snipetech claims {plan.name} {layer.min_claim:g}+"[:60]
        out.append(PlannedSniper("claim", f"{plan.name}:{layer.min_claim:g}", name, config, summary, notes))
    return out
