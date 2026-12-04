# The direct-PumpSwap-launch lead judged on older days (4 Dec 2026, study LD)

Run 8's one lead (R8C, docs/research/2026-12-04-run-8-what-else-pays.md) was a rule on coins launched straight on
PumpSwap, not pump.fun coins. It made +0.079 SOL per 1 SOL trade over 1,616 trades in 26 hours (3 Dec 00:00 - 4 Dec
08:00), with every hour up. It rested on those 26 hours. Study LD judged it on the older days as they downloaded:
- LD1 re-derived it from the raw files on its own and judged it on older days.
- LD2 asked who drives it, what could break it, and how it could run.
- Each had two checkers who rebuilt it with their own code, and one synthesis merged the four checks.

It finished about 20:00 UTC.

The rule: one wallet nets 5 SOL or more into a new pool whose base is SOL within 60 s of the pool's creation. Buy in
the next block. Sell everything 60 s after the big buy. "Real cost" below is the pool's 0.30 % fee plus OKTech's
minimum 0.0075 SOL a trade.

## The answer: no. It was a replay error, and the rule loses.

**What was wrong.** In about one trade in seven, the pool's creator withdraws the liquidity before our 60 s sale. In
that pool our whole stake is gone: −1.007 SOL on a 1 SOL trade. R8C's replay put our SOL back into the pool at the
sale, so a withdrawal never took it. Counted properly, the same trades lose. In the pools nobody emptied, the two
replays agree (+0.10 a 1 SOL trade).

SOL a trade, real cost, next block, sold at 60 s:

| | 0.2 SOL | 1 SOL | 3 SOL | hours or days up at 1 SOL |
|---|---|---|---|---|
| R8C's 26 hours, R8C's replay | +0.0101 | +0.0789 | +0.2422 | 26 of 26 hours |
| the same trades, withdrawals counted | −0.017 | −0.056 | −0.157 | 2 of 26 hours (at R8C's 1.25 % cost) |
| 3 Dec 00:00 - 4 Dec 15:00 (2,424 trades) | −0.0153 | −0.0471 | −0.1294 | 0 of 2 days |
| 19 whole older days, 14 Nov - 2 Dec (21,936 trades) | −0.0079 | −0.0101 | −0.0199 | 6 of 19 days |

On the 19 older days that is −9.1 SOL a day at 0.2 SOL (1 of 19 days up) and −11.7 SOL a day at 1 SOL. Day by day at
1 SOL: +45, −31, −57, −7, −8, +24, −1, −4, −19, +11, +17, −26, +12, −16, −9, −41, −78, +6, −40.

- **Other costs.** At the safe cost the studies were told to use (1.25 % each way), the loss is −0.012 at 0.2 SOL and
  −0.029 to −0.039 at 1 SOL, depending on the team's model.
- **Without the best pools.** Without the best 1, 5 or 10 pools: −0.010, −0.011, −0.012 at 1 SOL.
- **With no OKTech cost at all**, it is about zero at 0.2 SOL and still a loss at 1 SOL. Bigger sizes lose more.
- **Landing.** At 1 SOL: in the big buy's own block +0.002, next block −0.010, +1 s −0.011, +3 s −0.012, +10 s −0.019.
  The big buy's own block is a place no bot that reacts to the buy can take, and even there it only breaks even.
- **It has been falling.** At 1 SOL: 16-31 Oct +0.038, 1-15 Nov +0.003, 16-25 Nov −0.006, 26 Nov - 2 Dec −0.019, 3-4 Dec
  −0.047. Over the same time it fired more often: 33 events an hour, then 62. Two thirds of late October's profit came
  from one pool creator.

**How sure: very.**
- Four checkers rebuilt both studies from the raw files with their own code, and all four find the loss.
- The model's prices match more than 10,000 real round trips by other wallets.
- On chain, withdrawals empty the pools exactly as the files show.
- The older days have more gaps in the files: 5.4 % of events have missing rows near them, against 0.8 % on 3-4 Dec.
  Pools that appear with no creation row (about 900) look positive on 14-26 Nov but almost vanish from 1 Dec. Adding
  them leaves the older days at −0.0085 a 1 SOL trade. Neither changes the answer.

**Correction inside the study.** LD1 first said R8C went wrong by replaying pools from their swap rows only. The checkers
showed the cause is R8C's exit price. It adds our SOL into the pool at the sale. The same formula on every row of the
pools still makes +0.077 a 1 SOL trade. For any future replay of a pool: our SOL stays in the pool from our buy to our
sale, and every withdrawal takes its share of it.

## Who drives it

- **The launchers.** The "big buy" is mostly the creator's own trade: the creator signs and pays for it in 15 of 18
  random on-chain samples. 88 % of big buys land in the creation's own block.
- **The creator makes nearly every withdrawal** (99.97 % of those that take over half the pool). By 60 s 14 % of pools
  are emptied, by 2 minutes 23 %, by 5 minutes 35 %, and 86 % within about an hour.
- **Withdrawals decide it.** The rule breaks even when 11-14 % of trades are emptied before the sale, depending on the
  fee. Late October had 10 %, and it made money. Since mid-November it has been 15 %.
- **One repeat big buyer (794HyV3S)** carries half of the older days' loss at the real cost: 623 events, −111 SOL at
  1 SOL. Skipping big buyers whose past events lost gives +0.016 at 1 SOL on the older days, but −0.035 on 3-4 Dec, and
  it loses at 0.2 SOL.

## Two variants that held on older days (a paper watch at most)

- **Pools that start from the 199,002,201-coin template** (one operator, about 89 SOL a pool): +0.052 at 1 SOL on the
  older days, 16 of 19 days up. Against it:
  - it was picked as the best of 24 groups on 3-4 Dec, after the fact;
  - +0.005 at 0.2 SOL;
  - by period +0.19, then +0.08, then +0.01;
  - 26 % of its pools are emptied, against a break-even of about 30 %;
  - similar templates turned to losses, and the real followers' results in these pools do not reproduce.
- **The big buy not in the creation's block:** +0.034 at 1 SOL on all older days at the safe cost (+0.029 on 14-17 Nov,
  days no earlier study had seen). But it lost on the latest 234 events (−0.076 on 3-4 Dec), and it is about zero at
  0.2 SOL.

