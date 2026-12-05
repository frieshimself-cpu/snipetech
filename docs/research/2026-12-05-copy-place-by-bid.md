# Study CT, part 2: where a bid lands behind Cupseyy, read off 265 real blocks (5 Dec 2026)

Parts 3, 4 and 6 (docs/research/2026-12-05-cupseyy-copy-judged.md) found that copying Cupseyy's buys with a 10 s sale
pays on paper when few trades land between his buy and ours. Part 2 asks the question that decides it: where does a
real bid land behind him, and what does a copy make there? It was done in the session itself, from the public node.

**Corrected the same morning.** The first version (pushed at 06:25) said the copy "loses on 9-12 Nov in every
reading". That came from the 15 sampled buys of those days, whose coins did worse than the days' average. With that
luck taken out (section "The sample's luck taken out"), the copy is flat on 9-12 Nov, not a loss. On the judged days
it makes about +0.09 a 1 SOL copy, not +0.06.

**Correction, 5 Dec ~07:15 (part 5c, docs/research/2026-12-05-market-copy-list.md).** The paper's "three trades
between" (the engine's L3) stops at the end of his block: behind Cupseyy 69 % of copies had three, the rest fewer,
2.4 on average. The estimates here stand: each compares a buy's real place with the same engine number. Where this
document says "three trades between", read "up to three, 2.4 on average".

**Re-priced, 5 Dec 07:44 (part 5d, docs/research/2026-12-05-copy-sale-pricing.md).** The readings below use the
engine's strict sale, which lacks our own buy's SOL. Priced the most realistic way, a 1 SOL copy behind Cupseyy gains
about 0.012, so the estimate of about +0.09 a copy becomes about +0.10.

## The answer: a cheap bid lands about where the paper assumed, so the paper's verdict stands

**Where OKTech's minimum bid (0.003 SOL) lands.**
- A median 2 to 3 trades land between his buy and ours, inside his block.
- The tail is long: about 1 in 5 of his buys have 6 or more.
- On average that costs about as much as the paper's "three trades between".

**What a 1 SOL copy with a 10 s sale makes there, over all his copied buys:**
- About +0.09 SOL a copy on the 13 judged days, about +2.2 SOL a day. It ranges from −0.05 to +0.15, depending on how
  the fee auction treats us.
- Nearly all of it is on 26 Nov - 4 Dec: +0.14 a copy. Those days came after the system chose Cupseyy, and run 9 found
  the lead on data that includes them.
- On 9-12 Nov, the only days nobody used, it is flat: +0.002 a copy, 90 % interval [−0.04, +0.04]. By reading it is
  between −0.03 and +0.02.

**So it is still not proven, and not a rule to run at 1 SOL without a live test.** The only days that chose nothing
say zero.

**His first buy of a coin is better; his repeats lose.** At OKTech's minimum bid:
- First buys: +0.045 a copy on 9-12 Nov (91 copies; 90 % [−0.02, +0.10]; 0.00 to +0.08 by reading). On the judged
  days: +0.17.
- Repeats: −0.053 on 9-12 Nov (35 copies; 90 % [−0.10, −0.02]). On the judged days: −0.01.

OKTech copies every buy above its floor. Only our own buyer (docs/own-buyer.md) could copy first buys alone.

## What was read

**The blocks.** 265 blocks from the public node, one request every 3 s, every answer cached:
- the blocks of our 49 live copies of 9-24 Nov;
- the block of 103 of Cupseyy's copied buys of at least 0.95 SOL (4 a day, 9 Nov - 4 Dec), and the block after each.

Every transaction of the coin was read with its bid (priority fee plus tips), its fee payer and whether it failed.

**The model.** The repository's landing model (`analysis/bid_landing.py`) puts a copy:
- behind the leader's own entry;
- behind any buyer within 2 block positions of it, whatever it bid;
- behind every other buyer who bid at least as much, in his block and in the blocks after it.

"bid-" stands one buy further back.

## The model against our 49 live copies

**At our own real bid, the model's place was:**
- right on 29 copies;
- too far forward on 17 (by one place on 14);
- too far back on 3.

**One buy further back** ("bid-") was at or behind our real place on 46 of 49.

**The order is not the bid alone.**
- A buyer who bid less than us stood ahead of us 22 times, on 18 copies.
- A buyer who bid more stood behind us 13 times, on 4 copies.
- So arrival time matters as well as the bid.

**40 of the 49 copies landed in the leader's own block.**

So the fills support the model at the bid's place or one buy further back, with the copy in the leader's block about
4 times in 5.

## Behind Cupseyy: the 103 sampled buys as they are

**Where the minimum bid lands.** Inside his block, at 0.003, a median 2 to 3 trades land between his buy and ours. The
tail is long: about 1 in 5 of his buys had 6 or more trades between at that bid.

**What a 1 SOL copy makes on the sampled buys, by reading.** The first four columns are the judged days (51 of the 103
sampled buys). Any bid above OKTech's minimum is counted as a cost. These are the sample's raw numbers; the next
section takes out the luck of which coins were sampled.

