# The claim plan (claims-10) re-priced on complete trade lists (4 Dec 2026, study CL)

Run 8 found the claim plan's history resting on Dune trade lists that miss every PumpSwap `sell_v2` sale since 12 Oct,
a model that scored graduated coins as curve coins, and a flat 3 % fee (docs/roadmap.md, 4 Dec 13:00). Study CL priced
it again: CL1 end to end on the vendor's complete rows, CL2 independently from the repo's own code with the bots' real
fills, each with two checkers, and one synthesis that merged both with its own engine. Finished about 18:40 UTC.

The plan: 10 SOL on every first social fee claim of 0.4 SOL or more, everything sold at 20 s, real pump.fun fees and
OKTech's 0.0555 SOL a claim, "world C" (the first-or-nothing claim bots do not buy behind a buy of ours), sellers after
our buy selling the tokens they really sold.

## The answer

**On paper, yes, but only at a landing nobody has shown we can buy.** At the study's "level" spot it makes about +5.5 SOL
a day since 1 Sep. First in the next block, the last month is break-even. Without the best 5 claims, the last 14 days
lose at every landing.

SOL a day [90 % range]:

| | 1 Sep-11 Oct | 12 Oct-4 Nov | 5 Nov-4 Dec | last 14 days | all (94.5 days) |
|---|---|---|---|---|---|
| level | +7.3 | +3.2 | +5.0 [+1.9, +8.7] | +4.9 | +5.5 [+4.0, +7.2] |
| level, without the best 5 | +4.7 | +1.2 | +0.8 | −0.1 | +4.0 |
| first in the next block | +3.5 | +2.2 | +0.2 [−0.9, +1.2] | +1.6 | +2.1 |
| next block, without the best 5 | +1.9 | +0.5 | −0.8 | −0.1 | +1.4 |

There are 321 claims; 281 are bought at level and 223 at the next block. In the last 14 days one claim made +44 of the
+69 SOL.

**"Level" is not level with the claim bots: it is ahead of them.** Before 5 Nov the level spot sat 11-12 ms after the
claim, ahead of the first claim bot at about 18 ms; since then 32 ms against the bot's 30. 62 % of the profit (88 % since
5 Nov) needs us ahead of a bot that only buys when it is first.

**At fixed landings** (CL2's checker, world C, 20 % limit; SOL a day):

| ms after the claim | 1 Sep-4 Dec | 5 Nov-4 Dec |
|---|---|---|
| 5 | +8.34 | +6.30 |
| 25 | +5.01 | +6.22 |
| 30 | +4.27 | +4.50 |
| 50 | +3.08 | +3.01 |
| 90 | +2.80 | +2.79 |
| 100 | +2.16 | +1.02 |
| 125 | +1.65 | −0.05 |
| 200 | +1.49 | −0.08 |
| 500 | +1.14 | −0.44 |
| 1000 | +1.08 | −0.46 |

At run 7's expected ClaimSniper landing (23-205 ms after the claim) it is about +2.4 a day over all days, +1.5 since
5 Nov, and about 0 without the best 5. So at the landing OKTech most likely buys, the plan does not pay this month.

## What changed against the old numbers

The old numbers were +8.33 a day since 1 Sep and +6.61 a day on 5 Nov - 2 Dec; the new ones are +5.5 and +5.0. Nearly
all of the drop is one fix: a seller who trades after our buy now sells the tokens it really sold, not the SOL it took
out on the chain. That costs 300-320 SOL on the same 281 claims, about −3.2 a day; two checkers recomputed it. Complete
lists, real venues, depths and fees change little in total, though single claims moved (the best one, 5Vz1w7Hy, fell from
+84 to +44).

- CL1's headline of +6.62 used a seller rule the brief rules out; under the brief's rule it is +5.45. CL2's +5.60 is
  +5.52 after three fixes. The merged table gives +5.55.
- The "1.00x model to bot" check is true by construction. The real comparison: the plan's exit, in the bot's place,
  makes 0.82x what the bot made.
- The bot that makes this trade for real (8GRAF): +47 % on its October claims; in November +14 % on the 24 claims where
  it sold its whole bag inside the list (+30 % on all 25); −13 % on its 8 December claims (−22 SOL). On those 8 December
  claims the model gives us +9.70 SOL at 10 SOL.
- Two re-pricings agree on 310 of 321 claims within 0.5 SOL; the synthesis recomputed the other 11 (together under
  0.2 SOL a day).
- Not measured by anyone: how the crowd reacts to our 10 SOL (the checkers' what-ifs cost 1-3 SOL a day at level), and
  where ClaimSniper really lands.

## What follows for the live ladder (applied 4 Dec)

- **The landing test is judged on the new curve** (`claims check`, `src/snipetech/claims/landing_check.py`: the
  5 Nov - 4 Dec column above, 6.30 SOL a day at the front). Full value (three quarters) now needs about 29 ms after the
  claim, go (a third) about 95 ms, and from 125 ms on a buy keeps nothing. The old curve's go mark, about 230 ms, would
  have passed a losing landing. Sizing up still needs 7 of 10 buys in the claim's block, ahead of the claim bot and let
  through by the 20 % limit: in practice within about 30 ms. Fills 30-100 ms after the claim: no further than 2 SOL.
  Mostly beyond 100 ms or in the next block: stop.
- **Slippage 20 %, not 35 %** (`src/snipetech/claims/plans.py`). At 35 % the extra buys, those after a 20-35 % rise,
  lose: since 5 Nov, without the best 5 claims, +0.16 SOL a day against +0.94 at the level landing; at run 7's landing
  with crowd buys failing above +20 %, P3 +0.62 against +1.56.
- **Size.** 10 SOL is the ceiling (20 SOL makes less). 5 SOL earns nearly as much and holds up better if the crowd balks;
  expect to stop at 5 unless fills come within 30 ms.
- **Keep** the 20 s exit and every claim of 0.4 SOL or more. Judge the money over a month, not days: a few claims carry
  it. Each size step needs the owner's yes.
- **The 0.1 SOL landing test** stays where it was: not started, waiting for the owner. It is the only way to learn where
  ClaimSniper lands, but at OKTech's likely landing the plan does not pay this month. A fast bot of our own could aim at
  the first 30 ms; the speed test (docs/own-buyer.md) times claims as one of its triggers.

The studies' scripts, per-claim tables and the merged engine are in the session's scratchpad (`dune/tracks/CL1`, `CL2`,
their checkers, and `CL-SYN`: `syn_final.csv`, `syn_final.txt`, `syn_engine.py`); they were not copied into the repo.
