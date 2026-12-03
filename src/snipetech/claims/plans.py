"""The named claim plans (docs/research/2026-12-02-first-social-fee-claims.md). Each is a plan as OKTech would run it:
one claim sniper per layer, "First Claim Only" and "Snipe Everything" on in its app."""

from __future__ import annotations

from .exits import FillTakeProfit, Timer
from .landing import CLAIM_BLOCK, NEXT_BLOCK_FIRST
from .plan import Layer, Plan, layers_from_bands

PLANS: dict[str, Plan] = {
    p.name: p
    for p in (
        Plan("landing-test", NEXT_BLOCK_FIRST, (Layer(0.4, 0.1, Timer(20)),),
             note="the first live step: 0.1 SOL on every first claim of 0.4 SOL or more, sold 20 s later, about 10 "
                  "claims; it measures where OKTech's buy lands after the claim, not profit"),
        Plan("flat-25", CLAIM_BLOCK, (Layer(0.4, 25.0, Timer(20)),),
             note="25 SOL on every first claim of 0.4 SOL or more, sold 20 s later (research, 3 Dec morning)"),
        Plan("bot-sizes", CLAIM_BLOCK, layers_from_bands([(0.4, 10.0), (1.0, 15.0), (3.0, 20.0), (10.0, 25.0)], Timer(20)),
             note="the claim bot's own sizes by claim (10/15/20/25 SOL), sold 20 s later (research, 3 Dec morning)"),
        Plan("small-steady", CLAIM_BLOCK,
             layers_from_bands([(0.4, 1.0), (1.0, 2.0), (3.0, 5.0), (10.0, 10.0)], FillTakeProfit(((0.10, 1.0),))),
             note="1/2/5/10 SOL by claim, all sold at +10 % over our buy price or at 10 s (research, 3 Dec morning)"),
    )
}  # fmt: skip