| Reading | Bid 0.0011 | 0.003 (OKTech's minimum) | 0.01 | 0.05 | 0.003 on 9-12 Nov alone (15 buys) |
|---|---|---|---|---|---|
| The repo's model (later-block buyers who bid more stand ahead) | −0.056 | −0.003 | +0.039 | +0.089 | −0.067 |
| The same, one buy further back | −0.061 | −0.056 | −0.057 | −0.035 | −0.108 |
| In his block, at the bid's place | +0.028 | +0.118 | +0.170 | +0.214 | −0.071 |
| In his block, one buy further back | −0.005 | +0.030 | +0.048 | +0.065 | −0.104 |
| **Weighted by how our live copies landed** | **0.000** | **+0.057** | **+0.089** | **+0.121** | **−0.087** |

- **The weights.**
  - Of our 49 live copies, 82 % landed in the leader's block and 18 % in a later block.
  - Against the model at our own bid, 65 % landed at the model's place or better, 29 % one buy further back and 6 %
    further.
  - So the estimate prices 82 % of each buy in his block: 65 % at the bid's place, 29 % one buy further back, 6 % at the
    most cautious reading. The other 18 % is priced in a later block, one buy further back.
  - These weights come mostly from copies behind other wallets. Behind Cupseyy our two fills were both 6th. The model
    at our bid had put one of them 2nd (bid 0.05, a block later) and the other 6th (bid 0.001).
- **On the same 51 buys, the engine's fixed places give:** +0.251 one trade behind, +0.097 two, +0.043 three, +0.003
  first in the next block. Over all 326 judged copies the engine gives +0.081 three trades behind: the sampled coins
  did worse than average.
- **At 0.2 SOL every reading at 0.003 is about zero:** −0.013 to +0.024 a copy.
- **Coins that left the curve during the 10 s hold** (8 of the 103 buys) are priced from the engine's sale on
  PumpSwap at the nearest place. They win: +0.26 a copy at three trades behind. Three of them fall on judged days and
  none on 9-12 Nov. Leaving them out would lower the judged numbers by 0.01 to 0.02.
- **This pricing matches the engine** where both price the same place: 157 cases, mean difference +0.0002.

## The sample's luck taken out

**The sample is small, and its coins were unlucky.**
- It holds 15 of the 126 copied buys of 9-12 Nov, and 51 of the 326 of the judged days.
- Three trades between, the engine gives the 15 −0.088 a copy, against −0.002 for all 126.
- It gives the 51 +0.043, against +0.081 for all 326.

**So each sampled buy is read as the cost of its place.**
- The cost is what the copy makes at the block's place, less what the engine gives the same buy three trades between.
  The coin's luck cancels; the place stays.
- The mean cost is added to the engine's mean over all copies of the same days.
- Each buy is weighted by its day's copies, since the sample took 4 a day.
- The intervals resample the days for the engine's mean and the buys for the cost.

**1 SOL at OKTech's minimum bid (0.003), over all copied buys:**

| Reading | 9-12 Nov (126 copies) | 26 Nov - 4 Dec (200) | Judged (326) |
|---|---|---|---|
| The repo's model | +0.021 | −0.000 | +0.008 |
| The same, one buy further back | −0.029 | −0.058 | −0.046 |
| In his block, at the bid's place | +0.024 | +0.230 | +0.151 |
| In his block, one buy further back | −0.016 | +0.142 | +0.081 |
| **Weighted** | **+0.002** [−0.037, +0.040] | **+0.143** [+0.005, +0.299] | **+0.089** [−0.002, +0.195] |

- **Other bids, weighted:** at 0.01, +0.017 on 9-12 Nov and +0.110 judged; at 0.05, −0.021 and +0.143.
- **0.2 SOL at 0.003, weighted:** −0.000 on 9-12 Nov, +0.018 judged (90 % [−0.002, +0.041]).
- **First buys and repeats, 1 SOL at 0.003:**
  - First buys: on 9-12 Nov +0.045 weighted [−0.022, +0.101], 0.000 to +0.080 by reading (91 copies). Judged +0.168
    [+0.036, +0.319] (235).
  - Repeats: on 9-12 Nov −0.053 [−0.103, −0.018] (35). Judged −0.014 [−0.073, +0.038] (91).
- **What the place costs against the paper's three trades between:**
  - On 9-12 Nov: −0.03 to +0.03 a copy by reading.
  - On 26 Nov - 4 Dec: −0.19 to +0.10. The readings disagree more there.

**This rests on one assumption:** which coins were sampled does not change what the place costs. The sample was drawn
at random, 4 buys a day.

## What it changes

- **A cheap OKTech bid lands about where the paper assumed.** So the judged doc's verdict stands:
  - about +0.09 a 1 SOL copy on the judged days, nearly all of it after the lead was chosen;
  - flat on the never-used days.
- **A higher bid does not rescue the never-used days.** At 0.05 they give −0.02 weighted.
- **His first buy of a coin is the better rule.**
  - It is not negative in any reading on the never-used days (0.00 to +0.08), and his repeats lose there.
  - It needs our own buyer, which is built but has never sent live (its first send waits on the owner's yes), and a
    server.
- **A 0.2 SOL live test behind Cupseyy would show where we really land, at about zero cost in expectation.**
  - It is worth running on a server's first day, inside the standing yes.
  - At 0.2 SOL it is not a way to make money.

## Files

All are in the scratchpad folder `dune/tracks/CT0/`:
- `make_ct2_in.py` writes `ct2_in.json`, the blocks to read.
- `ct_blocks.py` reads the blocks into `ct2_out.jsonl` (the cache is `rpc_cache/`, 265 blocks).
- `ct2_analyze.py` checks the model and prices each place. It writes `out/ct2_live.csv` and `out/ct2_cupseyy.csv`; its
  output is in `ct2_analyze.out`.
- `ct2_summary.py` gives the readings by bid and period, and first buys against repeats (`out/ct2_summary.txt`).
- `ct2_adjust.py` takes out the sample's luck (`out/ct2_adjust.csv`, `ct2_adjust.out`).
- `calib.py` now also writes each copy's signatures and the leader's slot.
