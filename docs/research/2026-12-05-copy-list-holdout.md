# Study CT, part 5e: the copy list holds when its days are split in two (5 Dec 2026)

Parts 5c and 5d judged one daily copy list: every wallet with at least 20 copies in the 7 days before, averaging more
than +0.05 a copy. That rule was the best of about 120 rules and places scored on the same 19 days, so its result could
be the luck of the choice. Here the rule is chosen on the first half of the days (16-25 Nov) and judged on the second
(26 Nov - 4 Dec). It was done in the session, from the same trade files and blocks, with part 5d's mixed pricing.

**Corrected at 09:30.** The first version (08:28) priced the stricter lists' real places with 43 sampled buys. A second
sample of 95 buys, drawn from the 14-day list's own copies and read off the real blocks the same way, puts that cost
higher: −0.067 a copy instead of −0.045 for the 14-day list. That list now makes about +0.09 a copy and +23.5 SOL a day
(the first version said +0.114 and +31), and its 7-day twin, about +0.11 a copy and +28 SOL a day with no losing day,
is the first choice. One of the new buys first read +1.84 SOL on a 1 SOL copy: the block reading priced a mayhem coin
(a curve that is not pump.fun's standard one) with a formula that does not hold for it. It is now valued strictly, as
the engine already values those coins; the first sample has no mayhem coin.

**Checked at 10:20 by four independent reviewers.** Four helpers re-ran the result from the same files, one lens each:
an independent reproduction, information from the future, the cost of the real place, and robustness. Every number
below reproduced to the last digit. Their corrections put the 7-day list at about +25 SOL a day at 1 SOL when one copy
of a coin is kept the paper's way, and about +15 to +20 if our copy always lands behind a whole group of one trader's
wallets (09:30: +27.8). Most of it comes from five traders. The next section has the checked numbers; the tables
further down keep the 09:30 ones.

**Rebuilt by the repo's code at 18:20.** `snipetech copylist` rebuilt every day from the same trade files and papered
the lists. With the research's settings it lands within 1 SOL a day of the research. With its own pricing, over the 18
whole days, the 7-day list makes about +23 SOL a day at 1 SOL, its worst day about +10, no day down. 4 Dec holds only
15 of its 24 hours in the bought files; the research counted it as a whole day, and the repo now refuses it. The next
section has the numbers.

## The repo's copy list (18:20)

`snipetech copylist` (src/snipetech/copylist/; docs/architecture.md, "The daily copy list") built every day from 9 Nov
to 4 Dec out of the same bought trade files and papered 16 Nov - 4 Dec: each coin once, 1 SOL a copy, a 0.01 bid,
mixed pricing, the sale 10 s after the buy.

**It reproduces the research.** With the research's settings (no penalty, completion races left in, the files' order)
the 7-day +0.10 list makes +40.47 SOL a day over 301.7 copies a day; the research made +41.89 over 309.6. With the
research's −0.056 on every copy: +23.58 against +24.55. The 0.97 a day between them is the companions: the repo knows a
wallet's companions only from the 28 days before the day, the research knew them from the whole period, and the check
of 10:20 put that at about 1 SOL a day. The listed wallets differ by 0 to 5 a day.

**Its paper prices each completion race as a failed buy and puts −0.0503 on every other copy.** A race is a copy whose
coin completes its curve within the 10 s with no trade between our place and the one that completes it; at the real
place such a buy mostly fails (4 of 5 sampled) and costs the bid and a fee. −0.0503 is the checked penalty without the
races; the research's −0.056 already holds them, so pricing the races with −0.056 would count them twice. Over the 19
days this pricing makes +21.84 a day, against +23.58 with −0.056 on every copy.

**Over the 18 whole days (16 Nov - 3 Dec), SOL a day at 1 SOL:**

| List | Files' order | One wallet per trader | Worst day | Days down | Listed a day |
|---|---|---|---|---|---|
| The 7-day +0.10 list | +22.72 | +23.31 | +9.70 / +11.40 | 0 | 63 |
| The 14-day +0.10 list | +23.10 | +23.08 | +6.39 / +8.35 | 0 | 88 |
| The 7-day +0.05 list (the rule of 07:15) | +13.38 | +16.21 | −14.73 / −7.72 | 3 | 150 |

