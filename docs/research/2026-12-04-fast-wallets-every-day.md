# The two fast scalpers made money on every day in the trade files (4 Dec 2026, 21:00 UTC)

The owner asked (4 Dec ~20:15): "so any money to be made?". The record's answer was: yes, for the fastest bots, not
at OKTech's landing. Until now the fastest bots' own results rested on 2-3 days of trade files and a week of one
wallet's balance (W-Fx). The bought files now hold every whole day from 9 Nov to 3 Dec on both venues (9-12 Nov
arrived this evening). So: what did the two scalpers the record studied (FxPeUc and haqq6q, run 8's
SC study) make on each day?

## The answer: about +29 and +37 SOL a day, up on every whole day

| Wallet | Whole days | Net SOL a day (after estimated fees and tips) | Days up | Before 26 Nov | From 26 Nov | Bought a day |
|---|---|---|---|---|---|---|
| FxPeUc (FxPeUcKhAst5dTyELKk7aMHKLLP1BCxw6eynCKRQJfzx) | 16 (18 Nov - 3 Dec) | +28.6 (+457 in all) | 16 of 16 | +30.0 | +27.2 | 600-3,400 SOL |
| haqq6q (haqq6qnVBCZt97amh9VUFZRFCkD6NJxoYifacCuqqqq), SOL-priced coins only | 25 (9 Nov - 3 Dec) | +37.1 (+929 in all) | 25 of 25 | +31.5 | +49.1 | 1,600-6,000 SOL |

- **Smallest days:** FxPeUc +0.4 (18 Nov, its first day in the files), haqq6q +7.5 (19 Nov). Best days: +67 and +79.
- **Thin margins, many trades.** FxPeUc buys about 4,700 times a day and keeps about 1.5 % of what it buys; haqq6q buys
  about 9,000 times a day on the curve and 650-2,900 times on PumpSwap, and keeps about 1 %.
- **FxPeUc's figure matches its balance.** W-Fx read its on-chain balance once an hour over 27 Nov - 4 Dec: +28.6 SOL a
  day, every day up. The files give the same +28.6 over 18 Nov - 3 Dec. So the profit is real trading, not deposits.
- **Where FxPeUc's SOL comes back.** It never buys on PumpSwap, but it sells there 13-44 times a day (10-49 SOL), the
  coins that completed the curve while it held them. Its curve trades alone look like a loss on 7 of 16 days; with
  those sales every day is up.

## How it was counted

- Cash flow per UTC day from the trade files (`pfd/slim`), SOL-priced coins only. On the curve a buy costs
  `lamports_amount + fee_lamports` and a sale pays `lamports_amount` (SC1's `wallet_trades.py`, which matched 99.95 %
  of 31,800 real fills). On PumpSwap a sale pays `lamports_amount`; a buy is charged `lamports_amount + fee_lamports`,
  the dearer of the README's two readings.
- Network fees and tips are not in the files. FxPeUc's decoded transactions pay about 0.0012175 SOL a buy (130,000
  compute units at 1.5 M micro-lamports, a 0.001 SOL Astralane tip, a 17,501-lamport Jito tip) and 0.0002425 a sale
  (W-Fx). The same was assumed for haqq6q; its own costs were **not measured**. Before them the two made +35.5 and
  +52.9 SOL a day.
- Not counted: failed transactions (2-4 % of FxPeUc's sends, about 0.0002 SOL each without tips); haqq6q's trades in
  coins priced in other tokens (up to 32,000 rows a day; W-haqq put two days of them near +77 SOL); positions open
  across midnight (they hold for seconds).
- Script and output: the session scratchpad's `dune/tracks/FX-DAYS/` (`days.py`, `curve_days.txt`, `amm_days.txt`). It
  reads two wallets' rows from 26 days of files in about 40 s.

## What it means

- **The money at the front of the block is real and steady.** Two bots made money on every whole day of two to four
  weeks, and haqq6q made more in the last eight days than before.
- **It does not show that we can take it.** Both are established. FxPeUc lands in the same block as the coin's
  previous trade on 73 % of its buys, anywhere in the block, at about 0.0015 SOL a round trip (W-Fx), and its exact
  choice of coins and exit was not reproduced: SC1's rule in its style lost even at its landing. Rule C (copy the
  wallets whose big buys paid over the two days before, sell at 3 s) was judged on only 11 unseen hours.
- **Next, when a lab slot is free (after run 9):** judge rule C on every whole day at the landings a fast bot could
  get, learn the scalpers' choice of coins and exits from two to four weeks of their own trades instead of two days,
  and measure who holds the places right behind the triggers and whether that is changing.
- **Unchanged:** the speed test on a rented server is the first step of a bot of our own, and it spends no SOL. No live
  trading.
