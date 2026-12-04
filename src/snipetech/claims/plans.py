"""The named claim plans (docs/research/2026-12-02-first-social-fee-claims.md, "The plan after both research runs").
Each is a plan as OKTech would run it: one claim sniper per layer, "First Claim Only" and "Snipe Everything" on in its
app. The live ladder runs them in order, each step only after the last one's checks and the owner's yes for its size:
landing-test (0.1 SOL), then claims-2, claims-5 and claims-10 (docs/roadmap.md, 3 Dec 13:50).

Research run 2 (3 Dec, checked) set the steps: one sniper, no layers (what layers add hangs on how sellers answer our
size, not yet measured); one sale of everything at 20 s, no take-profit, stop or ladder; never above 20 SOL a buy. The
slippage is 20 %: run 2 set 35 % because our own buy moves a small pool too, but re-priced on complete trade lists
(4 Dec, both checkers) the buys 35 % lets through after a 20-35 % rise lose (since 5 Nov, without the best 5 claims,
+0.16 SOL a day against +0.94 at the level landing). The tip 0.05 SOL is the research's assumption: the landing test
sets the tip that lands ahead of the claim bot."""

from __future__ import annotations

from .exits import Timer
from .landing import CLAIM_BLOCK, NEXT_BLOCK_FIRST
from .plan import Layer, Plan


def _step(sol: float, note: str) -> Plan:
    return Plan(f"claims-{sol:g}", CLAIM_BLOCK, (Layer(0.4, sol, Timer(20)),), tip_sol=0.05, slippage=0.2, note=note)


PLANS: dict[str, Plan] = {
    p.name: p
    for p in (
        Plan("landing-test", NEXT_BLOCK_FIRST, (Layer(0.4, 0.1, Timer(20)),),
             note="the first live step: 0.1 SOL on every first claim of 0.4 SOL or more, sold 20 s later, 10 claims "
                  "(about a week at the 1.6 claims a day of the last four weeks); it measures where OKTech's buy lands "
                  "after the claim, not profit; inside the standing yes"),
        _step(2.0, "live step 2, once the landing test passes: 2 SOL a claim for about 20 claims; needs the owner's yes "
                   "and a daily stop of about 6 SOL; checks the real fills against the model at our real landing and "
                   "which price OKTech's slippage is measured from"),
        _step(5.0, "live step 3: 5 SOL a claim for about 20 claims, the owner's yes; the same checks, and how much the "
                   "other wallets buy and sell in the 10 s after our buy"),
        _step(10.0, "the plan to size up to (research run 2, 3 Dec): 10 SOL on every first claim of 0.4 SOL or more, "
                    "sold 20 s later, for about 60 claims with a 20 SOL daily stop, the owner's yes; 15 and then 20 SOL "
                    "only if those claims show the sellers do not answer our size"),
    )
}  # fmt: skip
