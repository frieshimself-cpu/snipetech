# Study CT, parts 3, 4 and 6: copying Cupseyy with a 10 s sale, judged (5 Dec 2026)

Part 1 (docs/research/2026-12-05-copy-calibration.md) showed that the paper engine gives our 48 real copies their real
result to within 1 % of their size. This part asks the brief's question (scratchpad `dune/BRIEF_CT.md`): is there a
rule OKTech can run today that makes money after every cost, on days that chose nothing? It covers the rule as OKTech
runs it (part 3), the exit (part 4) and the judging (part 6) for the lead's four wallets: Cupseyy, Gake Side, Schoen
and Cooker. It was done in the session itself.

**Update, 5 Dec: part 2 is done** (docs/research/2026-12-05-copy-place-by-bid.md).
- It read where a real bid lands behind Cupseyy off 265 blocks. At OKTech's minimum bid a median 2 to 3 trades land
  between his buy and ours, and about 1 in 5 of his buys have 6 or more.
- On average that costs about as much as "three trades between", so the numbers below stand. Over all his copied
  buys, a 1 SOL copy makes about +0.09 on the judged days (−0.05 to +0.15 by reading), and +0.002 on 9-12 Nov.
- Its first version said "a loss on 9-12 Nov in every reading": that was the luck of 15 sampled coins, corrected the
  same morning.

**Correction, 5 Dec ~07:15 (part 5c, docs/research/2026-12-05-market-copy-list.md).** "Three trades between" below is
the engine's L3, and it stops at the end of his block. Behind Cupseyy, 69 % of copies had three trades between, the
rest fewer: 2.4 on average. Counted across the block's end, his copies make +0.032 a 1 SOL copy over all days, not
+0.093. Part 2's estimates (above) stand, because they compare each buy's real place with the same L3 number. Read
"three trades between" here as "up to three, 2.4 on average".

**Re-priced, 5 Dec 07:44 (part 5d, docs/research/2026-12-05-copy-sale-pricing.md).** The engine's strict sale lacks
our own buy's SOL and charges a 1 SOL copy about 0.01 to 0.03 SOL too much. Priced the most realistic way, Cupseyy
three trades behind makes +0.105 a copy over all days (+0.093 below) and +0.011 on 9-12 Nov (−0.002); Gake Side
+0.065, Schoen +0.071, Cooker −0.030. Part 2's estimate becomes about +0.10.

## The answer: a lead worth a small live test, not yet a proven rule

**On paper it pays.** The rule: copy every buy of at least 0.95 SOL by Cupseyy (6DQAGJT7…), once while we hold the
coin, and sell 10 s after our buy. At 1 SOL a copy and OKTech's minimum bid, with three trades of the coin between his
buy and ours, it makes +0.081 SOL a copy on the 13 judged days (9-12 Nov and 26 Nov - 4 Dec). That is about +2.0 SOL
a day:
- 9 of 13 days up;
- +0.052 without the best 5 coins;
- 90 % interval [+0.035, +0.130] by day, [+0.044, +0.122] by coin;
- 326 copies, about 25 a day.

**Where our buy lands decides it.**

| Trades between his buy and ours | 1 | 2 | 3 | 4 | 5 | First in the next block | 5, across blocks |
|---|---|---|---|---|---|---|---|
| SOL per 1 SOL copy, judged days | +0.293 | +0.137 | +0.081 | +0.059 | +0.053 | +0.053 | −0.027 |

**Two things stop me calling it proven.**
1. **Only 9-12 Nov were never used by anyone.** On those 4 days, three trades behind was flat: −0.002 a copy, 2 of 4
   days up, 126 copies, 90 % interval [−0.044, +0.043]. It paid there only one or two trades behind.
   - The other 9 judged days (26 Nov - 4 Dec) came after the system chose Cupseyy and the 10 s sale on 15 Nov. There it
     made +0.134 a copy three trades behind: 7 of 9 days up, +0.088 without the best 5 coins, 90 % by coin [+0.078,
     +0.194], 200 copies.
   - But run 9 found the lead on data that includes those 9 days.
2. **Nobody knows yet where a cheap bid lands behind Cupseyy.** About 50 copy-traders follow him.
   - At a 0.05 bid on 20 Nov, our five fills landed behind 4, 1, 2, 2 and 5 buys (sales between them not counted).
   - At a 0.05 bid instead of the minimum, the paper falls to +0.034 a copy three trades behind, and to about zero five
     behind.

