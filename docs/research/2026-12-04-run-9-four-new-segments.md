# Research run 9: four parts of the market run 8 never searched (4-5 Dec 2026)

Run 8 (docs/research/2026-12-04-run-8-what-else-pays.md) left four parts of the market unsearched. Run 9 searched
them on the bought trade files (PumpFunData, 9 Nov - 4 Dec 14:54 UTC). Each track was judged on days its rule was not
chosen on and checked by a skeptic who rebuilt the numbers with its own code; one synthesis merged them. It finished
5 Dec 00:42 UTC.

- **R9A:** coins launched straight on PumpSwap, beyond run 8's fixed rule, and copying the wallets that buy them first.
- **R9B:** coins priced in other tokens (WBTC, PUMP, USDC, tokenized stocks and others).
- **R9C:** mayhem coins and pump.fun's mayhem agent.
- **R9D:** every wallet in the files as a copy candidate at OKTech's landing.

## The answer: no

Nothing in the four parts makes money at a landing OKTech can buy, on days its rule was not chosen on. No skeptic
found a hidden profit. R9D's one thin lead came from a replay bug.

All figures are after every cost. Days up: first the judged days, then the never-used 9-13 Nov.

| Track | Best thing OKTech could run | SOL a trade at 1 SOL (0.2 SOL) | SOL a day at 1 SOL | Days up | Skeptic |
|---|---|---|---|---|---|
| R9A | copy the pools' early buyers | −0.019 (−0.010) | about −460 | 1/19; 0/5 | confirmed |
| R9B | copy 8YcbyX92 at our launch-snipe landing | +0.003 (−0.005); −0.020 over all 26 days | about −0.3 | 6/19; 0/5 | numbers confirmed; fails on unseen days |
| R9C | copy the mayhem agent's first buy | −0.029 (−0.012) | −202 at 0.2 SOL | 0/20; 0/4 | confirmed in full |
| R9D | daily copy list, other PumpSwap pools | −0.035 (the track said +0.006) | −201 | 1/18 | refuted: a replay bug |

- **R9A.** The best event rule, E4: buy when a creator with a clean 72-hour record launches a pool, in the next block,
  stop at −25 %, sell at 300 s. It made +0.018 a trade on the last 7 day files, up on 2 of 7. With the creator record
  read from 9 Nov (the track read it from 14 Nov) it is −0.037 without its best 10 creators, and −0.11 a trade on 12-13
  Nov, the only days with a full 72 hours of history. No tool we have can buy these pools: OKTech's copy mode has only
  traded pools whose base is the coin. Copies of the pools' first buyers lose on 18 of 19 days (−0.0186 and −0.0093 a
  1 SOL copy for the two lists) and on all 5 of 9-13 Nov.
- **R9B.** OKTech cannot trade these coins today: those settings were never created, and copies failed
  (InvalidQuoteMint). haqq6q's own margin there is 2.2 %, too thin to copy: copies of him lose −0.012.
- **R9C.** The agent buys about half the time, whatever the coin is doing, and pays no fee. None of 5,244 variants was
  positive, even without OKTech's fee; all five judged rules lose on 20 of 20 slices and on the 4 unseen days.
- **R9D.** The replay never applied a pool's final withdrawal (usually the liquidity provider emptying it) when that was
  the pool's last loaded row (`r9d_lib._after_amm`), so a copy sold after a rug was priced on the full pool. Fixed: the
  pre-registered list (411 wallets) makes −0.0146 a copy (the track said +0.0166), 2 of 17 days up; one position per
  pool −0.017 / −0.022 / −0.030 (standard / mixed / strict reading); the daily re-chosen version −7.9 SOL a day. 8.6 %
  of the list's copies end in a rug at −1.0075 each. Thirteen "farm" pools (about 2,100 shared wallets, liquidity
  withdrawals of 323-852 SOL by a wallet that never trades) stay positive, but no filter picks them outside the
  choosing days.

## Leads the skeptics found

