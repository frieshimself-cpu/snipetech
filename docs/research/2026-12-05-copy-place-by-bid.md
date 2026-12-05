# Study CT, part 2: where a bid lands behind Cupseyy, read off 265 real blocks (5 Dec 2026)

Parts 3, 4 and 6 (docs/research/2026-12-05-cupseyy-copy-judged.md) found that copying Cupseyy's buys with a 10 s sale
pays on paper when few trades land between his buy and ours. Part 2 asks the question that decides it: where does a
real bid land behind him, and what does a copy make there? It was done in the session itself, from the public node.

## The answer: thin at OKTech's bid, and a loss on the days nobody used

**What a 1 SOL copy makes at OKTech's minimum bid (0.003 SOL).**
- My best estimate is +0.057 SOL a copy on the 13 judged days. At about 25 copies a day, that is about +1.4 SOL a day.
- It depends on how the fee auction treats us. The four readings below give between −0.056 and +0.118.
- On the 4 days nobody used to pick the rule (9-12 Nov), it loses in every reading: −0.07 to −0.11 a copy. The
  estimate is −0.09.

**So it is not a rule to run at 1 SOL.** It fails the brief's bar: positive at the place the bid really gets, on days
that chose nothing. The judged profit comes from 26 Nov - 4 Dec. Those days came after the system chose Cupseyy, but
inside the period where run 9 found the lead.

**His first buy of a coin carries all of it.** At OKTech's bid on the judged days:
- his first buys: −0.010 to +0.218 a copy, depending on the reading (38 buys);
- his later buys of the same coin: −0.17 to −0.20 in every reading (13 buys).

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

## Behind Cupseyy

**Where the minimum bid lands.** Inside his block, at 0.003, a median 2 to 3 trades land between his buy and ours. The
tail is long: about 1 in 5 of his buys had 6 or more trades between at that bid.

**What a 1 SOL copy makes, by reading.** The first four columns are the judged days (51 of the 103 sampled buys). Any
bid above OKTech's minimum is counted as a cost.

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
  first in the next block.
- **At 0.2 SOL every reading at 0.003 is about zero:** −0.013 to +0.024 a copy.
- **Coins that left the curve during the 10 s hold** (8 of the 103 buys) are priced from the engine's sale on
  PumpSwap at the nearest place. They win: +0.26 a copy at three trades behind. Three of them fall on judged days and
  none on 9-12 Nov. Leaving them out would lower the judged numbers by 0.01 to 0.02.
- **This pricing matches the engine** where both price the same place: 157 cases, mean difference +0.0002.
- **The interval for one reading.** Judged at 0.003, one buy further back in his block, the 90 % interval is
  [−0.055, +0.130]. On 51 buys every interval is wide.

## What it changes

- **The Cupseyy copy does not pass at OKTech's bid.** The never-used days say no in every reading. The rest is thin:
  about +0.06 a 1 SOL copy, with an interval that crosses zero.
- **A higher bid does not rescue it.** The weighted estimate rises with the bid (+0.12 at 0.05). But on 9-12 Nov every
  bid loses, and on our live fills behind Cupseyy a 0.05 bid still landed 6th.
- **What is left is his first buy of a coin.** It needs our own buyer, which is built but has never sent live (its
  first send waits on the owner's yes), and a server. It also rests on 38 judged buys from the blocks (235 from the
  engine's fixed places).
- **A 0.2 SOL live test behind Cupseyy would settle where we really land, and would cost about nothing in
  expectation.** It is worth running on a server's first day as a calibration of the landing model behind a crowded
  wallet, inside the standing yes. It is not a way to make money.

## Files

All are in the scratchpad folder `dune/tracks/CT0/`:
- `make_ct2_in.py` writes `ct2_in.json`, the blocks to read.
- `ct_blocks.py` reads the blocks into `ct2_out.jsonl` (the cache is `rpc_cache/`, 265 blocks).
- `ct2_analyze.py` checks the model and prices each place. It writes `out/ct2_live.csv` and `out/ct2_cupseyy.csv`; its
  output is in `ct2_analyze.out`.
- `ct2_summary.py` gives the readings by bid and period, and first buys against repeats (`out/ct2_summary.txt`).
- `calib.py` now also writes each copy's signatures and the leader's slot.