Either can stop when its operators change, or once they start emptying pools because followers like us buy. History
cannot show that. They are worth a paper watch on new days, not a trade.

## How it could run, if a variant ever survived

- **OKTech's Hunt mode** would be: platforms ["pumpswap"], timeWindowMs 60000, triggerMode "any", minTotalSol 5,
  sellAfterSeconds 60, sellPercent 100. Our code sends "pumpfun" only (`STRATEGY_PLATFORMS` in
  `src/snipetech/oktech.py`), so it would need a change. Hunt adds up every buy, so it would fire in 88 % of new
  pools. Replayed that way it also loses (LD2; not re-checked).
- **Questions for OKTech's owner** (free to ask, and to be asked before any test):
  > New PumpSwap pools are often created with base = WSOL and quote = the coin, with the fee taken in the coin.
  > (1) Does Hunt with platforms ["pumpswap"] register them at creation? (2) Can its buy and timed sale trade them
  > (buying the coin is PumpSwap's `sell`), or do they fail like our InvalidQuoteMint (6009) copies of 23 Nov?
  > (3) Does minTotalSol add up buy rows or each transaction's net SOL, in which unit, and does it count the creator's
  > buy? (4) After one fill, does the sniper re-arm?
- **A watcher of our own** would need a server, a LaserStream feed, a recorder for these pools (our tape drops pools
  whose base is SOL), a buyer and seller built from a real landed trade (ours cannot trade these pools), and a reaction
  within one block (about 0.2 s). Not worth building for a losing rule.
- **Live test: none.** At 0.2 SOL nothing here makes money. If a variant survives the paper watch, the test would be one
  Hunt sniper from the sniper wallet at 0.05 SOL: one snipe a start, at most 3 fills (about 0.17 SOL at risk), stopped
  at the first failed buy, at a sale not landed within 120 s, or at a coin left behind. It would be written into
  docs/live-recipe.md before and after, and run only after the code change and OKTech's answers. The danger: a failed
  sale strands the coin, nothing we have can sell it, and a sniper that holds a coin must not be stopped.

Nothing was started. The studies' scripts and tables are in the session's scratchpad (`dune/tracks/LD1`, `LD2`, their
checkers' folders and `LD-SYN`); they were not copied into the repo. Their per-hour extracts and event files (about
6 GB) were removed the same evening to free disk. Each study's own scripts rebuild them from the downloaded trade files
(LD1: `bash ld1_run_all.sh final4`, about 6 minutes).
