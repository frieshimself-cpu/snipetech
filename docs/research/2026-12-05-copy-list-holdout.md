# Study CT, part 5e: the copy list holds when its days are split in two (5 Dec 2026)

Parts 5c and 5d judged one daily copy list: every wallet with at least 20 copies in the 7 days before, averaging more
than +0.05 a copy. That rule was the best of about 120 rules and places scored on the same 19 days, so its result could
be the luck of the choice. Here the rule is chosen on the first half of the days (16-25 Nov) and judged on the second
(26 Nov - 4 Dec). It was done in the session, from the same trade files and blocks, with part 5d's mixed pricing.

## The answer

**Choosing on the first half and judging on the second keeps the result.** 90 rules were scored on each half: look
back 3, 7 or 14 days; at least 5, 10, 20, 30 or 50 copies; an average above 0, +0.02, +0.05, +0.10, +0.15 or +0.20 a
copy. The wallets were chosen with the old (strict) pricing, as before. Each copy was priced one trade behind (a 0.01
bid's place) at 1 SOL, with the 0.01 places' penalty (−0.041) taken off; copies outside create blocks only.
- The rules rank the same way in both halves: rank correlation +0.97 for a copy, +0.91 for SOL a day (the 89 rules
  with at least 20 copies a day).
- 82 of the 89 make money a copy in the second half. The median rule makes +0.072.
- The first half's best by SOL a day (14 days, 20 copies, more than +0.10): +31 SOL a day in the first half, +33 in
  the second, buying each coin once. Its 7-day twin, the best of the four rules first split this way, makes +28 and +30.
- Wallets with a good past keep a good future: a stricter average gives more a copy in both halves.

| Average above | Rules | A copy, 16-25 Nov | A copy, 26 Nov - 4 Dec | SOL a day, first / second half | Copies a day (second half) |
|---|---|---|---|---|---|
| 0 | 15 | −0.009 | +0.002 | −24 / −11 | 3,300 |
| +0.02 | 15 | +0.011 | +0.022 | +7 / +17 | 2,054 |
| +0.05 | 15 | +0.042 | +0.055 | +19 / +25 | 1,085 |
| +0.10 | 15 | +0.100 | +0.113 | +24 / +27 | 553 |
| +0.15 | 15 | +0.145 | +0.172 | +15 / +27 | 308 |
| +0.20 | 14 | +0.229 | +0.222 | +10 / +16 | 154 |

The median of each threshold's rules; a 1 SOL copy at a 0.01 bid; SOL a day buying each coin once.

**The new lead: 14 days, at least 20 copies, more than +0.10 a copy.** About 90 wallets are on the list a day, 55 of
them copied. Each pricing has the penalty read on the lead's own sampled buys (43 of the 95). All 19 days, at 0.01:

| Size | Strict | Mixed (the primary pricing) | SOL reading |
|---|---|---|---|
| 1 SOL | +0.094 (18 of 19 days up) | +0.114 [+0.067, +0.161] (19 of 19) | +0.132 (19 of 19) |
| 2 SOL | +0.114 (18 of 19) | +0.192 (18 of 19) | +0.260 (19 of 19) |

- Buying each coin once at 1 SOL: 334 copies a day at +0.093, about **+31 SOL a day**. The worst day made +8.7 SOL.
  The 07:15 list makes about +27 SOL a day from twice the copies, and its worst day lost 2.3.
- 16-25 Nov +0.102 a copy, 26 Nov - 4 Dec +0.114.
- Every pricing is positive at 2 SOL, unlike the 07:15 list's (strict −0.004): here a 2 SOL copy does not rest on the
  pricing alone.
- At OKTech's cheapest bid (0.003) it makes about +0.05 a copy and +10 SOL a day (the 7-day twin: +0.050, +9).
- The 7-day twin (65 wallets listed a day, 42 sampled buys) is the same within 0.001 a copy at 1 SOL: +0.113 mixed,
  +0.093 strict, [+0.065, +0.159], 19 of 19 days up, about +29 SOL a day; at 2 SOL +0.190 mixed, +0.114 strict.

**A daily stop at 2 SOL lost fits it at 1 SOL.** Buying each coin once, the copies in time order through each day:

| List and size | Median day | Worst day | Lowest point in a day | Days a 2 SOL stop would end early |
|---|---|---|---|---|
| The lead, 1 SOL | +32.1 | +8.7 | −1.5 | none of 19 |
| The lead, 2 SOL | +53.5 | +11.4 | −3.2 | 3 of 19 (they ended +11, +16 and +54 without it) |
| The 07:15 list, 1 SOL | +27.9 | −2.4 | −7.0 | 4 of 19 (three ended +7 to +24 without it) |
| The 07:15 list, 2 SOL | +43.1 | −32.7 | −32.7 | 7 of 19 |

Each copy is its value one trade behind plus the list's mean penalty. Real places vary around that mean, so real days
swing more than this.

**The bid: 0.01 or 0.05, never the cheapest.** The stricter the list, the more traders land between the leader and a
cheap bid, and the bigger the penalty there. At 0.01 the penalty barely moves:

| List (7 days, 20 copies) | Wallets listed a day | Copies a day (each coin once) | Sampled buys | Trades between at 0.003 / 0.01 (median) | Penalty at 0.003 / 0.01 | A copy at 0.01 | SOL a day at 0.01 |
|---|---|---|---|---|---|---|---|
| Above +0.05 (the 07:15 list) | 155 | 1,032 (637) | 95 | 2 / 1 | −0.076 / −0.041 | +0.055 | +27.0 |
| Above +0.10 | 65 | 469 (310) | 42 | 4 / 1 | −0.107 / −0.043 | +0.113 | +28.6 |
| Above +0.15 | 33 | 235 (158) | 16 | 4 / 1 | −0.150 / −0.041 | +0.184 | +23.1 |
| Above +0.20 | 17 | 101 (62) | 7 | 4 / 1 | −0.183 / −0.049 | +0.283 | +12.9 |
| 14 days, above +0.10 (the lead) | 90 | 496 (334) | 43 | 3 / 1 | −0.107 / −0.045 | +0.114 | +31.0 |

All 19 days, mixed pricing, 1 SOL. A stricter list makes more a copy from fewer copies; SOL a day peaks around +0.10.

## Still not proven

- The split uses the same 19 days the whole morning used. It shows that the rules rank the same from one half to the
  next, not that any rule holds in December.
- The stricter lists' penalty rests on few buys: 43 for the lead (90 % interval at 0.01 about −0.088 to −0.004), 16
  above +0.15, 7 above +0.20. The 95 buys were drawn from the 07:15 list, which the lead only overlaps.
- The best 20 wallets give 81 % of the lead's money (the best 5, 41 %). Without the best 5 it makes +0.095 a copy,
  without the best 20 +0.022. The list is re-chosen every day from the days before, so leaning on its best wallets is
  what it is built to do; still, it lives in a few wallets.
- The mixed pricing is a model of how the traders behind us act. Strict is positive here too.
- It has never run: there is no server, no fresh tape, and no live copy at 1 SOL.

## What it changes

- **The server's paper judges the lead beside the frozen rule of 07:15:** the lead (14 days, 20 copies, more than
  +0.10, chosen strict) against about +0.09 a copy buying each coin once at 0.01 (mixed); the frozen rule against about
  +0.04.