**At 0.2 SOL a copy** it is small:
- Three trades behind: +0.016 a copy (8 % of the size), 9 of 13 days up, about +0.4 SOL a day.
- Flat on 9-12 Nov as well (−0.001).
- At a 0.05 bid every place but one trade behind loses: the fixed costs are 6 % of a 0.2 SOL copy.

**His first buy of a coin carries it.** Three trades behind, at 1 SOL, on the judged days:
- His first buy of a coin: +0.119 a copy (235 copies, 90 % [+0.067, +0.171]).
- His later buys of the same coin, after our sale: −0.015 (91).
- On 9-12 Nov alone: +0.027 (91) and −0.077 (35).

The three other wallets are weaker or lose. Three trades behind, at 1 SOL: Gake Side +0.037 (−0.007 without the best 5
coins), Schoen +0.052 (but −0.033 without the best 5 on 26 Nov - 4 Dec), Cooker −0.040.

## Three corrections to what the owner was told (05:46 and 06:00)

- **"It passes on the 13 days it wasn't chosen on":** too strong.
  - Only 4 of those days (9-12 Nov) were never used, and on them it was flat three trades behind.
  - The other 9 came after the system's choice, but inside the period where run 9 found the lead.
- **"At 0.2 SOL it only breaks even":** wrong, because of two cost errors in the analysis scripts.
  - **A bid and a sale tip of 0.005 SOL were counted twice.** OKTech's 0.0075 a round trip already IS the round trip
    at its minimum bid: buy priority 0.001 plus tip 0.002, then the sale's tip and priorities (docs/live-recipe.md).
  - **At 0.2 SOL the sale's place was charged as on a 1 SOL sale.**
  - Corrected: +0.016 a copy three trades behind. At 1 SOL the corrections add 0.005 a copy; the headline barely moves
    (+1.9 → +2.0 SOL a day).
