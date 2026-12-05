# Study CT, part 5c: a copy list chosen every day from the whole market (5 Dec 2026)

Parts 2-4 and 6 looked at one wallet, Cupseyy. Part 5c asks the brief's wider question (scratchpad
`dune/BRIEF_CT.md`): can a list of wallets, chosen every day from the whole market, be copied at a profit? Every
buy of 0.95 SOL or more by any wallet on the pump.fun curve, 9 Nov - 4 Dec 14:55 UTC, was copied on paper with a
10 s sale. The work was done in the session itself, without agents, from the PumpFunData trade files and the public
node.

**Re-priced, 5 Dec 07:44 (part 5d, docs/research/2026-12-05-copy-sale-pricing.md).** Every figure below prices our
sale on the curve as recorded, which lacks our own buy's SOL: a 1 SOL copy is charged about 0.03 SOL too much.
Priced the most realistic way, the stricter list's block estimate is +0.020 a copy at 0.003 (about −0.003 below) and
+0.055 at 0.01 (+0.032 below), up on 19 of 19 days; buying each coin once, +0.042 and about +27 SOL a day. At 0.2 SOL
a copy it stays about zero.

## The answer

**At OKTech's cheapest bid (0.003 SOL), the lists checked make nothing.** The rule set before any result (at least 5
copies in the 7 days before, positive on average) is about zero right behind the leader and loses at every later
place. The stricter list below, read off real blocks, is about zero at that bid. The strictest list (mean > +0.10)
was not read off blocks; its best wallets are the most crowded behind.

**Stricter lists first looked good, then mostly did not hold.** At least 20 copies in the week before, averaging more
than +0.05, gave about +0.06 a 1 SOL copy "three trades behind". Three faults in that count, now fixed:
- "Three trades behind" stopped at the end of the leader's block. The list's copies there had 1.2 trades between on
  average, not 3.
- 42 % of those copies were buys made in the coin's create block (launch snipes), priced as if our copy were the first
  trade of the next block. Counted fairly, launch copies lose.
- Ten wallets made all of the profit (99.6 %).

**Counted fairly, the stricter list pays only right behind the leader:**

| Trades between his buy and ours | 0 | 1 | 2 | 3 | 5 | 10 |
|---|---|---|---|---|---|---|
| Strict list, a 1 SOL copy | +0.115 | +0.065 | +0.026 | −0.010 | −0.047 | −0.064 |
| Days up (of 19) | 19 | 19 | 14 | 7 | 2 | 1 |
| The rule set before (5 copies, positive) | +0.035 | −0.008 | −0.036 | −0.052 | −0.067 | −0.077 |

**Where real bids land behind it (95 copies read off 190 real blocks):**
- At 0.003 SOL: a median 2 trades between. The list makes about **−0.003 a 1 SOL copy**, 90 % [−0.030, +0.024].
- At 0.01 SOL: a median 1 trade between. About **+0.032 a copy**, 90 % [+0.005, +0.058], up on 16 of 19 days.
- At 0.05 SOL: about the same place as 0.01, but the bid costs more. About +0.011.
- At 0.2 SOL a copy, about zero at every bid (+0.002 at 0.01): the fees take what the place leaves.

**So there is a thin lead, not a proven rule.** A daily list copied at 1 SOL with a 0.01 bid makes about +0.02 to +0.03
a copy on paper. That is +0.02 if each coin is bought once (about 640 copies and +12 SOL a day). It is +0.03 if every
listed wallet is copied separately (about 1,030 copies and +33 SOL a day).
- It is the best cell of a big grid: about 120 rules and places were scored, then 4 bids. The rule set before failed.
- It is thin. One more trade between costs about 0.04 a copy. If real copies land half a trade further back than the
  model, it is zero.
- It lives in the best wallets. The 20 best (picked with hindsight) make about +0.11 a copy at 0.01; the other 579
  about −0.01. The best wallets are also the most crowded behind: 2.5 trades between at 0.01, against 1.4 for the
  rest.
- A test inside the standing yes (0.2 SOL a buy) can measure the place, but cannot show a profit.

## What was done

**The engine** (scratchpad `ct5_market.py`): every net buy of 0.95 SOL or more on the curve, by any of about 30,000
wallets a day, copied with 1 or 0.2 SOL.
- The leader's run: his own transactions and his companions' right behind his buy, inside his block. Companions use
  the engine's habit rule (a wallet that buys 0.1 SOL or more within 5 transactions after his first buy of a coin, on
  at least half of his coins and at least 5).
- Once while held, per leader and coin. Sold 10 s after our buy at the curve's state at the end of the block before
  the sale's slot.
- A coin that left the curve inside the 10 s is sold on its PumpSwap pool (1 % of copies).
- Costs as in part 2: the curve fee both ways, OKTech's 0.0075 a round trip at its 0.003 minimum, the sale's place
  (0.0097 of its value), and any bid above 0.003.
- It reproduces the four-wallet engine of parts 3-4 exactly (20 Nov: 19 of 19 Cupseyy copies identical).

