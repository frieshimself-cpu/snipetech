# The fast bot's case, judged on every day (study FB, 4-5 Dec 2026)

**Why.** The owner (4 Dec ~20:15): "so any money to be made?" The record's answer was: only at the front of the
block, right behind a big buy, which OKTech cannot reach. The route there is a fast bot of our own, and its first step
is a day of the speed test (docs/own-buyer.md). Before the owner pays for a server, study FB asked three questions:
- FB1: does rule C (docs/research/2026-12-04-run-8-what-else-pays.md) hold on every day?
- FB2: can the two fast scalpers' choices be learned from weeks of their trades?
- FB3: who holds the front places today?

Each track had two skeptics who rebuilt its numbers with their own code. One synthesis merged them. It finished 5 Dec
about 01:15 UTC.

## The answer

**Rule C pays every day only right behind the leader's run, and no bot can count on that place. At the places a fast
bot really gets, it makes little or nothing at 1 SOL a buy, and loses at 0.2 SOL.**

**Rule C (FB1).** 22 judged days (11 Nov - 1 Dec, and 4 Dec 00:00-13:59; 2-3 Dec were its choosing days). Each value:
1 SOL a buy, a 0.003 SOL round trip, sold at 3 s, later trades keeping their token amounts:

| Where our buy lands | SOL a trade | SOL a day | days up |
|---|---|---|---|
| right behind the leader's run (L0) | +0.0746 | +253 | 22/22 |
| one later (L1) | +0.0271 | +91 | 22/22 |
| two later (L2) | +0.0103 | +35 | 22/22 |
| three later (L3) | +0.0026 | +9 | 14/22 |
| first in the next block | −0.0070 | −23 | 1/22 |
| 1 s later | −0.0297 | −98 | 0/22 |