- **"Landing 3rd behind his buy"** (this report's first version, pushed at 06:00, and the message after it): the
  engine's places count the trades of the coin between his buy and ours. Its "3rd" has three trades between, so our
  buy is the 4th. Every place in that version was one further forward than the engine priced it. The numbers do not
  change. Part 1's table of the paper's own places had the same slip; it is corrected there.

## Every number below

- **Unit:** SOL per copy (not per SOL of size).
- **Costs taken off:** pump.fun's 1.25 % each way; OKTech's 0.0075 a round trip at its minimum bid; the sale's place in
  its block (0.97 % of the sale's value, part 1).
- **Pricing:** strict. The sale is priced at the curve's state at the end of the block before its slot, capped at the
  curve's real SOL. Pricing it last in its own block instead (`strict_last`) changes almost nothing for a 10 s sale.
- **Places:** 1 to 5 trades of the coin between his buy and ours, inside his block (behind his block's last trade
  when it holds fewer); first in the next block; 5 trades between, across blocks. Right behind him, with no trade
  between, is not priced here.
- **Periods:**
  - A, 9-12 Nov: never used for these wallets.
  - B, 13-25 Nov: where run 9 found the lead and where the exit is learned.
  - C, 26 Nov - 4 Dec 14:54: after the 15 Nov choice.
  - "Judged" is A and C, 13 days.

### Cupseyy by period, 1 SOL, 10 s sale

The cells give the result a copy, days up, the result without the best 5 coins, and the number of copies.

| Trades between | A, 9-12 Nov | B, 13-25 Nov | C, 26 Nov - 4 Dec |
|---|---|---|---|
| 1 | +0.131 (4/4, +0.079, 127) | +0.304 (13/13, +0.271, 284) | +0.395 (9/9, +0.348, 203) |
| 2 | +0.024 (4/4, −0.015, 127) | +0.169 (13/13, +0.147, 278) | +0.209 (9/9, +0.165, 200) |
| 3 | −0.002 (2/4, −0.042, 126) | +0.107 (11/13, +0.088, 277) | +0.134 (7/9, +0.088, 200) |
| 4 | −0.014 (1/4, −0.054, 126) | +0.089 (11/13, +0.071, 276) | +0.104 (7/9, +0.059, 200) |
| 5 | −0.016 (2/4, −0.057, 126) | +0.080 (11/13, +0.061, 276) | +0.096 (7/9, +0.049, 199) |
| First in the next block | −0.012 (2/4, −0.053, 126) | +0.075 (11/13, +0.055, 276) | +0.095 (7/9, +0.046, 197) |
| 5, across blocks | −0.059 (0/4, −0.089, 126) | +0.027 (7/13, +0.010, 272) | −0.006 (5/9, −0.029, 197) |

At 0.2 SOL the same table, three trades behind, reads −0.001 (2/4), +0.021 (11/13) and +0.027 (7/9).

Day by day at 1 SOL three trades behind, all 26 days, B included: +56 SOL, 20 of 26 days up.
- 9-12 Nov: −1.16, +0.39, −0.53, +1.06.
- The best day was 1 Dec (+8.38); the worst was 9 Nov (−1.16).

### Judged days (A and C, 13 days), 10 s sale

| Wallet, trades behind | Size | A copy | Days up | Without best 5 | 90 % by day | 90 % by coin | SOL a day | At a 0.05 bid | Copies |
|---|---|---|---|---|---|---|---|---|---|
| Cupseyy, 1 | 1 | +0.293 | 13/13 | +0.260 | [+0.219, +0.371] | [+0.244, +0.347] | +7.44 | +0.246 | 330 |
| Cupseyy, 2 | 1 | +0.137 | 13/13 | +0.108 | [+0.079, +0.196] | [+0.097, +0.179] | +3.45 | +0.090 | 327 |
| Cupseyy, 3 | 1 | +0.081 | 9/13 | +0.052 | [+0.035, +0.130] | [+0.044, +0.122] | +2.04 | +0.034 | 326 |
| Cupseyy, 5 | 1 | +0.053 | 9/13 | +0.022 | [+0.009, +0.099] | [+0.016, +0.091] | +1.31 | +0.006 | 325 |
| Cupseyy, next block | 1 | +0.053 | 9/13 | +0.021 | [+0.010, +0.098] | [+0.017, +0.089] | +1.33 | +0.006 | 323 |
| Cupseyy, 5 across blocks | 1 | −0.027 | 5/13 | −0.041 | [−0.052, +0.004] | [−0.049, −0.004] | −0.66 | −0.074 | 323 |
| Cupseyy, 1 | 0.2 | +0.061 | 13/13 | +0.054 | [+0.046, +0.076] | [+0.050, +0.072] | +1.54 | +0.014 | 330 |
| Cupseyy, 2 | 0.2 | +0.028 | 13/13 | +0.021 | [+0.016, +0.041] | [+0.018, +0.037] | +0.70 | −0.019 | 327 |
| Cupseyy, 3 | 0.2 | +0.016 | 9/13 | +0.010 | [+0.006, +0.026] | [+0.008, +0.025] | +0.40 | −0.031 | 326 |
| Cupseyy, 5 | 0.2 | +0.010 | 8/13 | +0.003 | [+0.001, +0.019] | [+0.002, +0.018] | +0.25 | −0.037 | 326 |
| Gake Side, 3 | 1 | +0.037 | 9/13 | −0.007 | [−0.013, +0.122] | [−0.007, +0.088] | +0.27 | −0.010 | 93 |
| Schoen, 3 | 1 | +0.052 | 9/13 | +0.020 | [+0.022, +0.072] | [+0.018, +0.089] | +0.56 | +0.005 | 140 |
| Cooker, 3 | 1 | −0.040 | 3/13 | −0.083 | [−0.084, −0.007] | [−0.082, +0.006] | −0.63 | −0.087 | 207 |

Without the 9 days after 15 Nov, three trades behind at 1 SOL rests on 126 copies over 4 days: fewer than the 200
judged copies the brief asks for.

### The exit (part 4): 10 s sits on a plateau

Cupseyy, 1 SOL, three trades behind; the cells give the result a copy and the days up.

| Exit | A | B (where it is learned) | C | Judged | Judged without best 5 |
|---|---|---|---|---|---|
| Sale 8 s after our buy | −0.007 (2/4) | +0.092 (11/13) | +0.132 (7/9) | +0.079 (9/13) | +0.048 |
| 10 s | −0.002 (2/4) | +0.107 (11/13) | +0.134 (7/9) | +0.081 (9/13) | +0.052 |
| 12 s | +0.004 (3/4) | +0.115 (11/13) | +0.127 (7/9) | +0.079 (10/13) | +0.051 |
| 60 s | −0.041 (1/4) | +0.145 (7/13) | +0.079 (6/9) | +0.033 (7/13) | −0.023 |
| When he sells half his bag | −0.004 (3/4) | +0.232 (7/13) | +0.122 (7/9) | +0.075 (10/13) | −0.026 |

- **8, 10 and 12 s give the same result.** 10 s was the system's own choice on 15 Nov.
- **Holding longer, or selling with him, earns more on B but rests on a few big coins.** Without the best 5 coins it
  loses on the judged days.
- The 3, 5, 15, 20, 30 and 45 s sales the brief lists were not run.

### The rule as OKTech runs it (part 3)

- **His minimum buy:** floors of 2 and 3 SOL instead of 0.95 give about the same result.
- **First buys and repeats:** as above, the profit is in his first buy of a coin. OKTech copies every buy above the
  floor; our own buyer (docs/own-buyer.md) could copy only first buys.
- **Once while held:** in the engine (a buy while we hold the coin is not copied).
- **Crowding:** behind Cupseyy the copies pay a lot over his price.
  - His blocks hold a median 5 trades of the coin after his buy: 69 % have at least 3, 53 % at least 5.
  - Three trades behind, we pay a median +57 % over his price (+53 % on 9-25 Nov, +77 % on 26 Nov - 4 Dec).
  - Eight bots copy him again and again (follows in the files): Aa8i8GMX… 121, Hys6hZhX… 90, Cjc1qU1T… 69,
    Dv9i4Uhx… 57, 4bq1uRTg… 43, 2Q8JreXx… 39, BPLKrVDF… 31, 6vUKq6uD… 30.
- **Create-bait:** a fresh coin whose create makes OKTech fire a copy, and whose creator then sells into it.
  - **The files cannot give its rate.** Those eight bots never fall for it: only 32 of 1,065,192 creates had one of
    them buying within 2 slots of the create, and none had two.
  - **The two bait creators we met launched few coins.** 5VQ4fo7L…: 3 on 20 Nov and 3 on 21 Nov. C5TUkUFK…: about 19
    in 26 days.
  - **Live:** 2 of our 51 curve buys were bait, 2 in about 6-7 hours armed, in one burst. Each cost 2.5-4.2 % of the
    copy.
  - **At 1 SOL:** about 5 % a bait if the creator sells into our buy. At the live rate (4 % of copies), about one a day
    at 23 copies a day: about −0.05 SOL a day.
  - The exit runner already sells a bait copy at once, and stops after 2 baits in 3 copies.
- **Not modelled yet:**
  - refused swaps into dollar coins;
  - OKTech's earliest sale, about 1.3 s after the buy (it does not bind a 10 s sale);
  - a ceiling on our fill's market cap.

## How many variants were tried

- 4 wallets × 8 places × 5 exits × 2 sizes = 320 cells.
- Each cell under 4 rules: every buy of at least 0.95, 2 or 3 SOL, and first buys of at least 0.95 SOL.
- That is 1,280 in all.
- The cells set before the study: Cupseyy and Gake Side, three trades behind, the 10 s sale, 1 SOL.

## What it changes

- **The place decides whether this makes money,** and only a real bid can show it. Next, in order:
  1. **CT part 2 from public-node blocks.** Where a 0.003, a 0.01 and a 0.05 bid land behind Cupseyy:
     - first on the blocks of our 49 live copies, to check the landing model against the real places;
     - then on up to 300 of his buy blocks.
     - Done on 5 Dec on 265 blocks (docs/research/2026-12-05-copy-place-by-bid.md): a cheap bid lands about three
       trades between on average; about +0.09 a 1 SOL copy on the judged days, flat on 9-12 Nov.
  2. **A live test at 0.2 SOL behind Cupseyy, once a server is back.**
     - Settings: his buys of at least 0.95 SOL, OKTech's minimum bid, the 10 s sale, the bait stop.
     - It is inside the owner's standing yes for small tests (0.2 SOL a buy, 2 SOL lost a day), and is written into
       docs/live-recipe.md before it starts.
     - It shows where a cheap bid really lands and what each copy really makes. On paper it is +0.016 a copy three
       trades behind and −0.007 at worst.
  3. **1 SOL copies only with the owner's yes for that step, and a daily stop.**
- **Gake Side and Cooker drop out.** Schoen is kept only as a later check.

## Files

All are in the scratchpad folder `dune/tracks/CT0/`:
- `engine_lead.py` writes `out/lead_copies.parquet` (178,640 rows; 124,989 kept once while held).
- `judge_lead.py <exit>` uses the corrected costs and writes `out/judge_lead_<exit>.csv`; every table above is from it.
- `rules_lead.py` compares the floors and first buys, with the old costs (`out/rules_lead.csv`).
- `bait_files.py` writes `out/bait_candidates.parquet`: the bots that follow Cupseyy, and the buys near creates.
- `ct_blocks.py` is the part 2 block reader (run on 5 Dec; see the part 2 doc).