**The places** (scratchpad `ct5_place.py`):
- L1, L3: one or three coin trades after the leader's run, but never past the end of his block (the old count).
- C0-C10: behind the first 0-10 coin trades after his run, counted in his block and the next.
- A1-A10: behind the first 1-10 trades of the blocks after his.
- NB: first in the next block (A0).
- A copy of a buy made in the coin's create block lands a slot after the create at best (CLAUDE.md rule 2). Its L1,
  L3 and C0 are priced at NB, its C1-C10 at A1-A10.

**The lists** (scratchpad `ct5_list.py`, `ct5_check.py`, `ct5_place_list.py`):
- Every day from 16 Nov (19 days), each wallet's copies over the 7 days before are scored at one place.
- The listed wallets' buys that day are copied and judged at the same place, so each day is judged on days before it.
- All copies of the whole market lose 0.077 to 0.106 a 1 SOL copy, whatever the place.

**The pre-set rule** (at least 5 copies, positive): L1 +0.003 a copy (8 of 19 days up), L3 −0.024 (1 of 19),
NB −0.036 (0 of 19).

**Stricter rules at the old places** (7-day window unless named; a 1 SOL copy, then SOL a day):

| Rule | L1 | L3 | NB |
|---|---|---|---|
| 20 copies, mean > 0.05 | +0.079, +120 | +0.057, +42 | +0.047, +28 |
| 30 copies, mean > 0.05 | +0.086 | +0.072 | +0.080 |
| 20 copies, mean > 0.10 | +0.140 | +0.121 | +0.107 |
| 3-day window, 10 copies, mean > 0.05 | +0.046 | +0.014 | +0.001 |
| 20 copies, mean > 0 | +0.022 | +0.001 | −0.008 |

**Why they looked good** (scratchpad `ct5_check.py`, `ct5_top.py`, on the 20-copy list):
- At L3 the median number of coin trades after the leader's run in his block was 2. A third had none, and there L3 is
  "right behind him" (+0.19 a copy).
- In the L3 list, copies of create-block buys (priced at NB) made +0.11 a copy; the others +0.02.
- Five of the seven most profitable wallets buy in the create block 94-100 % of the time, about 1.54-1.59 SOL each,
  never as the coin's creator. A sixth does so 76 % of the time. The seventh is Cupseyy.
- Without the best 5 wallets the L3 list made +0.020 a copy; without the best 20, −0.022.

**The fair places for every rule** (scratchpad `ct5_place_list.py`; a 1 SOL copy, days up of 19):

| Rule | C1 | C2 | C3 | C5 | A1 | A3 |
|---|---|---|---|---|---|---|
| 5 copies, positive (the pre-set rule) | −0.008 (6) | −0.036 (1) | −0.052 (0) | −0.067 (0) | −0.067 (0) | −0.074 (0) |
| 20 copies, mean > 0.05 | +0.065 (19) | +0.026 (14) | −0.010 (7) | −0.047 (2) | −0.054 (1) | −0.069 (1) |
| 30 copies, mean > 0.05 | +0.072 (19) | +0.032 (15) | −0.003 (12) | −0.037 (6) | −0.033 (4) | −0.054 (4) |
| 20 copies, mean > 0.10 | +0.129 (19) | +0.090 (16) | +0.056 (13) | −0.016 (9) | −0.047 (7) | −0.059 (5) |

Bought once per coin (a coin held is not bought again), the 20-copy list at C1 makes +0.053 a copy, 668 a day.

## The blocks

**The sample** (scratchpad `make_ct5_in.py`): 95 of the 20-copy list's judged copies at C1, outside create blocks,
5 a day over the 19 days. Their leader's block and the next were read from the public node, 190 blocks, one request
every 3 s (`ct_blocks.py`, as in part 2). On these 95 buys the engine's C1 is +0.092 a copy, above the list's +0.072:
a lucky sample, which the estimate below takes out.

**What stands behind these wallets** (scratchpad `ct5_blk_analyze.py`):
- A median 4 other wallets' first buys follow the leader's entry in his block, and 2 in the next block.
- On average 0.6 of them land within 2 block positions of his entry, whatever they bid.
- The first ones bid little: a median 0.0011 SOL (priority fee plus tips), three in four 0.003 or less, one in ten
  0.017 or more.
- The replay prices each place as the engine does: 279 cases at the same trades between, mean difference +0.0002.

**The landing model** is the one of part 2. We land behind every outsider within 2 positions of his entry, whatever
it bid. We also land behind every other outsider that bid at least ours, in his block or the next. `bid-` is one buy
further back; `inblock` and `inblock-` are the same when the copy lands in his block. The weighted reading takes part
2's calibration on our 49 live copies: 0.82 × (0.65 inblock + 0.29 inblock- + 0.06 bid-) + 0.18 bid-.

**The estimate** takes the sample's luck out as part 2 did. For each buy, the penalty is the reading minus the
engine's C1 for the same buy. The list's estimate is its C1 mean outside create blocks (+0.072, 19,608 copies) plus
the mean penalty. The 90 % interval resamples days for the list and buys for the penalty.

