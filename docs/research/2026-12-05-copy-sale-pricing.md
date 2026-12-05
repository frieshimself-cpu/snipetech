# Study CT, part 5d: the copy engine charged our own buy twice (5 Dec 2026)

Every copy study of 5 Dec (parts 1-6 and 5c, docs/research/2026-12-05-*.md) priced our sale with the engine's
"strict" reading. That reading sells our coins into the curve as it was recorded. The recorded curve never held our
paper copy, so it lacks the SOL our own buy put in. We paid our own push on the price twice: once when buying
(right), and again when selling (wrong). This part prices every copy three ways and redoes part 5c's estimate. It was
done in the session itself, the same morning, from the same trade files and blocks.

## The answer

**The error was large at 1 SOL: a copy was charged about 0.03 SOL too much.** At 0.2 SOL it was about 0.001.

**Priced the most realistic way, this morning's daily copy list pays on paper at a 0.01 SOL bid.** The list is the one
part 5c set: every wallet with at least 20 copies in the 7 days before, more than +0.05 on average (chosen with the old
pricing, unchanged). Its copies outside create blocks, at the places real bids get (95 buys read off 190 blocks):

| Bid | Old (strict) | Mixed (the primary pricing) | Days up (mixed) | SOL reading (upper) |
|---|---|---|---|---|
| 0.003 (OKTech's cheapest) | −0.003 [−0.030, +0.024] | +0.020 [−0.006, +0.046] | 15 of 19 | +0.034 [+0.007, +0.060] |
| 0.01 | +0.032 [+0.005, +0.058] | **+0.055 [+0.029, +0.081]** | 19 of 19 | +0.069 [+0.043, +0.096] |
| 0.05 | +0.011 [−0.012, +0.034] | +0.035 [+0.012, +0.058] | 16 of 19 | +0.050 [+0.026, +0.074] |

A 1 SOL copy after every cost, 16 Nov - 4 Dec; 90 % intervals with the days and the sampled buys resampled.

- **Buying each coin once** (about 640 copies a day): +0.042 a copy at 0.01, about **+27 SOL a day** at 1 SOL (old:
  +0.020, +12). At 0.003: +0.008, about +5 SOL a day.
- **At 0.01 every day was up.** The worst day made +0.004 a copy; 16-25 Nov +0.050, 26 Nov - 4 Dec +0.061.
- **At 0.2 SOL a copy it is still about zero:** +0.001 at 0.003, +0.003 at 0.01. The bid and OKTech's fee are the same
  at any size.

**Still a lead, not a proven rule:**
- The list's rule was the best of about 120 rules and places scored this morning. The rule set before any result (5
  copies, positive) makes +0.020 one trade behind and −0.010 two behind, before the real places' penalty: about
  nothing where a bid lands.
- It lives in the best wallets. Without the best 5 it makes +0.036 a copy at 0.01; without the best 20, about zero.
- The places come from 95 sampled buys, and the mixed pricing is a model of how the traders behind us would have acted.
- It has never run: there is no server, no fresh tape, and no live copy at 1 SOL.

**The four lead wallets, three trades behind (up to three in his block, 2.4 on average), all days, mixed:**

| Wallet | Copies | Old (strict) | Mixed | Days up | 9-12 Nov (never used), mixed |
|---|---|---|---|---|---|
| Cupseyy | 604 | +0.093 | +0.105 | 21 of 26 | +0.011 (old −0.002) |
| Gake Side | 138 | +0.045 | +0.065 | 18 of 25 | −0.002 |
| Schoen | 281 | +0.051 | +0.071 | 18 of 23 | +0.092 |
| Cooker | 204 | −0.055 | −0.030 | 10 of 23 | −0.085 |

Part 2's Cupseyy estimate from real blocks (+0.09 a copy on the judged days) becomes about +0.10.

## The error

