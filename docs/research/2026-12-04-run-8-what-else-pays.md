# Research run 8: what else pays (4 Dec 2026)

The owner, 4 Dec 09:26 UTC: "Okay so be better find something that works keep looking and don't come back until you
found a way. Because there is a way." Then their theory (bots buy right after the creator's first sale, betting on the
team's "main" buy) and "how do we replicate this? I have a few wallets we can do it on to try and lmk if it makes
profits".

Run 8 put about ten research tracks on the trade files bought that morning (PumpFunData: every pump.fun curve and
PumpSwap trade; 2.5 days on disk while they ran, 2 Dec 00:00 to 4 Dec 10:59, PumpSwap from 3 Dec) and on the public
chain. Each track chose its rule on the older part of its window and judged it on the newer part. The claim plan's own
checks (R8D, R8A) are in `2026-12-02-first-social-fee-claims.md`, "The claims since the study". The tracks' reports,
scripts and data are in the session scratchpad, `dune/tracks/<track>/`.

## Report

No track found a strategy that makes money on pump.fun coins at a landing OKTech can buy. One lead appeared outside
pump.fun coins: coins launched straight on PumpSwap. After the first buy of 5 SOL or more into such a pool, buying in
the next block and selling 60 s after the big buy made +0.079 SOL per 1 SOL trade. That was 1,616 trades in 26 hours,
and every hour was up. It rests on those 26 hours only. A study (LD) is judging it on older days as they download, and
asking how it could run. (Corrected 4 Dec ~20:00 UTC: LD found the lead a replay error. In about one trade in seven
the pool's creator empties the pool before our sale, and R8C's replay never lost our stake there. Counted properly the
rule loses: −0.010 SOL per 1 SOL trade on 19 whole older days, −0.047 on 3-4 Dec.
docs/research/2026-12-04-pumpswap-launch-lead.md.) The claim plan is being re-priced on complete trade lists (CL). The two profitable scalpers'
edge is a rule only in the place right behind the trade that triggers it; OKTech cannot land there, and only a fast bot
of our own could try (SC).

| Track | Question | Answer | Checked |
|---|---|---|---|
| W-Fx, W-haqq | Can the two profitable scalper wallets be copied? | No. Copies lose at OKTech's landing: −0.005 to −0.008 SOL per 0.2 SOL copy of FxPeUc, −0.0102 of haqq6q. Their edge is being first, at 0.0007 to 0.0015 SOL a round trip against OKTech's 0.0075. | SC confirms: the edge is where they land |
| DS | The owner's theory as a rule (buy right after the creator's first sale) and as copies of the wallets that do it | Loses at every landing OKTech can get. 0.84 % of fresh-coin first buys land there; counting the wallet that buys in the create transaction as the creator, 1.72 %, and 18 % of haqq6q's. As a rule: −0.0149 per 0.2 SOL over 21,862 newer trades. None of 36 candidate wallets is positive to copy in both halves. | DS2 confirmed by two skeptics, with those corrections; the full study DS (4 Dec): docs/research/2026-12-04-dev-sell-flip.md |
| R8A | Hold coins hours to days before a first claim | All 64 plain rules lose (19 Sep – 25 Nov) | yes (claims doc) |
| R8C | Which on-chain events pay a buyer who comes after them | None on pump.fun coins: −0.006 to −0.03 per 0.2 SOL at every landing. One lead outside them (below). | its own five trap checks; LD (4 Dec ~20:00): the lead is a replay error and loses |
| R8E | Providing liquidity on pump.fun's PumpSwap pools | Loses. No rule of 11,184 passes even on its own older part. The best one available loses −7.8 % a position on the newer part. | no |
| R8F | Momentum, reversal, ranking and revival on coins 1–15 days past migration (hourly) | Loses. Chosen rules lose −0.008 to −0.016 per 0.2 SOL on the newer 6 days; none of 402 rules pays without its best 5 coins. | no |
| SC | Is the scalpers' profit a rule we could run, or only their speed? | Speed and place. The best rule makes +0.086 per 1 SOL trade right behind the leader's trade, +0.010 to +0.013 where the scalpers really land, and loses at OKTech's landing (below). | two studies, two skeptics each, synthesis |
| R8B | Holding migrated coins for 1 hour to 30 days (a dataset of the 58,707 migrations since 3 Oct) | Loses at every entry we can get. Every coin bought the minute after its migration: −0.106 per 0.2 SOL after 1 hour, −0.19 after 7 days. The one rule of 22,040 that survived its choosing part lost on newer days. | its own checks against the every-trade files; no skeptic |