| Bid (SOL) | Trades between (model, median) | In a later block | 1 SOL copy, weighted | 90 % | 0.2 SOL copy |
|---|---|---|---|---|---|
| 0.0011 | 5 | 49 of 95 | −0.032 | [−0.056, −0.010] (buys only) | |
| 0.003 | 2 | 20 of 95 | −0.003 | [−0.030, +0.024] | +0.000 |
| 0.01 | 1 | 9 of 95 | +0.032 | [+0.005, +0.058] | +0.002 |
| 0.05 | 1 | 2 of 95 | +0.011 | [−0.012, +0.034] | −0.034 |

At 0.01 the readings run from −0.012 (bid-) to +0.062 (inblock); `bid` gives +0.037.

**By day at 0.01** (scratchpad `ct5_blk_more.py`; the same penalty every day): up on 16 of 19 days, the worst −0.022
(27 Nov), the best +0.106 (30 Nov). By period: 16-25 Nov +0.027, 26 Nov - 4 Dec +0.038, 1-4 Dec +0.028.

**One portfolio.** If a coin already held is not bought again, the list keeps 637 copies a day (of 1,032). They make
+0.060 at C1 and about +0.020 at 0.01, about +12 SOL a day at 1 SOL a copy. OKTech runs one sniper per copied wallet,
so two listed wallets in one coin would mean two buys, the second paying our own first buy's price impact.

**Who carries it** (the best 20 picked with hindsight, for diagnosis only):

| Wallets | Copies | C1 | Penalty at 0.01 | Trades between at 0.01 | About |
|---|---|---|---|---|---|
| The 20 best | 6,876 | +0.173 | −0.060 | 2.5 | +0.11 |
| The other 579 | 12,732 | +0.018 | −0.028 | 1.4 | −0.01 |

Without the best 5 wallets the list's C1 is +0.052, without the best 20 +0.018. At 0.003 the 20 best have 4.4
trades between on average (penalty −0.118): behind the best wallets, a cheap bid is far back.

## What it changes

- **Copying at OKTech's minimum bid does not pay, for one wallet or for a list from the whole market.** The edge is in
  the first one or two places behind the leader, and those go to faster or higher bidders.
- **A 0.01 bid is the first setting that pays on paper at market scale.** It is about +0.02 to +0.03 a 1 SOL copy, thin
  and not proven. The step that could prove it costs 1 SOL copies and needs the owner's yes. There is no server now.
- **The rule, frozen now, for a forward test on new data** (no SOL). Do not change it after seeing new results:
  - Every day at 00:00 UTC, take the previous 7 days. List every wallet with at least 20 copies that made more than
    +0.05 SOL on average. A copy is 1 SOL with a 10 s sale, landing behind the first trade after the wallet's run
    (counted into the next block). A launch copy lands behind the first trade of the next block.
  - That day, copy each listed wallet's buys of 0.95 SOL or more on the curve that are not in the coin's create
    block. Once while held, 1 SOL, bid 0.01 SOL, sold 10 s after our buy.
  - Judge the net after every cost, by day, against +0.02 to +0.03 a copy. Read the place from the blocks.
- **Next, in order, when a server runs again:**
  1. The rule above on paper over the tape's first days.
  2. A landing test at 0.2 SOL behind the list's best wallets, inside the standing yes, to measure the place. It
     cannot show a profit.
  3. A 1 SOL day only with the owner's yes for that step and a daily stop.
- **A correction to parts 2-4 and 6.** Their "three trades between" (the engine's L3) also stopped at the end of the
  leader's block. Behind Cupseyy, 69 % of copies had three between, the rest fewer, 2.4 on average. Counted across
  the block's end, his copies make +0.032 a copy over all days instead of +0.093. Part 2's estimates stand: they
  compare each buy's real place with the same L3 number. Read "three trades between" there as "up to three, 2.4 on
  average".

## Files

All are in the scratchpad folder `dune/tracks/CT0/`; outputs in `out/ct5/` and `out/ct5b/`:
- `ct5_market.py` is the whole-market engine. It writes the companions and `copies_<day>.parquet`.
- `ct5_test.py` matches it against the four-wallet engine (20 Nov).
- `ct5_list.py` scores the pre-set rule and three stricter rules at L1-NB (`ct5_list.out`).
- `ct5_check.py` holds the other windows and thresholds, the days, concentration and launch share (`ct5_check.out`).
- `ct5_top.py` profiles the ten best wallets.
- `ct5_place.py` is the engine with the fair places. `ct5_place_list.py` scores every rule at every place
  (`ct5_place_list.out`, `out/ct5b/place_list.csv`).
- `make_ct5_in.py` and `save_ct5_pop.py` pick the block sample and its population.
- `ct_blocks.py` reads the blocks (`ct5_out.jsonl`; the cache is `rpc_cache/`).
- `ct5_blk_analyze.py` prices each place (`ct5_blk_analyze.out`, `out/ct5b/blk_readings.csv`).
- `ct5_blk_more.py` gives the days, 0.2 SOL and one portfolio (`ct5_blk_more.out`).