The engine's strict sale is `min(S × T / (V + T), real SOL) × (1 − 1.25 %)`. S and V are the curve's recorded SOL
and coins just before the sale, and T is our coins. A paper copy is not in the record, so S lacks our SOL. On a curve
holding 40 SOL, a 1 SOL buy sold at once, with no trade in between, gives back 0.941 SOL of the 0.988 that went into
the curve. In reality it gives back all 0.988, before the sale's fee. The gap is about twice our SOL over the curve's
SOL: 2.5 % to 5 % of a 1 SOL copy, 0.5 % to 1 % of a 0.2 SOL one (0.001 to 0.002 SOL).

Part 1 (docs/research/2026-12-05-copy-calibration.md) could not see it. It checked our 48 real copies, whose own buys
are in the record, so the strict sale was right for them (its script says so). The paper's copies are not in the
record.

## Three pricings

- **Strict** (the old one): our coins sold into the curve as recorded. A lower bound: it leaves our SOL out.
- **SOL reading**: every later trade keeps its SOL amount, so our SOL stays in the curve. An upper reading: a later
  sale of a fixed number of coins takes out more SOL once our buy has lifted the price.
- **Mixed, the primary pricing from now on**: later buys keep their SOL and later sales keep their coins, as the
  curve's own instructions are written. A buy sends an exact SOL amount (36 of 40 front buys in study FB3); a sale
  sends an exact number of coins. Every later trade of the coin up to our sale is replayed behind our buy.

How far each moves the copies (1 SOL, after every cost):

| Copies | Strict | Mixed | SOL reading |
|---|---|---|---|
| All copies, one trade behind (26 days) | −0.092 | −0.058 | −0.049 |
| The list's copies outside create blocks, one trade behind | +0.072 | +0.096 | +0.111 |

The list's coins are busier, with more selling inside the 10 s, so the mixed pricing gives back less of the gap there.

**Checks:**
- The strict column reproduces this morning's figures exactly, on every copy and every block reading.
- The mixed replay matches a hand calculation. A round trip with no later trade returns exactly what went in.
- Mixed is never above the SOL reading and never below strict, on all 1,520 block readings.

## What it changes

- **Roadmap, 07:15:** "nothing at OKTech's cheapest bid; at 0.01 a thin lead" becomes "about +0.02 at 0.003, not
  proven; about +0.04 to +0.055 a copy at 0.01 on paper, every day up".
- **The frozen rule of part 5c stands as written:** its wallets are chosen with the old pricing. Judge it with the
  mixed pricing, against about +0.04 a copy (each coin once) at a 0.01 bid.
- **Size matters more than it looked.** A 1 SOL copy pays where a 0.2 SOL copy does not. 2 SOL was not priced.
- **The next steps keep their order:**
  1. A server, then paper over its first days of fresh tape.
  2. A landing test at 0.01 behind the list's wallets (0.2 SOL, inside the standing yes). It measures the place; it
     cannot show profit.
  3. A 1 SOL day only with the owner's yes and a daily stop.
- **Not checked:**
  - The repository's own lab and paper code (whether they price the same way).
  - Runs 8 and 9. Run 9 reported all three readings for its pool lead; on the curve they were not re-run.

## Files

Scratchpad `dune/tracks/CT0/`:
- `ct5_place_sol.py` (out/ct5c/) and `ct5_place_mixed.py` (out/ct5d/): every copy with `net1`/`net02` (strict),
  `net1s`/`net02s` (SOL reading) and `net1m`/`net02m` (mixed).
- `ct5_blk_sol.py`: the 190-block readings with all three (`out/ct5d/blk_readings.csv`).
- `ct5_sol_estimate.py [s|m]`: the lists and the block estimate (`ct5_sol_estimate.out`, `ct5_mixed_estimate.out`).
- `ct5_sol_cupseyy.py`: the four lead wallets (`ct5_mixed_cupseyy.out`, `ct5_sol_cupseyy.out`).