1. **Copies sold 10 s after the copy, behind Cupseyy and Gake Side** (R9D's checker; the synthesis's table,
   scratchpad `dune/tracks/R9-SYN/record_wallets_table.txt`). The checker's own curve engine, 13 Nov - 4 Dec, every net
   buy of the wallet copied once while held, 1 SOL, the curve fee 1.25 % and OKTech's 0.0075 a round trip, the strict
   reading (our coins sold into the recorded curve; the conservative one). L1/L3/L5: that many trades of the coin after
   the leader's run, inside its block (clipped to the block's end); NB: first in the next block; X5/X10: that many trades
   behind the run, across blocks. SOL a 1 SOL copy (days up/down; the last 7 days):

   | Wallet (copies) | L1 | L3 | L5 | NB | X5 | X10 |
   |---|---|---|---|---|---|---|
   | Cupseyy (about 640) | +0.275 (22/0; +0.27) | +0.101 (19/3; +0.08) | +0.075 (19/3; +0.06) | +0.072 (19/3; +0.05) | +0.011 (11/11; −0.03) | +0.006 (9/13; −0.03) |
   | Gake Side (77) | +0.179 (18/3) | +0.115 (17/4) | +0.113 (16/5) | +0.112 (15/6) | +0.072 (15/5) | +0.073 (13/7) |
   | Schoen (214) | +0.095 (17/3) | +0.046 (15/5) | +0.035 (14/6) | +0.027 (13/7) | −0.020 (6/14) | −0.028 (3/16) |
   | Cooker (349) | +0.018 (14/7) | −0.018 (10/11) | −0.045 (6/15) | −0.052 (6/15) | −0.055 (6/15) | −0.054 (8/13) |

   At 0.2 SOL the same cells are about a fifth as large (Cupseyy L3 +0.019, 19/3 days). Our live copies land in the
   leader's own block, 2-4 trades behind at the 0.003 bid (CLAUDE.md rule 2): about L3. Selling when the wallet sells
   (the exit the earlier paper scored) has faded: Cupseyy's last 7 days +0.06 at L3 and +0.01 at L5. **Against it:**
   it is not new (added 5 Dec ~04:15): the paper rule frozen 15 Nov (hold 10 s and the copy exit, mostly Cupseyy's
   copies) and the live copies of 20-24 Nov with a 12 s sale are the same copy, and live it did not show: behind
   Cupseyy 1 of 5 fills first or one behind (about 50 copy-traders follow him), behind Cented and Decu -3.6 SOL over 8
   copies of 3.5 SOL, the 0.2 SOL day behind Cented, Decu and Yugi about +0.01 over 13 (docs/live-recipe.md). Also,
   the 10 s sale was picked after the fact among three exits (10 s, 60 s, the copy exit); about 150 variants were looked
   at in all; the tape's lab of 23 Nov had Gake Side losing in the older week (9-16 Nov, a 12 s sale); 9-12 Nov are on
   disk and were never used for these wallets; Cupseyy's copies through OKTech buy create-bait (21 Nov: twice in 21
   minutes, and OKTech's market-cap floor does not stop it, docs/live-recipe.md); Gake Side buys only about 3.7 times a
   day (+0.4 SOL a day at 1 SOL). **Next:** a check of its own (study CT, 5 Dec, scratchpad `dune/BRIEF_CT.md`): first
   an engine that reproduces our live copies of 20-24 Nov at their real places and sales, then the place OKTech's bid
   really gets behind each wallet, everything OKTech copies (repeats, bait, dollar swaps), sale times from 3 to 60 s
   learned on 13-25 Nov, and judging on 9-12 Nov and 26 Nov - 4 Dec.
2. **USDC coins' first big buy, bought inside the same block** (R9B's checker). Buy behind the first follower of a USDC
   coin's first buy of 1 SOL or more, sell at 5 s: +0.029 a trade on the choosing days, +0.025 on the judged days (13 of
   19 up), +0.041 on the unseen days. One block later it is −0.004, and the big buyers never repeat. About +1-2 SOL a
   day at 1 SOL, for a fast bot of our own only (and a swap into USDC). Folded into the fast-bot work.
3. **Pull-then-pump bursts** (R9A's checker). A creator family pulls 90 % of an 85-209 SOL pool and dumps; within 10-60
   s three wallets buy 10 SOL into the 1-3 SOL left. Buying right after the dump made +338 SOL at 1 SOL in two bursts
   (3 Dec 12-14h, 4 Dec 01-06h), nothing in about 100 earlier cases, and lost afterwards. A logger at most.
4. **Creators with a good record, in 60-120 SOL pools** (R9A's checker). +0.11 a trade in every period, but found after
   looking, carried by a few creators, and flat since 27 Nov. Watch it, nothing more.

## Errors found

In the brief:
1. "The agent trades mayhem coins for 24 hours": its last trade on a coin comes a median 34-44 s after launch.
2. "It completes 253 of 314 mayhem curves": about 1 % of mayhem coins complete, after the price falls to 0.04 times
   the launch price, into a pool of about 0.2 SOL.
3. "OKTech can buy coins priced in other tokens": those settings were never created, and copies failed.
4. "13 % of launches": 18 % over 9 Nov - 4 Dec; haqq6q made +69.6 SOL there, not +76.7.
5. "6-12 Nov will not arrive": 9-13 Nov are on disk.
6. "OKTech cannot skip mayhem coins": a daily blocked-creators list skips 31 % of them, but the coins it keeps lose more.

In the data notes:
7. Mayhem PumpSwap pools have no virtual SOL in their create row: read it from the first swap.
8. The token decimals are wrong or missing for 62 quote tokens since 14 Nov; the decimals file covers 1-4 Dec only.

In the methods:
9. A PumpSwap replay must apply the final withdrawal even when it is the pool's last row; in pools under about 10 SOL
   one price model values our sale at 0 after big rises, so re-run such trades row by row.
10. Score a copy list as one position per pool: when many listed wallets pile into one pool, adding up every copy
    inflates the result.
11. OKTech's copy mode has only traded pools whose base is the coin; pools whose base is SOL are untested.

## Files

Workflow run wf_879be256-a03 (its result in the session's task output). Scratchpad `dune/tracks/`: `R9A`, `R9B`,
`R9C`, `R9D`, each with a `-check-negative` folder, and `R9-SYN` (`syn_record_wallets.py`, `record_wallets_table.txt`).
The brief: scratchpad `dune/BRIEF_R9.md` (its errata at the top).
