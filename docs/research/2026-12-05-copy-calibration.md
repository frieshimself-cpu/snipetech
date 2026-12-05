# Study CT, part 1: does the paper engine reproduce our real copies? (5 Dec 2026)

Run 9's one copy lead (docs/research/2026-12-04-run-9-four-new-segments.md, lead 1) rests on the R9D checker's curve
engine. That engine says copies of Cupseyy and Gake Side, sold 10 s later, make +0.10 to +0.12 SOL a 1 SOL copy when
they land three trades behind the leader's run. Our live copies of 20-24 Nov did not show such a profit. So study CT
(scratchpad `dune/BRIEF_CT.md`) first asks one question: does the engine give our real copies the result they really
had? This is that first part. It was done in the session itself, because the research run still waits for the
owner's approval in the app.

## The answer: yes, to within 1 % of the copy's size

- **The buy is exact.** The coins the engine gives our buy match the coins we really got, to 0.0 %, on all 48 copies.
- **The sale is exact at the sale's real place in its block:** median 0.0 %, mean −0.01 %.
- **The engine's one bias: it sells first in the sale's block.** Our real sales landed behind other trades of the
  coin in 18 of 48 copies, and behind other sales in 10. When that happened it cost 2.4 % of the sale's value; over
  all copies, 0.9 %. The worst case was the copy exit behind Cupseyy on 20 Nov (coin FARLB5, 17 %). A sale timed to
  "when the leader sells" lands behind his own sale and behind his followers' sales.
- **In total:** at our real places and sales the engine says −1.68 SOL. The real result was −1.99 SOL, on 34.1 SOL
  bought. Both figures are before bids, tips and OKTech's fee. Per copy, that is −0.026 against −0.033 a SOL of size,
  with a mean miss of 0.012.

So the lead's paper numbers are not an artefact of the pricing. Corrected for the sale's place, they shrink by about
0.01 SOL a 1 SOL copy: Cupseyy three trades behind is about +0.09, Gake Side about +0.105. Our live copies lost
because of whose buys they copied, where they landed and what they bid. The engine did not flatter them.

## Every group of copies

| Copies | n | Real (SOL per SOL of size) | Engine at our real place and sale | Engine minus real | Mean miss |
|---|---|---|---|---|---|
| 0.2 SOL (9 Nov; 23-24 Nov behind Cented, Decu, Yugi) | 24 | +0.035 | +0.040 | +0.005 | 0.011 |
| 1 SOL (Gake Side, 20 Nov 23:03) | 1 | +0.041 | +0.041 | 0.000 | 0.000 |
| 3.5 SOL (Cented, Decu, 21-22 Nov) | 8 | −0.077 | −0.067 | +0.010 | 0.014 |
| 0.01-0.05 SOL tests (20-23 Nov) | 15 | −0.122 | −0.114 | +0.008 | 0.013 |
| All | 48 | −0.033 | −0.026 | +0.007 | 0.012 |

- **What "real" means here:** the SOL our wallet received from the sale, divided by the SOL it paid including
  pump.fun's fee, minus 1. It is read from our own rows in the trade files, before the bid, the sale's tip and
  OKTech's fee.
- **An outside check:** the Gake Side fill's +4.1 % is the live record's own figure (docs/live-recipe.md: "the coin
  was +4.1 % after pump fees at 12 s, the 0.05 bid took it").

**Where our copies really landed (49 copies with a known leader buy).**

| Place behind the leader's run | 1st | 2nd | 3rd | 4th | 5th | 6th | Next block |
|---|---|---|---|---|---|---|---|
| Copies | 13 | 14 | 8 | 3 | 1 | 1 | 9 |

The median place was 2nd.

**What we paid over the leader's own price (median):** +56 % behind Cented (his buys move the curve a lot), +18 %
behind Yugi, +22.5 % behind Gake Side, and +125 % on the one Cupseyy fill that was priced.

**Not priced:**
- 2 fills of the 21 Nov probe were create-bait. No listed wallet bought those coins; only their creator did.
- 1 coin left the curve before our sale.

## The paper's own place and exit on the same copies

This part covers the 39 copies of 0.2 SOL or less, where our own buy barely moves the curve. Every row sells 10 s
after the buy.

| Reading | Result (SOL per SOL of size) |
|---|---|
| Paper, one trade between the run and our buy | +0.022 |
| Paper, three trades between | −0.014 |
| Paper, five trades between | −0.025 |
| Paper, first in the next block | −0.036 |
| What really happened | −0.025 |

- **The paper would have said "no" too** for the wallets those copies followed: Cented, Yugi and the small tests.
- **Three trades behind, the paper is 0.011 too kind;** 0.006 of that is the sale's place. (This table first said
  "1st", "3rd" and "5th behind the run": the engine's places count the trades between, so they are the 2nd, 4th
  and 6th. Corrected 5 Dec 06:10. The table of our real places above counts the other way: 1st is right behind.)
- **This reading does not work for the 3.5 SOL copies.** Our own real buy stays in the recorded curve, so it makes
  an earlier counterfactual place look better than it was.

## What it changes

- **CT's next parts can use the engine, with one addition: the sale's place.**
  - A timed sale is priced behind the trades that really landed ahead of it in that block. On our copies that cost
    0.9 % of the sale on average.
  - A copy exit is priced behind the leader's own sale and the sales that follow it.
- **The open questions have not changed, and they are now the whole question:**
  - **Our place behind Cupseyy and Gake Side:** which place a real bid buys. About 50 copy-traders follow Cupseyy. At
    a 0.05 bid on 20 Nov, 1 of 5 fills landed first or one behind.
  - **What OKTech copies beyond the paper:** create-bait (2 of our 51 curve buys here), repeats, and swaps into
    dollar coins.
  - **The sale time:** learned on 13-25 Nov.
  - **The judging:** on 9-12 Nov and 26 Nov - 4 Dec.

## Errors found

1. **In this study's first pass: a curve sale's `lamports_amount` is what the seller received.**
   - The curve's SOL falls by `lamports_amount + fee_lamports`: the median ratio is exactly 1 on 89,776 sales
     (23 Nov, 10-11h).
   - So `fee_lamports / lamports_amount` is 1.266 %, which is 1.25 % of the gross.
   - Subtracting the fee a second time made our real results look 1.3 % worse, and so made the engine look 2 % too
     kind.
   - Fixed, and written into the data notes (scratchpad `pfd/README.md`). The repo's `pumpfundata.order_report`
     already reads it right.
2. **Run 8's `R8E/scripts/r8e_pfd_lp_wallet_trades.py` subtracts the fee from every sale, on both venues.** PumpSwap's
   sale amount is also already net of the fee (data notes). So that script's wallet SOL is low by about 1.25 % of the
   wallets' sales. The effect is small and does not change R8E's verdict that providing liquidity loses −7.8 % a
   position.
3. **The CT brief dated the 1 SOL Gake Side fill 22 Nov.** It was 20 Nov 23:03. The brief is corrected.

## Files

All are in the scratchpad folder `dune/tracks/CT0/`:
- `ours.py` reads our wallet's rows into `ours.parquet` (125 rows, 9-24 Nov).
- `calib.py` does the matching and the pricing, and writes `calib.parquet`. It uses the R9D checker's engine through
  `engine_live.py`.
- `feecheck.py` is the fee-convention check.
