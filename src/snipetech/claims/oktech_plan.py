"""OKTech ClaimSniper settings for a claim plan: one sniper per layer. Built and printed only; nothing here talks to
OKTech (creating or starting a sniper needs the owner's yes in chat, CLAUDE.md rule 1).

Known fields (docs/oktech-settings.md): `mode` "claimsniper", `claimGithubUsers`, `claimMintAddresses`,
`claimWalletClaims`, `claimMinSol`, and every mode's buying and auto-sell fields. Two switches of OKTech's form have no
known API name, so they are named in the notes for whoever sets the sniper up in OKTech's app: "Snipe Everything" (any
claim, not only listed users or coins) and "First Claim Only" (the first time a social user claims SOL)."""

from __future__ import annotations

from typing import Any

from ..config import Config
from ..oktech import MAX_STAGES, PlannedSniper, autosell, execution_params
from .exits import Exit, FillTakeProfit, Ladder, Timer
from .plan import Plan

MIN_PRIORITY_SOL, MIN_TIP_SOL = 0.001, 0.002  # OKTech's form minimums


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


def exit_autosell(ex: Exit, notes: list[str], sell_tip: float = 0.002, sell_priority: float = 0.0001) -> dict[str, Any]:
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


def claim_snipers(plan: Plan, tip: float = MIN_TIP_SOL, priority: float = MIN_PRIORITY_SOL, max_buys: int = 10,
                  sell_tip: float = 0.002, sell_priority: float = 0.0001,
                  cfg: Config | None = None) -> list[PlannedSniper]:  # fmt: skip
    """One `claimsniper` per layer, smallest claim first. `tip` / `priority` are each buy's bid (OKTech's minimums at
    least); `max_buys` is each sniper's cap on buys (OKTech's totalSnipes, not a hard limit: 4 buys on a cap of 3 on
    12 Nov)."""
    cfg = cfg or Config()
    prio, tip_amount = _r(max(MIN_PRIORITY_SOL, float(priority))), _r(max(MIN_TIP_SOL, float(tip)))
    layers = sorted(plan.layers, key=lambda x: x.min_claim)
    out, total = [], 0.0
    for n, layer in enumerate(layers, 1):
        notes: list[str] = []
        if prio > float(priority) or tip_amount > float(tip):
            notes.append(f"the bid is raised to OKTech's minimums: priority {prio:g} SOL, tip {tip_amount:g} SOL")
        sell = exit_autosell(layer.exit, notes, sell_tip, sell_priority)
        caps = max(1, min(100, int(max_buys)))
        config: dict[str, Any] = {
            "mode": "claimsniper", "claimMinSol": layer.min_claim,
            "claimGithubUsers": [], "claimMintAddresses": [], "claimWalletClaims": [],
            "buyAmount": _r(layer.buy_sol), "priorityFee": prio, "tipAmount": tip_amount,
            "singleSnipe": True, "totalSnipes": caps, "autoSell": sell, "extraParams": execution_params(),
        }  # fmt: skip
        if cfg.oktech.preconf:
            config["preconf"] = True
        total += layer.buy_sol
        notes += [
            "set in OKTech's app (no known API name): 'Snipe Everything' on and 'First Claim Only' on",
            (
                "slippage 20 % in OKTech's app: the plan buys only up to 20 % above the claim price (the research "
                "found the limit barely matters between 5 % and 50 %)"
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
                f"fees: priority {prio:g} + tip {tip_amount:g} SOL a buy, sales at {sell_tip:g} tip + "
                f"{sell_priority:g} priority SOL, no seed account"
                + (", preconfs requested" if config.get("preconf") else "")
            ),
            f"stops after {caps} buys (not a hard limit: OKTech bought 4 on a cap of 3 on 12 Nov)",
        ]
        name = f"snipetech claims {plan.name} {layer.min_claim:g}+"[:60]
        out.append(PlannedSniper("claim", f"{plan.name}:{layer.min_claim:g}", name, config, summary, notes))
    return out