Where the two fastest known wallets really land (the skeptics' corrected figures):
- **haqq6q's places:** +7 to +13 SOL a day, up on 19-20 of 22 days.
- **FxPeUc's places:** +4 to +7 SOL a day, up on 16-18 of 22.
- **The caveats:** about zero or less without the 5 best leaders, and −40 to −70 a day under a harsher correction.
- **At 0.2 SOL:** −6 to −7.5 a day, up on 0 of 22.

FB1's own "+21 a day" did not survive the skeptics. Neither did SC-SYN's "+19 to +24", which put every next-block buy
first in its block.

**The scalpers' choices (FB2).** No rule written at the moment of entry earns their money at the place they land.
- **The best learned rule (L1_h3_0):** +7.5 SOL a day at 0.5 SOL, up 9 of 9 days. It works only one place behind the
  run.
- **At the scalpers' real places it makes zero.** In the next block it loses: −0.0064, 0 of 9 days. It faded on 1-3
  Dec.
- **Where their profit comes from:** the roughly 10 % of their entries in coins that later finish the curve. Their
  entries in coins that never finish lose money.
- **Following the wallets they follow loses** every day.

**The front places (FB3, corrected).** Nobody owns them, a 3 s trade there does not pay, and winning one is a race of
about 16 ms.
- **Who wins them:** 7,000-12,000 wallets a day. The top 20 take 22-30 %, the two scalpers 1.3-5.1 %, newcomers 13-22 %.
- **The top holders make money:** 16 of 20 out of sample, a median +21 SOL a day; ordinary holders make 0. 70 % of it
  comes from coins that finished the curve while held. Their 3 s trades at the front earn +0.45 % a SOL.
- **The extra buying after a big buy is mostly selection.** Big buyers with no record of skill draw none, so our 1 SOL
  should expect none.
- **Most of rule C's front profit is one other buyer.** 90 % of it comes from a second big buyer the model puts behind
  us, and 25-37 % of those look like the leader's own wallets. Without it, rule C at the front makes +0.026 to +0.042 a
  trade, not +0.077.
- **The price of the place:** the winner bid a median 0.0011 SOL. That is a floor, not the price: the top bidder won
  only 14 of 40 blocks. A failed try costs about 0.00001 SOL, because its tips roll back.

## Leads the skeptics left

1. **A list of trigger wallets** (FB2's realism checker). These are the wallets the scalpers bought behind, kept where
   that paid on 9-25 Nov. They gave:
   - +0.0167 a 0.5 SOL trade one place behind the run, up 9 of 9 days;
   - +0.006 two places behind;
   - about +5 SOL a day.

   It was tested once.
2. **Rule C's exit past 3 s** (FB3's realism checker). The top holders earn after 3 s, by trading the same coins again.
   Rule C's 3 s exit was chosen on two days only.
3. **The places our live copies got.** Priced as second or third behind the run, rule C makes +34 to +50 SOL a day at 1
   SOL. In crowded blocks, though, our copies landed last, and that place was never priced. SC1 found about zero at
   OKTech's landing.

All three go into study LC (5 Dec), which also measures, from about 2,000 blocks read from the public node, which place
our buy would take at each delay after the big buy.

## Errors found

1. **"The evidence that the front pays is strong"** (FB's brief) is wrong. The scalpers' 3 s trades at the front earn
   about nothing; their profit comes later.
2. **"+29 SOL a day in 1 crowded block in 4"** (the brief, SC-SYN) is wrong. The +29 counts 1 in 4 of all blocks;
   crowded blocks alone give +10 to +13 with random wins. The scalpers win the poorer fronts (worth a third to a half of
   the average). With their pattern of wins it is 0 to −9 a day at 0.003.
3. **SC1's pricing flatters rule C.** Its reading (later trades keep their token amounts) adds 7 % at the front and
   more further back. 36 of 40 sampled front buys fix their SOL amount instead, so price that way from now on.
4. **"Curve rows chain exactly"** (the brief) is not quite true. 0.3-0.65 % of links break on most November days,
   because the vendor's files miss rows.
5. **Smaller:**
   - haqq6q was charged twice its own costs, so it made more than +37 a day.
   - Rule A fell from +0.026 to +0.008 a trade in eight days.

## What it means for the fast bot

- **Size first.** At 0.2 SOL nothing pays at a place we can count on. The case needs 1 SOL a buy, and that is the
  owner's call.
- **The speed test is still worth its day** (a rented server for about $6-13, no SOL). Only it shows which place we
  would win. Arriving inside the block is not the same as arriving first:
  - the winner lands about 16 ms after the big buy;
  - the trip from the big buy to us and back takes 30-50 ms, even for a nearby leader.

  So judge the day by the place our buy would have taken among the ten logged followers (the speed logger records them,
  with their bids), priced with rule C's values. Do not judge it by "half the triggers had 50 ms left". Go on only if
  those places pay at 1 SOL and a 0.003 round trip. Otherwise the road left is a bought seat right behind the trigger
  (`snipetech buy --behind`).
- **The first live test, the smallest honest one inside the standing yes:**
  - about 100 buys of 0.02 SOL from the sniper wallet, behind rule C's triggers, sold at 3 s;
  - stopped at 100 fills or 0.5 SOL lost, written into docs/live-recipe.md before and after;
  - each fill records our real place behind the run, the bid, failed sends, who stood ahead (the leader's own wallets
    apart) and our fill against the model;
  - it passes if the places won are worth money at 1 SOL;
  - fees alone cost about 0.2-0.35 SOL: it measures the place, not profit, and not how other buyers react to 1 SOL;
  - it needs the speed test's go, a fast sender (today's Jito bundles were seen 65-328 places behind) and the owner's
    yes for this buyer's first send.

  Nothing was started.

## Files

Workflow run wf_cd41e7bc-af4 (its result in the session's task output). Scratchpad `dune/tracks/`: `FB1`, `FB2`,
`FB3`, each with `-check-data` and `-check-realism` folders, and `FB-SYN`. The brief: scratchpad `dune/BRIEF_FB.md`.
Study FB's results are copied to scratchpad `dune/LC_FB_RESULTS.md`.