- **The bid for every copy test is 0.01 (or 0.05), never OKTech's cheapest.**
- **The first day at size is 1 SOL behind the lead's list, with the owner's 2 SOL daily stop.** On paper the stop
  never ended a day early in 19. The paper no longer says no to 2 SOL for this list (+0.114 even priced strictly), but
  a 1 SOL day checks the places first, and the money still comes mostly from 20 wallets.
- **A build step for the server's first days:** the book makes and stops copy snipers from the lab's rankings
  (docs/architecture.md). Feeding it this list (50 to 90 wallets that change every day, one OKTech sniper each through
  `oktech.list_copy_sniper`) is new.
- **Selling at 5 to 15 s is the same; 30 s gives half** (part 5d, docs/research/2026-12-05-copy-sale-pricing.md,
  "Sale time"). The 10 s timed sale stays.

## Files

Scratchpad `dune/tracks/CT0/`:
- `ct5_holdout_grid.py`: the 90 rules on each half (`out/ct5e/holdout_grid.csv`, `ct5_holdout_grid.out`; its last
  lines needed scipy, so the rank correlations were computed from the csv in the session).
- `ct5_holdout.py`: the first split, four rules at C0-C3 (`ct5_holdout.out`).
- `ct5_strictest.py` and `ct5_strictest2.py`: the 07:15 list and the 7-day twin with their own penalties, the three
  pricings, the halves, each coin once, the best wallets (`.out`).
- `ct5_strict_pen.py` and `ct5_strict_table.py`: the penalty and the result by how strict the list is (`.out`).
- `ct5_lead14.py`: the lead's checks (`ct5_lead14.out`). `ct5_daystop.py`: the daily stop (`ct5_daystop.out`).
