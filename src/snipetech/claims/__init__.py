"""The first-claim strategy: buy a pump.fun coin in the seconds after its first social creator-fee claim and sell it into
the crowd that follows (docs/research/2026-12-02-first-social-fee-claims.md).

* model    — the pool arithmetic: constant product, our own SOL kept in the pool until we sell
* events   — a claim and the trades after it (the compact research file), world C (first-or-nothing snipers drop out)
* landing  — where our buy lands after the claim, and the price it buys at
* exits    — when each layer of the position sells: timer, ladder, OKTech's take-profit from our own average price
* plan     — a plan as OKTech runs it (one claim sniper per layer), scored claim by claim and day by day
* plans    — the named plans
* oktech_plan — OKTech ClaimSniper settings for a plan (built and printed, never sent)
"""