### The lead: the first big buy into a coin launched straight on PumpSwap (R8C)

**Corrected 4 Dec ~20:00 UTC (study LD, four checkers): the numbers below are a replay error.** R8C's exit price put
our SOL back into the pool at the sale, so when the creator emptied the pool first (about one trade in seven), the
replay lost almost nothing where the real trade loses the whole stake. Counted properly, R8C's own 1,616 trades make
−0.056 per 1 SOL trade (not +0.079), and the rule loses on 19 whole older days (−0.010 per 1 SOL trade, 6 of 19 days
up). docs/research/2026-12-04-pumpswap-launch-lead.md. The "Rugs" line below is wrong in the same way: the 17 %
emptied pools are in the numbers, but at the wrong price.

- **Which coins.** Pools created straight on PumpSwap, not pump.fun coins. In these pools SOL is the base and the coin
  the quote, the opposite of pump.fun's pools (checked on chain on 2 pools). About 2,350 new ones a day.
- **The trade.**
  - The event is the first buy of 5 SOL or more within 60 s of the pool's creation (net per transaction). About 1,500
    happen a day.
  - Buy in the next block. Sell everything 60 s after the big buy.
- **Numbers, 3 Dec 00:00 – 4 Dec 08:00 (26 hours):**

| Size | Mean a trade (90 %) | Median | Win | SOL a day if every event is taken | Without best 1 / 5 / 10 pools |
|---|---|---|---|---|---|
| 0.2 SOL | +0.0101 (+0.0084 to +0.0118) | +0.0026 | 55 % | +15.0 | +0.0099 / +0.0092 / +0.0086 |
| 1 SOL | +0.0789 (+0.0706 to +0.0873) | +0.0419 | 65 % | +117.8 | +0.0780 / +0.0749 / +0.0720 |

- **Consistency.** Both days were up, and 26 of 26 hours were up at 1 SOL.
- **Landing barely matters.** At 1 SOL:
  - in the big buy's block: +0.087;
  - next block: +0.079;
  - +1 s or +3 s: +0.078;
  - +10 s: +0.062.
- **Rugs.** In 17 % of pools the liquidity was pulled within 60 s. Those losses are in the numbers.
- **Real fills.**
  - 12 real wallets made this exact trade, buying 0.2–1 s after the big buy and selling everything 30–90 s later.
    They made +1.274 SOL on 17.16 SOL (+7.4 %), and all 12 won.
  - The model's copy of their trades gives the same +1.274.
  - A broader set of 61 followers made +10.5 %. Picking wallets that sold within 120 s favours winners, so this proves
    the prices, not the win rate.
- **R8C's trap checks.** The lead survived all five:
  - reserves are read before the trade;
  - only SOL-quoted rows are used;
  - wash trading;
  - real fills;
  - fees (0.30 % taken in the coin; R8C charged 1.25 % a side plus 0.0075).
- **Why it may still be wrong.**
  - It is one regime of 26 hours.
  - The same pool creators and the same first big buyers keep coming back: 4dCc4pcT made 59 pools, and 2jp8voVf made
    56 first big buys. The first minute's rise may be the launchers' own scheme, which could change once followers
    appear.
  - Nobody runs it at size: 58 follower wallets, none more than twice.
  - OKTech's known modes are pump.fun-specific. Whether Hunt on PumpSwap can fire on it is unknown.

### Liquidity provision on PumpSwap (R8E)

- **The LP's cut is tiny.**
  - Under 420 SOL of market cap a trade pays 1.25 %. The LP gets 0.02 % of it, the protocol 0.93 % and the creator
    0.30 %.
  - From 420 SOL up, the LP gets 0.20 %.
  - Fee income per hour, as a share of the pool: 0.35 % in the pool's first hour, 0.07 % at 1–3 h, under 0.01 % after
    6 h.
- **Getting in and out costs more.** A deposit needs both sides, so the LP buys the coin first and sells it at the end:
  about 2.2 % of a 1 SOL position. Earning that back takes 30 h in a pool aged 1–3 h, and the pools die first.