- "One wallet per trader" keeps only each trader's listed wallet with the most copies in the window, as the starter
  list below advises. The 7-day list makes about +0.073 a copy (one wallet per trader +0.077), about 310 copies a day.
- Each day, the five traders who made the most (known only after the day) made 113 % of the 7-day list's money; the
  other listed wallets lost together.
- **4 Dec is a partial day.** The bought files hold its first 15 hours (the pull ended about 15:00). The research and
  the first preview of this paper (autopilot, round 16:57) counted it as a day: its +5.95, from 128 copies against
  about 310 on a whole day, was that preview's "worst day about +6". The repo refuses a day that misses more than an
  hour of its trades; a shorter hole leaves out the copies it falls inside (from the leader's buy to our sale).
- **What it changes:** nothing in the order of the next steps. On a server the copy list builds, lists and papers each
  day by itself (hourly at :47, catching up the last five days); its first real check is `copylist check` on a
  recorded day against the vendor's files.

## The copier trades the best 40 traders (6 Dec)

OKTech runs at most 40 snipers at once on a key (docs/oktech-audit-2026-11-06.md), so the live copier
(docs/architecture.md, "The daily copy list") keeps one sniper for each of the best 40 traders, ranked by their wallet's
list mean, and leaves the rest out. The paper above counts every listed trader. This check papers the same 18 whole days
with the list cut the way the book cuts it: each trader's wallet with the most window copies, the best N by its mean.

| Traders kept | SOL a day at 1 SOL | Worst day | Days down | Days better / worse than all |
|---|---|---|---|---|
| All (29 to 54 a day, 41 on average) | +23.31 | +11.40 | 0 | - |
| The best 50 | +23.28 | +11.40 | 0 | 1 / 1 |
| The best 40 | +23.15 | +11.40 | 0 | 4 / 4 |
| The best 30 | +22.13 | +11.55 | 0 | 7 / 10 |
| The best 20 | +20.36 | +8.01 | 0 | 3 / 15 |

- 8 of the 18 days listed more than 40 traders. On those days the best 40 made +25.83 a day, everyone +26.19.
- **What it changes:** nothing. The cap of 40 costs about 0.2 SOL a day on paper, so the +23 a day of a 1 SOL day
  stands for the copier as built. Fewer than 30 traders starts to cost real money.
- Code 3c803d0, the 7-day +0.10 list, one wallet per trader, each coin once, mixed pricing, a 0.01 bid, the sale 10 s
  after the buy (the paper of 18:20). Scratchpad `capstudy/`: `scripts/cut.py` (`cut_result.json`).

## What the checks changed (10:20)

**The 7-day list at 1 SOL and a 0.01 bid, mixed pricing: about +0.100 a copy over all its copies (09:30: +0.111) and
+25 SOL a day buying each coin once with the paper's tie order (09:30: +27.8).** Two corrections lower it:
- **Completion races.** A copy whose coin completes its curve within the 10 s sale keeps its one-trade-behind value in
  the lists, but the block readings returned nothing for it, so the penalty left it out. At the real place, 4 of the 5
  sampled race buys land at or after the transaction that completes the curve: the buy fails. Races are 3.4 % of the
  list's copies and 11.6 % of its value. Priced at their real place: +25.8 SOL a day; +24.3 if every race right behind
  the leader fails.
- **Bigger winners pay more.** The penalty grows with what a copy makes one trade behind (slope −0.16 and −0.175, found
  by two reviewers), and the sampled buys average +0.10 there against the list's +0.16. With the races: a penalty of
  −0.056 instead of −0.046, +0.100 a copy, +24.6 SOL a day.

**Which copy of a coin is kept moves it most.** 48 % of the list's copies share a coin and slot with another listed
wallet's copy. 84 % of those groups are one trader's wallets, and no copy lands between one trader's wallets (CLAUDE.md,
rule 2). The paper kept the first copy in the files' order (by wallet hash), in effect at random. Priced by copy type
(at 0.01: alone in its slot −0.027, the first of a group −0.149, a later one −0.036) and with the races:
- the files' order: +25.2 SOL a day;
- the first wallet in the block: +29.2;
- behind the whole group (the last wallet's place): about +15 to +20.

**The range.** About +15 to +29 SOL a day by the copy kept. Resampling whole traders as well as days, the 90 % interval
is about +6 to +45 (09:30: +18.8 to +36.4, days only), and the worst day can then be negative. At 2 SOL: +43.6 SOL a
day at 0.05 with the paper's tie order (09:30: +49.9), about +29 to +44 by the copy kept. The 0.05 bid's lead over 0.01
at 2 SOL is within noise: +0.016 a copy, interval −0.006 to +0.040.

**Five traders carry it.** Wallets that buy the same coins in the same slots were grouped into traders; 13 of the listed
wallets make the best five. The best five carry 85 % of the each-coin-once money: +23.6 SOL a day, 19 of 19 days up,
worst day +7.3, positive in both halves and on 94–100 % of their days. The other 212 traders make +4.2 a day (15 of 19
days up, worst day −9.9; −4.7 without their best 5 % of copies). Picked on 16–25 Nov and left out on 26 Nov – 4 Dec,
the second half falls from +28.7 to +5.7 SOL a day. The list keeps finding them: listed wallets keep 70 % of their
window's edge on the day, 74 % stay listed the next day, and those that drop off make +0.029 the next day against
+0.176 for those that stay.

**What held.**
- The windows use only earlier days. The split holds with a two-day gap, a one-week gap and the halves swapped.
- No single day or trader breaks it: leaving out each day gives +26.7 to +28.7 SOL a day, each trader at worst +20.5.
- The later half's higher penalty seen on the first sample (−0.011, then −0.066) does not hold on both samples: −0.048,
  then −0.055, difference −0.030 [−0.089, +0.026]; the median and the trimmed mean go the other way.
- The companions table was counted over all 26 days. Counted only from earlier days, the 7-day list loses about 1 SOL
  a day (23 wallets leave, 21 enter); the 14-day list of 08:28 lost 9 % (+31.0 to +28.3).
- Sale time: 5, 10 and 15 s are the same within noise; 20 and 30 s are worse (−6 and −7 SOL a day).

**The choice of list.** Priced by copy type, the 7-day and 14-day lists tie on SOL a day (+28.9 and +28.3, before the
races). The 7-day list still leads a copy (+0.104 against +0.094) and on its worst day (+11.8 against +4.3), so it
stays first.

**The daily stop is fragile.** With each copy's penalty drawn from the sampled buys instead of their mean, a 2 SOL stop
at 1 SOL ends at least one of the 19 days early in about half the draws (costing about 0.5 SOL a day); at 2 SOL it ends
one or two days in 19 (2 to 4 SOL a day).

**One sniper per wallet is not enough.** One OKTech sniper per listed wallet fires on every copy: 469 buys a day,
several of one coin in one slot, each pushing the price for the next. A rough model gives +11 to +28 SOL a day. A check
that skips a coin the wallet already holds cannot stop buys in the same slot; a copier of our own that sees all the
listed wallets' buys can buy each coin once.

No separate round of skeptics was run. The reviews cross-check each other: the reproduction and the robustness review
found the same tie and trader effects on two lists, and the penalty and robustness reviews found the same slope of the
penalty on value and the same day-weighted penalty (−0.054). The one correction that rests on a single review, the
races, is read directly off the block positions. The reviews are in the scratchpad's `dune/tracks/CT0/verify5e/`
(`reproduce/`, `leakage/`, `penalty/`, `robustness/`), one script and output per check.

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

The median of each threshold's rules; a 1 SOL copy at a 0.01 bid; SOL a day buying each coin once. One penalty
(−0.041) is used for every rule here. The lists of the last table pay more for their places, the stricter ones most,
so these rows read high: by about 0.006 a copy at +0.05, 0.005 to 0.03 at +0.10, 0.01 to 0.06 at +0.15 and 0.1 at
+0.20.

**The first choice: 7 days, at least 20 copies, more than +0.10 a copy.** About 65 wallets are on the list a day, 47
of them copied. Its penalty is read on the 101 sampled buys on it, weighted to where its copies come from. All 19 days,
at a 0.01 bid:

| Size | Strict | Mixed (the primary pricing) | SOL reading |
|---|---|---|---|
| 1 SOL | +0.090 (19 of 19 days up) | +0.111 [+0.079, +0.142] (19 of 19) | +0.129 (19 of 19) |
| 2 SOL | +0.108 (18 of 19) | +0.184 (19 of 19) | +0.252 (19 of 19) |

- Buying each coin once at 1 SOL: 310 copies a day at +0.090, about **+28 SOL a day**. The worst day made +11.7 SOL.
- 16-25 Nov +0.106 a copy, 26 Nov - 4 Dec +0.107.
- At 2 SOL a 0.05 bid beats 0.01: +0.200 a copy, about +50 SOL a day buying each coin once (at 0.01, +45).
- At OKTech's cheapest bid (0.003) it makes about +0.064 a copy and +13 SOL a day.

**The 14-day list (the 08:28 lead) comes close behind.** 90 wallets listed a day, 132 sampled buys with a reading:

| Size | Strict | Mixed | SOL reading |
|---|---|---|---|
| 1 SOL | +0.072 (18 of 19) | +0.092 [+0.056, +0.127] (18 of 19) | +0.109 (19 of 19) |
| 2 SOL | +0.072 (16 of 19) | +0.149 (18 of 19) | +0.216 (19 of 19) |

- Each coin once at 1 SOL: 334 copies a day at +0.070, about +23.5 SOL a day; the worst day made +2.5.
- 16 % of its copies are of wallets not on the 7-day +0.05 list. Their places cost −0.112 a copy at 0.01 (14 sampled
  buys), twice what the rest paid (−0.059, 118 buys). The 7-day rule leaves those wallets out.
- The time split chose the 14-day rule over the 7-day one by +31 to +28 SOL a day in its first half, with one penalty
  for both. Their places are what separates them now, measured on 101 and 132 sampled buys.

**A daily stop at 2 SOL lost fits the 7-day list at 1 and 2 SOL.** Buying each coin once, the copies in time order
through each day:

| List and size | Median day | Worst day | Lowest point in a day | Days a 2 SOL stop would end early |
|---|---|---|---|---|
| 7 days, 1 SOL | +28.4 | +11.7 | −1.1 | none of 19 |
| 7 days, 2 SOL (0.01) | +44.2 | +16.6 | −4.0 | 1 of 19 (it ended +16.6 without the stop) |
| 14 days, 1 SOL | +24.3 | +2.5 | −2.0 | 1 of 19 (it ended +24.3) |
| 14 days, 2 SOL (0.01) | +38.5 | −0.6 | −6.0 | 5 of 19 |
| The 07:15 list, 1 SOL | +24.2 | −6.8 | −7.6 | 4 of 19 |
| The 07:15 list, 2 SOL (0.01) | +35.7 | −41.3 | −41.3 | 8 of 19 |

Each copy is its value one trade behind plus the list's mean penalty. Real places vary around that mean, so real days
swing more than this.

**Sell 5 to 15 s after the buy.** The lists chosen with the 10 s sale, every copy sold 5 to 30 s after our buy, each
sale time with its own penalty; 1 SOL at a 0.01 bid unless named, SOL a day buying each coin once:

| Sale | 7 days: a copy | Days up | SOL a day | 7 days, 2 SOL at 0.05 | 14 days: a copy | SOL a day |
|---|---|---|---|---|---|---|
| 5 s | +0.111 | 19 of 19 | +27.4 | +0.219, +55 a day | +0.094 | +22.9 |
| 10 s | +0.111 | 19 of 19 | +27.8 | +0.200, +50 a day | +0.092 | +23.5 |
| 15 s | +0.108 | 19 of 19 | +26.7 | +0.185, +45 a day | +0.087 | +21.4 |
| 20 s | +0.093 | 17 of 19 | +21.6 | +0.150, +34 a day | +0.076 | +16.8 |
| 30 s | +0.090 | 15 of 19 | +20.4 | +0.131, +28 a day | +0.068 | +13.0 |

These lists keep more of their edge at 30 s than the 07:15 list (part 5d, "Sale time": half gone by 30 s), but days
turn down after 15 s. The 10 s timed sale stays.

**The bid: 0.01 at 1 SOL, 0.05 at 2 SOL, never the cheapest.** The stricter the list, the more traders land between
the leader and a cheap bid, and the bigger the penalty there. At 0.01 the 7-day lists pay about −0.05 up to +0.15;
the 14-day lists pay more:

| List (20 copies) | Wallets listed a day | Copies a day (each coin once) | Sampled buys | Trades between at 0.003 / 0.01 (median) | Penalty at 0.003 / 0.01 | A copy at 0.01 | SOL a day at 0.01 |
|---|---|---|---|---|---|---|---|
| 7 days, above +0.05 (the 07:15 list) | 155 | 1,032 (637) | 170 | 2 / 1 | −0.071 / −0.047 | +0.049 | +23.4 |
| 7 days, above +0.10 (first choice) | 65 | 469 (310) | 101 | 2 / 1 | −0.092 / −0.046 | +0.111 | +27.8 |
| 7 days, above +0.15 | 33 | 235 (158) | 42 | 3 / 1 | −0.123 / −0.051 | +0.175 | +21.6 |
| 7 days, above +0.20 | 17 | 101 (62) | 15 | 4 / 1.5 | −0.215 / −0.149 | +0.183 | +6.7 |
| 14 days, above +0.05 | 224 | 1,072 (652) | 170 | 2 / 1 | −0.086 / −0.058 | +0.042 | +18.8 |
| 14 days, above +0.10 | 90 | 496 (334) | 132 | 2 / 1 | −0.105 / −0.067 | +0.092 | +23.5 |
| 14 days, above +0.15 | 43 | 207 (134) | 41 | 3 / 1 | −0.160 / −0.100 | +0.148 | +14.3 |

All 19 days, mixed pricing, 1 SOL. The first sample (95 buys) was drawn from the 07:15 list, the second (95) from the
14-day +0.10 list. Each list's penalty weights its sampled buys by where its copies come from: on the 07:15 list, on
the 14-day list, on both, or on neither (17 % of the 14-day +0.05 list's copies, which take the list's plain mean). A
stricter list makes more a copy from fewer copies; SOL a day peaks at the 7-day +0.10 list.

## Still not proven

- The split uses the same 19 days the whole morning used. It shows that the rules rank the same from one half to the
  next, not that any rule holds in December.
- The places rest on 101 sampled buys for the 7-day list (90 % interval of its penalty at 0.01 about −0.07 to −0.02)
  and 132 for the 14-day list. Six buys stand for the 21 % of the 7-day list's copies that are not on the 14-day list.
- Five traders (13 wallets) carry 85 % of the 7-day list's each-coin-once money (checked at 10:20, above). The list is
  re-chosen every day from the days before, so leaning on its best traders is what it is built to do; still, if those
  five stop, change their ways or draw a crowd, most of the edge goes.
- The mixed pricing is a model of how the traders behind us act. Strict is positive for the 7-day list at 1 and 2 SOL.
- It has never run: there is no server, no fresh tape, and no live copy at 1 SOL.

## What it changes

- **The server's paper judges three lists side by side,** each coin once at 1 SOL and a 0.01 bid, mixed pricing: the
  7-day +0.10 list (about +0.08 a copy after the checks), the 14-day +0.10 list (about +0.06), and the frozen rule of
  07:15, the 7-day +0.05 list (about +0.04 before the checks).
- **The bid for a copy test is 0.01 at 1 SOL; at 2 SOL, 0.01 or 0.05 (within noise; the landing test tries both).**
  Never OKTech's cheapest.
- **The first day at size is 1 SOL behind the 7-day +0.10 list, with the owner's 2 SOL daily stop.** With the penalty
  drawn copy by copy, the stop ends at least one of 19 days early in about half the draws. A 1 SOL day checks the places
  first, and the money comes mostly from five traders.
- **The build: a copier that buys each coin once across the whole list** and sells 10 s after the buy, not one OKTech
  sniper per wallet. The book makes and stops copy snipers from the lab's rankings (docs/architecture.md); `snipetech
  buy` (docs/own-buyer.md) sends our own capped buys. Neither yet copies a daily list each coin once.
- **Sell 5 to 15 s after the buy; the 10 s timed sale stays.**
- **Watch the five traders.** The daily list and the paper report their share; if it falls, so does the edge.

## A starter list for a new server (5 Dec)

The 7-day +0.10 list for 5 Dec, chosen from 28 Nov - 4 Dec 14:55, is in `docs/research/2026-12-05-starter-list.csv`:
107 wallets of 86 traders (wallets grouped as in the robustness review), with each wallet's copies and strict mean in
the window. Four of the five traders are on it, with 11 wallets: T1 (7 wallets, among them `HUVgCACk…`), T3 (2,
`EgYa22bN…`), T4 (`CyaE1Vxv…`) and T6 (`6DQAGJT7…`). The fifth was not listed that day. A new server's first copy
test can start from it while its own tape fills; it goes stale in days (74 % of listed wallets stay listed from one day
to the next). Follow one wallet per trader: T1's seven wallets buy the same coins in the same slots.

## Files

Scratchpad `dune/tracks/CT0/`:
- `ct5_starter_list.py`: the starter list (`out/ct5f/starter_list_2026-12-05.csv`, copied to the repo with labels).
- `ct5_holdout_grid.py`: the 90 rules on each half (`out/ct5e/holdout_grid.csv`, `ct5_holdout_grid.out`; its last
  lines needed scipy, so the rank correlations were computed from the csv in the session).
- `ct5_holdout.py`: the first split, four rules at C0-C3 (`ct5_holdout.out`).
- `ct5_strictest.py`, `ct5_strictest2.py`, `ct5_strict_pen.py`, `ct5_strict_table.py`, `ct5_lead14.py`,
  `ct5_daystop.py`: the 08:28 version, penalties from the first sample only (`.out`).
- `make_ct5f_in.py`: the second sample, 95 of the 14-day list's copies outside create blocks, 5 a day, none of the first
  sample's (`out/ct5f/blk_sample.parquet`, `ct5f_in.json`); its 190 blocks read by `ct_blocks.py` (`ct5f_out.jsonl`).
- `ct5f_blk_size.py`: the second sample's places and readings, at 10 s (`out/ct5f/blk_readings.csv`) and with
  `CT5_SALE_S` = 5, 15, 20, 30 (`out/ct5f_<N>s/`). Its engine check matches at 10 s (269 readings, mean +0.0002).
- The mayhem fix (09:20) is in `ct5f_blk_size.py` and `ct5_blk_size.py`: mayhem coins are valued strictly in all three
  pricings, as `ct5_place_mixed.py` and `ct5_place_size.py` value them. `ct5f_pen_outliers.py` found the coin.
- `ct5f_lead14.py`: the penalty by sample, bid and pricing (`ct5f_lead14.out`). `ct5f_rule.py <days> <copies> <mean>`:
  one rule's full check with the weighted penalty (`ct5f_rule_*.out`). `ct5f_strict_table.py`: the last table
  (`out/ct5f/strict_table_both.csv`). `ct5f_rule_horizon.py`: the sale-time table (`out/ct5f/rule_horizon_*.csv`).
  `ct5_lead_horizon.py`: the same for the 14-day list with a plain mean (`ct5_lead_horizon_*.out`).