- **The real LPs were creators.** The only sizeable LPs in the files (4 positions, 433 SOL) were the coins' own
  creators propping up their coins. Their LP side lost 76–91 %.

### Hourly moves on coins 1–15 days past migration (R8F)

- **Every rule loses.**

| Rule | Newer part (28 Nov – 4 Dec) |
|---|---|
| Buy after a 4 h fall of 20 %+ on 5x volume, sell 1 h later | −0.0084 per 0.2 SOL |
| Every 4 h, buy the bottom fifth by 7-day return | −0.0093 |
| Revival after a crash | −0.0162 |

- **Why.**
  - These pools are thin: a median 19 SOL of depth a day after migration.
  - A round trip costs 3–5 % of a 0.2 SOL stake.
  - The average live coin falls 4–7 % a day.
- **One pattern holds everywhere.** An hour up 30 % or more is followed by a fall: −8 % to −13 % over the next 4 hours.
  A long-only bot can use that only to sell into spikes.

### Holding migrated coins for hours to weeks (R8B)

- **The data.** R8B listed every migration since 3 Oct from the chain (about 932 a day, 525 of them SOL-priced and not
  mayhem), decoded a random 1 in 16, and priced them on GeckoTerminal candles (minute candles on 10 complete days,
  hourly on 21) and on the every-trade files of 3 – 4 Dec. The two price sources agree on the same coins (−0.096 against
  −0.097 a trade).
- **Every coin loses, the longer the worse.** At 0.2 SOL a coin, with a trading app's cost:

| Entry | 1 hour | 6 hours | 1 day | 7 days |
|---|---|---|---|---|
| The minute after the migration (245 coins) | −0.106 | about −0.15 | about −0.15 | −0.19 |
| Every trade, 3 – 4 Dec (438 coins) | −0.043 | −0.121 | −0.142 | |

  The typical coin loses 94 % of its price within the hour, then barely moves.
- **Waiting only shrinks the loss** to the cost of a round trip (about −0.009 to −0.010 at 0.2 SOL); no cell is positive
  without its best 5 coins.
- **A basket hoping for one huge winner loses too:** 0.08 to 0.19 SOL per 0.2 SOL coin. The best of 506 coins rose
  11.5×; none reached 100×. Breaking even would take one 100× coin in about 210.
- **Rule search.** 22,040 rules on the older 60 %; one stayed positive without its best 5 coins, and it lost on the newer
  40 % (−0.027 a trade at 0.2 SOL, −0.079 without its best 5). The smallest size loses least, so its capacity is zero.

### The scalpers: a rule, or only their speed? (SC)

Two studies looked for a rule behind FxPeUc's and haqq6q's profit. SC1 learned it from their own trades. SC2 scanned the
market blind to them. Each chose on 2 – 3 Dec and was judged once on 4 Dec 00:00 – 10:58. Two skeptics checked each
(data; realism), and a synthesis wrote the answer.

- **The answer: speed and place.** Rules like theirs pay only in the place right behind the buy that triggers them,
  inside the same block. One trade later most of the profit is gone. The scalpers reach that place at about 0.0015 SOL
  a round trip.
- **The best rule (SC1's rule C).** Each day, list the wallets (about 400) whose buys of 1 SOL or more paid to copy over
  the two days before. Buy right behind each such buy and its regular followers, in fresh curve coins that are not
  mayhem coins. Sell at 3 s. Judged on 859 trades in 471 coins:

| Where we land | 1 SOL a buy | 0.2 SOL a buy |
|---|---|---|
| Right behind the leader's trade (a ceiling: another wallet holds that place on 65 % of the trades) | +0.0858 a trade, +161 SOL a day (cost 0.0015); +0.0798 at OKTech's 0.0075 | +0.0157 |
| Where FxPeUc and haqq6q really land | +0.010 to +0.013 a trade, +19 to +24 SOL a day; +2.8 to +5.2 without the best 5 coins | about zero |
| OKTech's landing and timing (cost 0.0075) | −0.001 to −0.019 | −0.006 to −0.010 |

- **The runner-up (SC2's rule A):** buy right behind a 1 SOL+ buy, not by the creator, among a coin's first
  10 transactions; sell at 3 s. As the first outside buyer after the launch's own bundle: +0.0215 per 1 SOL trade
  (+96 SOL a day), +0.0017 per 0.2 SOL. With one outside bot ahead of us: −0.0121 and −0.0049. SC2's own "+0.007 /
  +0.048" was refuted by its skeptic.
- **Checked.** Both skeptics rebuilt every headline number. Simulated fills match 99.95 % of about 31,800 real scalper
  fills within 0.01 %. Only 11 hours were truly unseen, and how other buyers react to our 1 SOL buy (it moves the price
  4 – 5 %) was not checked.
- **OKTech cannot run it.** Its copies land a median 1 – 2 buyers behind the leader at every bid from 0.003 to 0.3 SOL
  and cannot sell for about 1.3 s. Live 0.2 SOL copies of rule C's top leaders (Cented, Decu) and Yugi made +0.01 SOL,
  then −0.11 SOL (23 – 24 Nov).
- **A fast bot of our own** would need:
  - a bare-metal server near the block leaders (Frankfurt, $296 – 398 a month; corrected 4 Dec 20:55: also billed by
    the hour, about $0.26 – 0.55, so a day's speed test costs about $6 – 13);
  - Helius LaserStream at `processed` (already paid) on the listed wallets; rule A also needs raw shreds;
  - plain pump.fun transactions with a high compute price and small tips, as FxPeUc sends them (about 0.0015 SOL a
    round trip); the repo's own `snipetech buy` sends only Jito bundles, so this is new signing code.
  Winning 1 in 4 crowded places, and the next block otherwise, gives rule C +0.016 per 1 SOL trade (+29 SOL a day) and
  +0.0018 per 0.2 SOL: it works only at 1 SOL a buy, above the standing yes.
- **The first step costs no SOL:** for one day on a new server, log when each trigger reaches us against its slot. Stop
  if most arrive after their block has closed. Otherwise, with the owner's yes: 100 fills of 0.02 SOL through our own
  sender, sold at 3 s, stopped at 0.5 SOL lost; pass if we land right behind the run in 1 of 4 crowded blocks at
  0.003 SOL a round trip or less.

### Errors found in the project's beliefs

1. **PumpSwap reserves in the bought files are the pool BEFORE the trade.** The curve's are after it (R8F, 20 of 20
   swaps on chain). Fixed in `src/snipetech/pumpfundata.py`'s docstring.
2. **The data notes' "fee-free" wash trading was wrong.** Pools that are not pump.fun coins charge 0.30 % taken in the
   coin, so `fee_lamports` is 0 on them (R8C, 593,506 rows). Split every PumpSwap figure by coin kind. After a 5 SOL+
   buy, pump.fun coins give −0.026 per 1 SOL trade and direct launches +0.080.
3. **The tape and the repo's PumpSwap decoder drop pools whose base is SOL.** That is half of PumpSwap's SOL-priced
   rows, including the lead's pools (R8C).
4. **Replays must land behind whole transactions.** They must never land between one operator's bundled transactions.
   A first pass on migrations showed +38 SOL a trade that way, against −0.0069 done right (R8C). 98 % of PumpSwap
   5 SOL+ buy rows are a buy and sell-back inside one transaction: use each transaction's net.
5. **pump.fun's PumpSwap pools price on real SOL plus about 17.58 SOL of virtual SOL** (R8E, R8F). A seller can only get
   the real part, and a dead pool holds about 1.3 SOL of it. R8E reads the official kit's error 6063 as "a sale can
   never take more than the real SOL". `amm_sol_out` in `src/snipetech/solana/sell.py` does not cap at that; this is
   not yet checked against the program.
6. **GeckoTerminal candles read low after a sale.** An hour that ends on a sale closes about one fee (1.2 %) under the
   pool's price (R8E, R8F).
7. **`pda_mint_map.json` is not "every social fee address".** 57 % of its addresses are ordinary wallets (R8C).
8. **pump.fun's BOOST buys after a migration are unresolved.** R8X read about 29 fee-free buys in the files as ordinary
   buys; R8E says they are not in the swap rows.
9. **The mayhem agent is missing from the data notes** (SC). BwWK17cb… makes 37 % of fresh-coin swaps, all fee-free.
   Mayhem coins are 59 % of fresh coins, and every rule tested on them loses.
10. **The hourly files overlap** (SC): 646 slots span two files. Order a coin's rows across files, not file by file.
11. **Counting "N trades behind" inside one coin's trades flatters copies** (SC): the next places are often the trigger's
    own bundle, or empty.
12. **"Bigger bids did not buy a better landing" is too strong** (SC): the place is for sale at the crowd's price, and
    OKTech arrives too late to bid for it.
13. **About one migration in ten is an "inflated pool"** (R8B). The launcher buys 500 – 35,000 SOL of its own coin in the
    migration's own slot, and the price then stands 1,000 – 35,000× the opening price for hours. Priced from the opening
    price or the first trade, such pools look like +44 SOL on a 0.2 SOL buy; no outside buyer gets in before that buy.
    They are 48 % of what MIG's default 10-second window buys. Any replay that fills a migration buy at the opening
    price, at the first trade or in the migration's slot is not evidence. (The lab's own MIG entry,
    `analysis/lab.py: mig_entry`, already lands after the migration's slot, so behind that buy.)
14. **The public node's limits are per method** (R8B, from its own response headers): getTransaction 10 per 10 s,
    getBlock 6, getSignaturesForAddress 10, getMultipleAccounts 50, shared by everything on one address; the "40" in the
    briefs is the connection-rate limit.
15. **GeckoTerminal gave one machine 3.5 – 6 calls a minute, not 18** (R8B); with `currency=token` its volume is in SOL.

## Lessons

- Copying the two profitable scalpers (FxPeUc, haqq6q) at OKTech's landing loses −0.005 to −0.011 SOL per 0.2 SOL copy; their edge is first place at 0.0007-0.0015 SOL a round trip.
- The owner's dev-sell theory: 0.84 % of fresh-coin first buys land right after the creator's first sale (1.72 % with the create transaction's buyer as the creator; haqq6q 18 %); as a rule −0.0149 per 0.2 SOL over 21,862 trades; none of 36 wallets that do it is worth copying.
- Following events on pump.fun coins (big buys, migrations, creator sales, fee events, launches, burns) loses about the round-trip cost, −0.006 to −0.03 per 0.2 SOL, at every landing.
- Providing liquidity on pump.fun's PumpSwap pools loses: the LP gets 0.02 % of the 1.25 % fee under 420 SOL market cap; 0 of 11,184 rules pass.
- Holding a migrated coin for 1 hour to 30 days loses at every entry we can get (−0.106 per 0.2 SOL after an hour for every coin bought the minute after its migration, −0.19 after 7 days); waiting only shrinks the loss to the round trip's cost; 1 in 10 migrations is an "inflated pool" that fakes huge gains from the opening price.
- Hourly momentum, reversal, ranking and revival on coins 1-15 days past migration lose (−0.008 to −0.016 per 0.2 SOL on newer days); a 30 %+ hour is followed by −8 to −13 % over 4 h.
- Lead, not yet judged: the first 5 SOL+ buy into a new SOL-base PumpSwap pool (coins launched straight on PumpSwap), buy next block, sell 60 s later: +0.079 per 1 SOL trade over 1,616 events in 26 hours, landing barely matters.
- Split every PumpSwap figure by coin kind, read PumpSwap reserves as before the trade, use each transaction's net, and never land inside a transaction or a bundle.
- The scalpers' edge is the place right behind the trigger, at about 0.0015 SOL a round trip: their best rule makes +0.086 per 1 SOL trade there, +0.010 to +0.013 where they really land, and loses at OKTech's landing; only a fast bot of our own, at 1 SOL a buy, could try it.

## Files

Session scratchpad `dune/tracks/`: `W-Fx/REPORT.md`, `W-haqq/REPORT.md`, `R8A/REPORT.md`, `R8C/REPORT.md` (the lead and
its scripts `r8c_*.py`), `R8E/REPORT.md`, `R8F/REPORT.md`, `R8B/REPORT.md` (and its dataset of migrations, `R8B/data/README.md`),
`R8X/IDEAS.md`, `SC1/`, `SC2/`, their checks
(`SC1-check-data/` and so on) and `SC-SYN/REPORT.md` (the coordinator saved the reports the harness refused); briefs `dune/BRIEF_R8.md`, `BRIEF_SC.md`,
`BRIEF_CL.md`, `BRIEF_LD.md`; the data notes `pfd/README.md`.
