# First social fee claims as a buy signal (2 Dec 2026)

**Question (owner, 2 Dec, about 10:50 UTC):** "nah we need a bot like bro fee claims are genny sometimes", with the example
Jellykit (`As3rxG4S3zAfWiKfxdJmZNP2YERkif94yio9MZ7Jpump`).

**Update, 4 Dec about 02:30 UTC (research run 6, both searches checked): no filter beats buying every claim.**
- **What was searched.** 136,868 skip and keep rules, plus scores, risk filters and stop rules.
  - Each was chosen on April – August and judged on 1 Sep – 2 Dec and on the last 28 days.
  - Each was also judged against 200 searches on shuffled results.
- **The result.** None makes more SOL a day than buying every claim under both coin rules and both seller cases.
- **What OKTech can run today** all loses: a minimum claim size, or GitHub lists. A 0.52 SOL minimum costs 0.17 SOL a day
  since September (model case).
- **The one rule that first passed failed its check.** It skipped a first-time creator with a GitHub account under a
  month old. It failed once the missing creator histories were read from the chain.
- **The coin choice holds.** On fee accounts fed by several coins, the coin that paid the most before the claim (the
  bots' rule) makes +1.62 SOL a day more since September than the last coin that paid. That is the model case with run
  5's corrections; the mixed case is +1.34. Most of it comes from the biggest claims.

See "A filter for the claims that make money".

**Update, 3 Dec about 22:30 UTC (research run 5, checked; a first look at simple filters, checked):**
- **The claims the study missed pay.** There are 646 first claims of 0.4 SOL+ since April. The study had 93 of them
  missing and 15 tied to another coin.
- **claims-10 priced on all of them,** with the checker's corrections, model case, under the coin the claim bots buy:
  - +6.61 SOL a day over 5 Nov – 2 Dec, instead of +1.78;
  - +8.33 instead of +5.25 over 1 Sep – 2 Dec;
  - under the study's coin rule, +4.36 and +6.52.
- **It rests on a few claims.** Over the last four weeks, without the best 5 it makes +1.52 a day (+0.34 under the study's
  coin rule). Without the claims that traded on two venues in the first 20 s it makes +3.73.
- **No simple filter beats buying every claim:** not the claim size, not the venue, not shared fee accounts.
- **On fee accounts fed by several coins, which coin we buy matters.** The bots' coin makes +2.26 SOL a day more over
  1 Sep – 2 Dec. Which coin OKTech buys is not known.
- **Research run 6** is searching the complete list for a filter.

See "The claims the study never priced".

**Update, 3 Dec about 20:50 UTC (research run 4, all checked):** none of the four ideas beats the plan:
- getting in before the claim;
- copying the winners;
- holding longer than 2 minutes;
- trading only when it works.

10 SOL stays the size: on the later months, in the mixed case, 5 / 10 / 15 SOL make +2.65 / +3.40 / +2.92 a day. The one
open question is the 97 first claims the study never priced, which research run 5 is pricing. See "Ways around the race
with the claim bots".

**Update, 3 Dec about 20:15 UTC (research run 4, half checked):**
- **Getting in before the claim** does not beat the plan once checked. The "promising" passed on at 18:55 was wrong.
- **Copying the winners** loses.
- **Trading only when it works** loses. Its check is running.
- **Holding longer** is still running.
- **One claim in six was never priced.** The checker found that the study never priced 97 of 642 first claims of 0.4 SOL+,
  mostly quiet coins and fee accounts fed by several coins. The few it rebuilt made money. Research run 5 prices them all.

See the section "Ways around the race with the claim bots".

**Update, 3 Dec about 19:45 UTC (research run 3, checked):** nothing OKTech can run beats the plan below: no buy size,
exit, filter or rule for one kind of claim. The first seconds after the buy predict the outcome, but selling early on
them loses. A later sale (about 22 s instead of 20 s) is a lead for the live fills, not a finding. See the section "Buy
sizes and exits claim by claim".

**Update, 3 Dec about 13:50 UTC, after both research runs and their checkers: the plan is one OKTech sniper buying 10 SOL
on every coin's first claim of 0.4 SOL or more, as close behind the claim as it can land, sold all at 20 s.** No other
filter, no take-profit, no layers, never above 20 SOL. Landing level with the claim bot it made +1.78 SOL a day in the
last four weeks (+0.76 without its best coin) and +5.25 on September–2 December; ahead of the bot +2.45 and +6.72. The
"expect about 70 %" below was a patch for two model errors, now fixed: dropped. If the sellers answer our size, 10 SOL
makes +0.66 a day at the recent rate. Section "The plan after both research runs".

**Update, 3 Dec about 08:30 UTC (owner: "find most optimal buy amount and sell amount ... per specific token"), with a
correction.** The claim bot almost never buys when someone has bought before it (113 of its 115 buys came first). The
"+10 %" numbers below counted on it buying after our buy. Without that, they are +1.1 SOL a day in the claim's block
and +0.7 first in the next (not +3.2 and +1.6), and the first day after the study lost about 3 to 4 SOL. The most money
per claim comes from sizing like the real bot: 10, 15, 20 and 25 SOL for claims of 0.4–1, 1–3, 3–10 and 10+ SOL, sold
within 20 s. On paper that is about +6 SOL a day (claim's block) and +3 (next block) on September–December, at the 70 %
the model got right against the bot's real fills, but about +2 and +0.4 in November, with 1 losing day in 5 and worst
days of −13 to −16 SOL. Section "The buy amount and the sale for each claim".

**Update, 3 Dec about 08:00 UTC (owner: "find a strategy that makes money everyday with the claims"): no rule makes
money every single day, but selling at +10 % (else at 10 s) instead of always at 10 s makes losing days rare.** Since
September it lost on 5 days of 93 instead of 15 (buying in the claim's block) and 5 instead of 13 (first in the next
block), and made money in all 14 weeks. The days it cannot win are the days with nothing to buy (15 and 25 of 93). It
gives up the rare coin that runs far: 7 % and 16 % less a day since September, about 40 % less in April–August, more in
November and on the first day after the study. OKTech's sniper has the setting. Section "Making money every day".

**Update, 3 Dec morning (owner: "Updates on how profitable it is"): still paying on paper, at a fifth to a quarter of
October's pace; nothing runs live, so nothing was made or lost.** On the first day after the study (2 Dec 08:31 to 3 Dec
07:35 UTC) the rule would have taken 6 claims: +1.7 SOL bought in the claim's own block (4 buys), +3.0 SOL first in the
next block (3 buys), all of it from one trade; landing last in the next block or later, it lost 2.5 to 3.2 SOL. The last
7 days made +1.4 SOL a day at either landing, the last 30 days +0.4 to +1.2; October's weeks made +2 to +9 SOL a day.
New since November: 13 wallets that sell into the claim bot's buys within seconds (5 of the 6 newest claims). Section
"The first day after the study" below.

**GitHub claims (owner, 2 Dec late night): every claim in this study is a GitHub claim.** All 991 social fee accounts
are GitHub accounts, so the rule below is the rule for GitHub claims. Which account claims matters a little: young
accounts with no profile picture give weaker trades (+13 % against +24 % on test, first in the next block) and a smaller
crowd, but they still pay, and every GitHub filter tried makes less SOL a day than the claim size alone. Famous
developers (1,000+ followers or a 1,000-star project) did not do better (+22 % a trade against +28 %). The rule stays.
Section "Does it matter which GitHub account claims?" below.

**Answer, updated 2 Dec night: the size of the claim picks the best ones.** First claims of 0.4 SOL or more draw a crowd;
smaller ones do not (+3 % to +6 % a trade, barely above break-even). Bought first in the next block, sold 10 s later, the
claims of 0.4 SOL or more made +24 % a trade from September to December, and claims of 3 SOL or more +36 %. Bought bigger on
bigger claims (1, 2, 5 or 10 SOL), that is about +1.9 SOL a day on the September-December average, +3.4 SOL in the claim's
own block. November was a weak month (+0.3 and +1.2 SOL a day). Repeat claims and the claim bots' other trades add nothing.
Section "Making the most of it" below.

**Answer, updated 2 Dec evening: being first after the claim and selling within seconds pays; buying later, or holding for
minutes, loses.** On all 787 first claims since April (Dune, every trade in chain order), a buy that lands in the claim's
own block, or first in the next block, sold 5 s later, made +15 % to +24 % a trade from September to December (median +3 %
to +7 %, 95 % lower bound +12 % to +19 %), and every month since May was positive. One bot (`8GRAFGxf…`) already does
exactly this at about 20 SOL a claim: +354 SOL from September to December before its fees. One trade behind it loses.
Where our own buy would land is not known; a 0.1 SOL OKTech test settles it (section "Get there first" below). The
first answer, kept below, stands for the bot it described: one that buys a block or more after the first reaction.

**First answer (2 Dec, midday): they are genuine sometimes, but a bot that buys them loses money. Of the 48 accounts whose first claim fell in
the 14 days to 2 Dec, an hour after the claim only 10 were up, and the median was −10 % after a 3 % round-trip cost.
Reading the exact trades for 33 of them, a bot buying in the first block after the claim made a median −3 % at 5
minutes and −8 % at an hour, with 2 of 25 up after the hour. Jellykit was the best of the 48 (+494 % an hour after its
first fee event). The usual first claim comes after the coin has already run up (median +32 % in the hour before) and
fades after it. OKTech's ClaimSniper with "First Claim Only" (`oktech-playbook.md` § 2e) stays unrun: its condition for a
live test, a positive lower bound over 30 or more unseen claims, is not met.**

Read from the public Solana RPC and GeckoTerminal on 2 Dec 2026, 10:50 to 14:30 UTC. The server and its tape are gone.

## The example: Jellykit

- Launched from Axiom about a tweet. At 07:05:03 UTC on 2 Dec one transaction created a social fee address
  (`AFpjjoG5…`), a fee-sharing config (`9wDkHC…`) and set it to send 100 % of the coin's creator fees to that address.
- It left the curve for PumpSwap at 07:46 at about $33k of market cap.
- From 08:30, a new wallet (`9z3Hezdw…`, first seen at 08:30:26) pays the fees out and claims them every 7 to 20
  minutes, each claim co-signed by pump.fun's social claim authority (`2sMrGNK8i36YRkF5WWCwnaUYuwDJhHe1g2xA8aPvhkjM`): 13
  to 23 SOL a claim, about 206 SOL by 10:48.
- The price ran from about $48k at the first payout to a $1.1M peak at 10:41 and about $1.35M at 11:35.

## How it was measured

1. Every transaction co-signed by the social claim authority in the 14 days from 18 Nov 11:06 UTC: 1,091; decoded with
   the `pump_fees` IDL (`claim_social_fee_pda` and `_v2`: the recipient, the social fee address, `user_id`, `platform`,
   and the SOL that left the address). 139 social fee addresses claimed in the window.
2. For each address, its first claim and the coin whose `distribute_creator_fees` paid into it just before. Addresses
   created before the window were resolved from their own history, but their first claims are left out of the result:
   they were found because they still claim today, so they are the coins that lasted (they did even worse: median −20 %
   an hour after). The fair set: the 48 addresses whose first claim falls inside the 14 days, all at $2k to $64k of
   market cap.
3. Minute candles from GeckoTerminal for every coin; entry at the open of the first full minute after the claim (a
   median 52 s after it); exits at 1, 5, 15 and 60 minutes; 3 % charged for the round trip.
4. The exact trades from the coin's own signatures for the 33 coins quiet enough to page back to the claim (15 busier
   ones, Jellykit among them, were skipped): entry at the first trade in a block after the claim, or 2 s or 5 s after.

## Results

Minute candles, 48 first claims, 3 % cost:

| sold after | median | mean | mean without the best 3 | winners | 95 % lower bound of the mean |
|---|---|---|---|---|---|
| 1 min | −3.5 % | −0.5 % | −5.7 % | 14 of 48 | −6.8 % |
| 5 min | −3.5 % | +0.4 % | −6.5 % | 17 of 48 | −8.3 % |
| 15 min | −8.1 % | −17.0 % | −21.0 % | 10 of 48 | −24.7 % |
| 60 min | −9.9 % | −11.5 % | −26.3 % | 10 of 48 | −28.8 % |

Exact trades, a bot in the first block after the claim, 3 % cost:

| sold after | n | median | mean | winners | 95 % lower bound |
|---|---|---|---|---|---|
| 60 s | 30 | −3.0 % | −5.5 % | 7 | −14.1 % |
| 5 min | 27 | −3.0 % | −1.6 % | 6 | −14.6 % |
| 15 min | 27 | −19.0 % | −20.5 % | 2 | −31.6 % |
| 60 min | 25 | −8.1 % | −20.2 % | 2 | −32.5 % |

Buying 2 s or 5 s after the claim gives the same picture. Many of these coins barely trade after a small claim, so a
median of exactly −3 % is the cost alone.

- **Claim size does not help:** claims of 0.5 SOL or more (27): median −17 % an hour after; under 0.5 SOL (21): −4 %.
- **Take-profit and stop-loss exits do not help:** seven pairs from +10 %/−10 % to +100 %/−30 %, all within an hour:
  means −2.7 % to −7.4 %.
- **The minute candles' "+26 % jump" inside the claim minute is mostly before the claim.** From the last trade before
  the claim to the first trade in a later block, the median move is +0.1 % (7 coins with both).
- **The 15 busy coins** (minute candles only, before costs): Jellykit +494 %, GMazirEF +77 %, 22xfCgu2 +62 %, 2SiBzEAT
  +41 %; the other 11 between −3 % and −92 %. A lottery: the mean is positive only with Jellykit in it.

## Looking for a formula (owner, 2 Dec: "there must be a formula to only snipe the coins worth")

On the same 48, with only what is known at the claim, winners (10, up after an hour) against losers: claim size
(median 0.66 against 0.93 SOL), market cap ($6.9k against $7.7k), coin age, whether it had left the curve (3 of 10
against 15 of 38) and the X account's id length (an age proxy; 9 digits both) do not separate them; every claim was on
platform 2 (X). Only the trading in the 10 minutes before the claim differs (median $6,500 against $400), but it also
picks the worst losers: coins with $5k or more in those 10 minutes (17) were a median −54 % an hour after, and their
mean is positive only with Jellykit in it (−28 % without it). Activity predicts a big move, not its direction. A real
search needs months of claims (much faster with a Helius key), the X accounts' follower counts (a TwitterAPI.io key),
and a rule chosen on older claims and tested on newer ones it has not seen. Asked the owner on 2 Dec; not started.

## The whole history on Dune (2 Dec, afternoon)

The owner opened a Dune trial (key kept in a private scratchpad file, never in the repo). `solana.instruction_calls` of the
fee program with the two claim discriminators (`claim_social_fee_pda` `e115fb85a11ec7e2`, `_v2` `114df0863abc3595`) from
25 Jan 2026: 175,529 claims by 1,548 social fee addresses, the first on 30 Jan (29 credits). Coins from
`pumpdotfun_solana.pump_evt_distributecreatorfeesevent` (shareholders unnested; the last payout into the address before
its first claim): 991 first claims from April on, when that table starts. Prices from `pumpdotfun_solana.trades` and
`pumpswap_solana.trades` within 65 minutes of each claim, in batches of 60 (about 210 credits). 787 had trades on both
sides of the claim. Entry: the first trade in a block after the claim; 3 % charged a round trip.

The rules were written down before the results were read: train on first claims before 1 Sep, test on 1 Sep onward.

| | train (Apr-Aug), n 427 | test (Sep-Dec), n 360 |
|---|---|---|
| sold after 60 s: mean / median / winners | +25.7 % / +0.3 % / 50 % | +2.1 % / −3.0 % / 41 % |
| 15 min | +48.1 % / −15.1 % / 41 % | −3.6 % / −27.2 % / 28 % |
| 60 min | +90.4 % / −35.4 % / 27 % | −29.4 % / −41.1 % / 16 % |

By month, an hour after the claim: May +23 % mean, June +2 %, July −11 %, August +226 % (12 coins above +300 %, 6 above
+1,000 %, the best +12,140 %), September −38 %, October −25 %, November −33 %. The money was a run of huge winners in
spring and above all August; since September there are almost none (two in October, Jellykit in December).

Of the 24 rules, the best on train at each exit were mostly the "all claims" pattern again and failed on test. One held
up a little: **the coin's price fell in the hour before the claim, sold 15 minutes after** (train n 56, mean +164 %;
test n 40, mean +28.6 %, median −3.0 %, 40 % winners, 95 % lower bound +0.3 %). By month its mean was positive in May to
October and +3.6 % in November (1 of 6 up). About 10 to 20 claims a month qualify, a few hundred dollars a month at 0.2 to
1 SOL a buy if it holds; it is chosen from 96 rule-and-exit pairs, so it needs a forward paper test before any money.

## The claimers are GitHub accounts; account age and coin age (2 Dec, later)

The claim instruction carries `user_id` and `platform`. All 991 first claims are platform 2, and every id is a plain
number from 3,908 to 363,352,630 (median 173,837,546), with none of X's 19-digit ids for accounts made since 2013: the
claimers are GitHub accounts (GitHub numbers accounts in order), people a coin was launched for. pump.fun's fee sharing
started on 9 Jan 2026; the first social claim on chain is 30 Jan. The session cannot read GitHub's user API (it is
bound to this repository), so followers and stars were not read. (Later that night a way round was found: GitHub's
pictures, its search, and matching by account number. Section "Does it matter which GitHub account claims?")

Account age from the id (rules written before reading, same split): in April to August the older accounts did far
better (under 1e7, about before 2015: 15 min mean +179 %, median −1 %; 2e8 and up, the newest: 15 min mean +2 %, 60 min
mean −17 %). From September every age loses at 15 and 60 minutes. Coin age at the first claim: same picture, every
bucket negative on test at 60 minutes. The dip rule within each age group (test): accounts under 1e8, n 14, 15 min mean
+3.8 %, median +9.3 %; accounts 1e8 and up, n 26, 15 min mean +41.9 %, median −3.4 %, lower bound +0.4 %. Too few to
trust; the forward check in two to four weeks decides.

## What happens in the first seconds after the claim (owner: "you just have to find out exactly how to identify them")

Ten rules, written down before the results were read: enter 10, 30 or 60 s after the first claim only if, in those
seconds, a wallet from the owner's Axiom list (2,630) bought (one or two of them), 10 or 25 wallets bought, net buying
reached $1k or $5k, the price was already up 20 % or more (or not up at all), or the dip rule held together with 10
buyers or a listed wallet; exits 5, 15 and 60 minutes after the entry; 3 % a round trip; train April to August, test
September onward. All 787 first claims, from the first 120 s of trades after each (about 160 credits).

**None kept a positive lower bound on both train and test.** On test, a listed wallet buying in the first 10 to 60 s
was worse than buying everything (mean −10.6 % against −4.9 % at a 60 s entry and a 5 minute exit); 10 or more buyers
−5.5 %; $1k of net buying −11.0 %; a 20 % jump already −6.6 % to −14 % (+0.5 % at the 60 s entry and 5 minute exit,
median −15 %, after it had looked good on half the data); the dip rule with buyers or a listed wallet about zero on 25 to
29 trades. The winners since September are not told apart by anything seen before the claim or in the first minute
after it.

## Get there first and sell into the crowd (owner, 2 Dec evening)

The owner: "Nah the way we win is get there first and sell when the crowd buys". **Right: that is where the money in
first claims is, and one bot already takes it.** The claim moves no price; the crowd buys in the seconds after it.

**How it was measured.** Every pump.fun and PumpSwap trade from the first claim's own block to 120 s after it, in chain
order (block, then place in the block), for the 787 first claims above (164 Dune credits); the claim's own place in its
block from the claim list. Prices are the spot after each trade (on a constant-product pool a trade's average price is
the geometric mean of the spot before and after it; chained from the last trade before the claim). Our own buy is
simulated on the pool (the curve's or PumpSwap's constant product, chosen by price), 3 % charged for the round trip's
fees and tips. Train April to August, test September onward. One coin left out (a trade at 3,400 times the claim price).

**What happens at the claim** (test, 360 first claims, 3.9 a day):

- The claim moves nothing: from the block before to just after the claim, median 0.0 %. A trade in the claim's own
  block before it: 21 of 360. So the price just before the claim is the price the first buyer after it pays.
- The first trade after the claim: in the claim's own block in 99, the next block in 57, 2 to 5 blocks later in 41, 6 or
  more blocks later in 150, none within 120 s in 13. 84 % of these first trades are buys, a median 1.55 SOL.

**The bot that does it: `8GRAFGxfEWsqFpwe6yWDVeZ5hZWgPnZ4w4ew9DVD7Hf4`** (not on the owner's Axiom list).

- September to December: it bought in 73 of the 360 first claims, a median 19.8 SOL in one buy; the first buyer after
  the claim in 71 of them; in the claim's own block in 55 (a median 85 transactions after the claim, at least 4), the
  next block in 18.
- It sold everything within 120 s every time, its first sale a median 3 s after the claim: 1,302 SOL in, 1,656 SOL back,
  +354 SOL in 92 days before its fees (about 37 SOL at 1.25 % a side) and its tips. April to August: 42 claims, 744 SOL
  in, 1,200 back.
- A few others do the same on a smaller scale (Sep-Dec: `5SSQ6xxU…` 10 claims, 105 SOL in, 132 back; `Aq3hx2wx…` 16, 110
  in, 118 back).
- Right behind it is the worst place: one trade behind it, sold 3, 5 or 10 s later, mean −2.7 %, −2.3 % and −7.4 %
  (median −8.6 %, −1.3 % and −9.6 %; test). Where it bought, a buyer ahead of it made a median +50 % at 3 to 5 s.

**For us, by where our buy lands** (test; 1 SOL a buy, sold 5 s after it lands, the buy refused when the price is
already 5 % above the claim price, which keeps us out from behind the 20 SOL bot):

| our buy lands | buys | mean | median | mean without the best 10 | 95 % lower bound | SOL a day at 1 / 3 / 10 SOL a buy |
|---|---|---|---|---|---|---|
| in the claim's block, within 50 transactions of it | 328 | +23.5 % | +6.6 % | +16.7 % | +18.9 % | +0.84 / +2.30 / +5.88 |
| in the claim's block, 150 transactions after it | 299 | +17.9 % | +4.3 % | +12.0 % | +13.8 % | +0.58 / +1.59 / +4.01 |
| first in the next block | 280 | +15.5 % | +3.0 % | +10.0 % | +11.8 % | +0.47 / +1.29 / +3.24 |
| last in the next block | 241 | +9.8 % | −0.3 % | +4.8 % | +6.4 % | +0.26 / +0.69 / +1.66 |
| last in the block 3 blocks later | 216 | +7.0 % | −2.7 % | +2.5 % | +3.8 % | +0.17 / +0.44 / +0.98 |

Train (April to August, 2.8 a day) has the same order: +30.8 %, +23.0 %, +14.1 %, +6.3 % and +4.8 % a trade. By month, a
buy in the claim's block within 50 transactions (mean / median): May +14 % / −1 %, June +25 % / +6 %, July +21 % / +13 %,
August +50 % / +26 %, September +28 % / 0 %, October +20 % / +9 %, November +24 % / +13 %, December (5) +20 % / +14 %. Selling
3 s or 10 s after landing gives the same picture as 5 s; holding a minute or more is the losing trade of the sections above.

**What it takes.** A buy in the claim's block or first in the next means seeing the claim while its block is being made
(the leader's shreds; an ordinary feed sees a transaction after its block) and sending straight to that leader. The bot
above reacts within about 85 transactions, a fraction of a second. Blocks lasted about 0.4 s until August, 0.29 s in
September and 0.215 s since October (from these trades), so "the next block" is now a fifth of a second.

**What it means.**

- The money is real and it is first come, first served: the first buyer after the claim takes it, three or more trades
  later there is little left (median −3 % on test).
- OKTech's copies land in the leader's own block (20 of 24 since 7 Nov); where its ClaimSniper lands after a claim is
  not known. A small test answers it (playbook § 2e): First Claim Only, 0.1 SOL a buy, 5 % slippage, a 5 s sell-all
  timer, about 10 claims (three days), stopped at 2 SOL lost a day. It waits for the owner's yes.
- If it lands first in the next block or in the claim's block, 3 SOL a buy makes about +1.3 to +2.3 SOL a day on these
  numbers (about $90 to $165 at $72 a SOL on 2 Dec); 10 SOL, +3.2 to +5.9 SOL a day ($230 to $420), if the pools absorb it.
  Not $3k a day: there are about 4 first claims a day.

**Limits of this section.** The pool math is approximate (a PumpSwap coin that fell below the graduation price is
treated as on the curve, which understates our impact there). Our buy is assumed to change nobody's behaviour; a 20 SOL
bot that finds us ahead may stop or bid harder. 3 % for fees and tips is an assumption (pump.fun's creator fee is tiered
by market cap; at 0.1 SOL a buy, tips alone are 1 to 3 %). "Sold 5 s after landing" is the spot at that moment; a sale that
lands later gets another price. **Correction:** in chat, before these numbers, the price just before the claim was
called reachable only by seeing the claim coming; the claim moves no price, so it is what the first buyer after it pays.
Scripts and data: the session's scratchpad `dune/` (`order.py`, `order_analyze2.py`, `order_wallets.py`,
`order_landing2.py`).

## Making the most of it: which claims, how long, how big (owner, 2 Dec night)

The owner: "Ok now find a way to make as much as we possibly can keep looking for ways to filter the best ones".
**Answer: buy only first claims of 0.4 SOL or more, sell 10 s after landing instead of 5, and buy bigger on bigger
claims.** Where our buy probably lands (first in the next block), that takes the September to December average from
+0.47 SOL a day (every claim, 1 SOL, 5 s) to about +1.9 SOL a day; in the claim's own block, from +0.84 to about +3.4.
There are no more events to add: repeat claims lose, and the claim bots' other trades stopped paying in October.

Same data and method as the section above (787 first claims in chain order, our buy simulated on the pool, 3 % round
trip, train April to August, test September to 2 December). Cut points were fixed on train and read once on test.

**1. The filter: how much SOL the claim takes.** The claim transaction pays the coin's fees into the claim address and
claims them in one go (of the 466 first claims that paid out in their own block, 465 did it in the claim's own
transaction; checked on Dune), so the amount is known the moment the claim is seen. OKTech's ClaimSniper has a minimum
for it (`claimMinSol`). By the SOL claimed (a buy first in the next block, or in the claim's block within 50
transactions; 1 SOL, sold 5 s after landing, refused 5 % above the claim price):

| SOL claimed | claims a day (test) | SOL bought by others in the 5 s after (test, mean) | next block, train / test | claim's block, train / test |
|---|---|---|---|---|
| under 0.4 | 1.07 | 1.8 | +2.5 % / +6.3 % | +2.2 % / +6.5 % |
| 0.4 to 1 | 0.85 | 9.1 | +14.5 % / +13.3 % | +19.2 % / +16.7 % |
| 1 to 1.55 | 0.40 | 11.1 | +34.9 % / +15.6 % | +27.3 % / +23.2 % |
| 1.55 to 3 | 0.48 | 12.5 | +15.9 % / +18.0 % | +39.0 % / +20.1 % |
| 3 to 10 | 0.58 | 22.9 | +67.6 % / +33.0 % | +79.8 % / +41.8 % |
| 10 or more | 0.54 | 51.6 | +28.6 % / +31.7 % | +96.4 % / +60.8 % |

- It holds inside every third of market cap and every third of trading in the 10 minutes before, in both periods
  (sold 10 s after landing, claims of 1.55 SOL or more: +25 % to +43 % on test in each market-cap third; claims under
  0.4 SOL: +1 % to +6 %).
  Claims of 1.55 SOL or more were positive in every month from May (claim's block, mean +34 % to +98 %).
- Nothing else picks better once the claim's size is known. Tried with cut points fixed on train: market cap, trades,
  traders and USD in the 10 minutes and the hour before, the run-up, the coin's age, the GitHub account's age (its id),
  the hour of day, a shared fee, curve or PumpSwap. Older coins (2 hours or more) did better inside the big claims on
  test (+35 % against +24 %), not on train; the GitHub account's age added nothing. (Looked at again the same night,
  with the account's picture too: young accounts with no picture are weaker a trade, but leaving them out loses SOL;
  section "Does it matter which GitHub account claims?".)
- The bots that make money here already filter this way. Of their first-claim trades, 83 % (`8GRAFGxf…`), 100 %
  (`3nG9zBc6…`, `92cwTJoG…`), 89 % (`5SSQ6xxU…`) were on claims of 1 SOL or more, against 48 % of all first claims, and
  none of `8GRAFGxf…`'s were under 0.4 SOL. Its own return (SOL back over SOL in, before fees) rises with the claim: +12 %
  (0.4 to 1 SOL, 20 coins), +28 % (1 to 3, 34), +30 % (3 to 10, 35), +71 % (10 or more, 27). Picking big claims is not
  enough on its own: two bots that did (`3GtCCotc…`, `AzFHHnVp…`) lost 95 % and 66 % of what they put in (how they traded
  was not examined).

**2. The exit: one sale 10 s after landing.** Claims of 0.4 SOL or more, 1 SOL, refused 20 % above the claim price; mean
a trade, train / test:

| exit | claim's block | first in the next block | last in the next block |
|---|---|---|---|
| sold 5 s after landing | +45.4 % / +29.9 % | +20.7 % / +19.9 % | +10.5 % / +11.9 % |
| sold 10 s after landing | +56.4 % / +30.9 % | +28.4 % / +23.7 % | +19.1 % / +17.8 % |
| a third at 3, 8 and 20 s | +50.0 % / +27.8 % | +26.5 % / +19.4 % | +16.5 % / +13.1 % |
| ten equal sales over 21 s (the 20 SOL bot's way) | +51.3 % / +28.1 % | +26.2 % / +19.8 % | +16.6 % / +13.5 % |
| sold when 15 % below the peak since the buy, at most 30 s | +49.7 % / +32.7 % | +29.7 % / +24.1 % | +19.4 % / +17.4 % |
| sold after the first sale of 3 SOL or more, at most 30 s | +51.9 % / +29.6 % | +30.1 % / +21.1 % | +23.3 % / +15.2 % |

Each extra sale is charged 0.2 % more. Selling 2 s after landing is too early everywhere; 20 to 60 s did better on train
(August's long runs) and worse on test. 10 s is the best or close to it in both periods, and it is one OKTech setting
(the sell-all timer).

**3. The price limit (slippage).** From 5 % to 50 % above the claim price the SOL a day barely moves (claims of 1.55 SOL
or more, first in the next block, 1 SOL, sold 5 s after landing, test: +0.27, +0.28, +0.28, +0.29 and +0.28 SOL a day at
5, 10, 20, 35 and 50 %).
A wider limit buys more claims at a lower average. 20 % is used below.

**4. The size.** Our own buy moves the pool (simulated), so the percentage falls with size, but the SOL made a trade
keeps rising to 20 SOL in every claim band (test, first in the next block, per trade: claims of 0.4 to 1 SOL, +0.13 SOL
at 1 SOL a buy, +0.57 at 5, +0.94 at 10; claims of 3 to 10 SOL, +0.33, +1.41 and +2.38). Past a few SOL this is too kind:
the median pool at a claim of 0.4 SOL or more holds about 62 SOL on its SOL side (half of them between 45 and 84), so a
10 SOL buy lifts the price about 35 % (1 SOL, 3 %; 5 SOL, 17 %), and the bots behind us,
with their own price limits, would buy less than they did; the simulation assumes they buy as before. So the size goes
with the claim: 1 SOL on a claim of 0.4 to 1 SOL, 2 on 1 to 3, 5 on 3 to 10, 10 on 10 or more, each step confirmed live
before the next.

**5. The money a day.** The rule: first claims of 0.4 SOL or more, buy refused 20 % above the claim price, sold 10 s
after landing. Test (September to 2 December, 92 days):

| our buy lands | buys | mean | median | mean without the best 10 | 95 % lower bound | SOL a day, 1 SOL a buy | SOL a day, 1/2/5/10 SOL by claim | the same, November alone |
|---|---|---|---|---|---|---|---|---|
| in the claim's block, within 50 transactions | 238 | +30.9 % | +18.0 % | +23.2 % | +25.5 % | +0.80 | +3.42 | +1.17 |
| first in the next block | 196 | +23.7 % | +12.3 % | +17.4 % | +19.2 % | +0.50 | +1.91 | +0.32 |
| last in the next block | 170 | +17.8 % | +9.4 % | +11.6 % | +13.4 % | +0.33 | +1.15 | +0.24 |
| last in the block 3 blocks later | 161 | +14.0 % | +6.9 % | +8.2 % | +10.0 % | +0.24 | +0.92 | +0.24 |

Train (April to August) in the same order: +56.4 %, +28.4 %, +19.1 % and +14.1 % a trade; +4.10, +1.06, +0.53 and +0.42
SOL a day sized by claim. At $72 a SOL (2 Dec): first in the next block, about $140 a day on the September-December
average and about $25 in November; in the claim's own block, about $245 and $85. The worst test day at these sizes:
−2.9 SOL (−3.9 if the buy lands last in the next block).

**6. November was weak.** First claims fell from 176 in October to 57 in November; those of 0.4 SOL or more from 4.5 a
day to 1.6. The return a trade fell too: first in the next block, +10.7 % (31 buys) against +20 % to +39 % in the other
months; in the claim's block +19.6 %. The crowd itself did not shrink (a median 20.7 SOL bought in the 5 s after a claim,
against 7 to 24 SOL before). December's first two days: 7 first claims, 5 of 0.4 SOL or more. The number of claims, not
the method, sets the money: in a month like October the rule makes about 4 to 6 SOL a day (+4.33 first in the next
block, +5.59 in the claim's block), in a month like November about 0.3 to 1.2.

**7. No more events.**

- Repeat claims (the same account claiming again). A sample of 2,442 (every second and third claim, 250 of each later
  band; 2,129 transactions, as some carry two claims) pulled in chain order the same way (245 Dune credits). As a group
  −1.5 % a trade first in the next block (test). Half to two thirds of them draw no buy at all in the 5 s after. A claim
  10 minutes or more after the account's previous one loses about the round trip's cost (−1 % to −3 %); claims within a
  minute of the previous one belong to the first claim's moment. Even the busiest coins' repeat claims only break even
  (−0.4 %, 50 buys).
- The claim bots' other trades, counted in SOL-priced trades only: on coins with no claim near their buy, `3nG9zBc6…`
  made +3,351 SOL on 1,814 coins, `Hsu75uJh…` +1,851, `5SSQ6xxU…` +1,184, `92cwTJoG…` +781, `Aq3hx2wx…` +395, most
  positions closed within a minute. All of it faded: `3nG9zBc6…` +897 SOL in May, +17 in November; `Hsu75uJh…`
  +701 in August, −52 in November; `92cwTJoG…` −372 in November. Not worth finding out what triggered them.
  `8GRAFGxf…`'s first-claim trades did not fade: +150 SOL in September, +363 in October, +160 in November (26 claims).

**8. What it takes in OKTech.** ClaimSniper with "First Claim Only", `claimMinSol` 0.4, 20 % slippage, a 10 s sell-all
timer. OKTech takes one size a sniper; a second sniper with `claimMinSol` 3 would add the bigger buy on the big claims
(whether two snipers both fire on one claim is to be checked). The 0.1 SOL landing test (playbook § 2e) is re-set to
these settings.

**The honest ceiling.** At the landing we probably get (in the next block), sized 1 to 10 SOL by the claim, the rule
makes about 1 to 2 SOL a day on the September-December average, 3 to 4 in a month like October and 0.2 to 0.3 in a
month like November. In the claim's own block, which takes seeing the claim while its block is made (the 20 SOL bot's
setup): about 3.4 a day on average, 5.6 in October, 1.2 in November. The number of claims
(1.6 to 4.5 a day that qualify) and the crowd each one draws (10 to 50 SOL) set the ceiling: tens to a few hundred
dollars a day, not thousands.

**Limits of this section.** The 0.4 and 1.55 SOL cut points are the train thirds; the 10 s hold and the 20 % limit were
picked looking at both periods (each is the best or near it in both); the size steps are a judgment from the pool's
depth, not fitted. Our buy changes nobody's behaviour in the simulation. November rests on 47 claims. The repeat-claim
coin is the last one paid into the address before the claim (most addresses have one coin). Scripts: the scratchpad's
`dune/` (`rep_analyze.py`, `rep_filters.py`, `rep_gap.py`, `fc_features.py`, `fc_claimsol.py`, `fc_size_exit.py`,
`fc_portfolio.py`, `fc_final.py`, `fc_verify.py`, `dist_sametx.py`, `bots_analyze_sol.py`, `bots_other.py`,
`bot_vs_claimsize.py`). Dune credits for this section: about 245; about 940 of the trial's 2,500 used in all.

**Correction.** Playbook § 2e said "claims of 0.5 SOL or more did worse". That was a buy a block or more after the claim
held for an hour (the first section); for a buy in the first seconds sold seconds later, bigger claims are much better.

## Does it matter which GitHub account claims? (owner, 2 Dec late night: "Also GitHub claims are important")

**Answer: every claim in this study is a GitHub claim, so the rule above is already a rule for GitHub claims.** Who the
account is matters a little: young accounts with no profile picture give weaker trades and draw a smaller crowd, in both
periods and at every claim size. But those trades still make money on average, so leaving them out lowers the SOL a day.
Famous developers did not do better. The rule stays as it is: the claim's size decides.

**What can be read about a GitHub account from this session.** GitHub's user pages and user API are closed to it. Four
things are open:

1. The account's picture (`avatars.githubusercontent.com/u/<id>`). GitHub's default for an account with no picture is a
   two-colour block pattern. 86 of the 545 first claims of 0.4 SOL or more (16 %) come from accounts showing it today.
2. When the account was made. GitHub numbers accounts in order, and its search lists the accounts made on any given day
   with their numbers. 27 anchor days from 2010 to 25 Nov 2026 turn a number into a date; in 2026 GitHub hands out 6 to
   15 million numbers a month. 181 of the 545 (33 %) were under a year old at their claim; 104 (19 %) under 30 days.
3. How many coins had paid fees to the account before its claim (from the chain): one coin for 480 of the 545.
4. The username, by matching. The coin's name and ticker (read from the chain) were checked against GitHub search, and a
   username was accepted only when GitHub's number for it equals the fee account's number. Two passes: usernames equal to
   the coin's name or ticker (44 of all 786 matched), then repositories named like the coin (123 more, searched for the
   claims of 0.4 SOL or more only); 152 of those 545 claims have a username in all. For the matched accounts, follower
   counts and their best repository's stars were read.

**Results** (first claims of 0.4 SOL or more, sold 10 s after landing, 20 % cap, 1 SOL; mean a trade, buys in brackets;
crowd = median SOL others bought; train April to August, test September to 2 December):

| account | train, claim block | train, next block first | test, claim block | test, next block first | crowd (test) |
|---|---|---|---|---|---|
| has its own picture | +61 % (227) | +33 % (144) | +33 % (199) | +25 % (164) | 12.3 |
| GitHub's default pattern, no picture | +32 % (44) | +6 % (29) | +20 % (39) | +18 % (32) | 10.3 |
| made under 30 days before the claim | +27 % (51) | +16 % (36) | +16 % (47) | +17 % (43) | 9.7 |
| 30 days to a year | +67 % (34) | +21 % (25) | +35 % (38) | +23 % (29) | 11.2 |
| 1 to 5 years | +67 % (78) | +33 % (46) | +39 % (63) | +32 % (55) | 13.5 |
| over 5 years | +60 % (108) | +35 % (66) | +31 % (90) | +22 % (69) | 14.4 |
| made 0 to 7 days before the coin | +27 % (43) | +14 % (30) | +18 % (30) | +19 % (26) | 10.6 |
| throwaway-looking: no picture and under a year old | +19 % (30) | −5 % (23) | +14 % (12) | +13 % (10) | 9.3 |
| all the others | +61 % (241) | +34 % (150) | +32 % (226) | +24 % (186) | 12.3 |
| username is the coin's own name or ticker | +67 % (10) | +12 % (7) | +16 % (12) | +17 % (10) | 6.0 |

The same order holds inside each claim size (next block first, both periods together): accounts with no picture −1 %
against +23 % (claims of 0.4 to 1 SOL), +10 % against +21 % (1 to 3 SOL), +30 % against +44 % (3 SOL or more); accounts
under a year old +13 % against +22 %, +15 % against +22 %, +31 % against +47 %. Accounts paid by two or more coins before
their claim (65 of the 545) show no steady difference once the claim size is known: +44 % against +41 % (3 SOL or
more), +30 % against +17 % (1 to 3 SOL, 16 buys), +1 % against +20 % (0.4 to 1 SOL, 7 buys). Accounts whose username is
the coin's own name (25 claims, 15 of them under a year old: most look like the coin's own team) have a median near zero
(+1 % on test against +14 %), too few to say more.

**Famous developers did not do better.** For the 152 matched accounts, followers and the best repository's stars were
counted in steps of 10, 100, 1,000 and 10,000. First in the next block, both periods together: accounts with 1,000 or
more followers or a repository of 1,000 or more stars made +22 % a trade (24 buys; train +32 %, test +11 %), the
accounts that could not be matched +28 % (272 buys), and the famous ones drew no bigger crowd (median 10 SOL against
13). Accounts with a repository of 100 stars or more did better than matched accounts with only small ones, in both
periods (+36 % and +29 % against +12 % and +17 %), but no better than the unmatched. Buying double on the famous
accounts adds 0.02 to 0.24 SOL a day (next block, claim block), inside the noise of 24 to 36 buys.

**What it is worth in SOL.** Claim-size schedule (1, 2, 5 or 10 SOL by the claim), SOL a day:

| rule | claim block: train | test | November | next block first: train | test | November |
|---|---|---|---|---|---|---|
| as pushed (claim size only) | +4.10 | +3.42 | +1.17 | +1.06 | +1.91 | +0.32 |
| skip throwaway-looking accounts | +3.79 | +3.36 | +1.21 | +1.04 | +1.87 | +0.37 |
| throwaway-looking at 1 SOL only | +3.82 | +3.38 | +1.20 | +1.03 | +1.88 | +0.36 |
| skip accounts under 30 days old | +3.79 | +3.22 | +1.08 | +0.89 | +1.71 | +0.22 |
| skip accounts with no picture | +3.57 | +3.10 | +1.00 | +0.97 | +1.67 | +0.29 |

Every GitHub filter makes less than the claim size alone, in both periods. The weak accounts are weak, not losing: at
claim sizes where the schedule buys big, their trades still pay. Only the throwaway-looking rules gain, and only in
November, by 0.03 to 0.05 SOL a day.
OKTech's "by GitHub user" narrowing is not needed: "Snipe Everything" with "First Claim Only" and `claimMinSol` 0.4 is
the rule.

**Limits of this section.** The picture, the followers and the stars are today's, not the ones at the claim. The cut
"no picture and under a year" was chosen after looking at both periods; the conclusion (keep those claims) does not rest
on it, since every cut tried loses SOL. Matched usernames are not a random sample: they are the accounts named like their
coin or owning a repository named like it. Scripts and data: the scratchpad's `gh/` (`avatar_fetch.py`, `meta_rpc.py`,
`gh_batch.py`, `gh_fuzzy_par.py`, `gh_fame.py`, `gh_analyze.py`, `gh_money.py`, `gh_named.py`, `gh_ncoins.py`,
`gh_fame_analyze.py`; the number-to-date anchors in `id_anchors.json`). No Dune credits.

**Re-run with the corrected model (3 Dec, 16:10 UTC; owner: "did you also measure github claims").** The plan we would
size up to: 10 SOL on every first claim of 0.4 SOL+, sold at 20 s, world C, 20 % cap, landing 50 transactions after
the claim. It uses research run 2's corrected model, which first reproduces its headline: +5.25 SOL a day on test. SOL a
claim (claims):

| account | train | test | last 28 days | skipping them, SOL a day: train / test / last 28 days |
|---|---|---|---|---|
| has its own picture | +5.07 (228) | +2.24 (199) | +1.52 (31) | −7.56 / −4.79 / −1.69 |
| no picture (GitHub's default) | +3.71 (44) | +1.12 (39) | +0.66 (4) | −1.07 / −0.47 / −0.09 |
| made under 30 days before the claim | +1.69 (51) | +0.89 (47) | −0.22 (4) | −0.56 / −0.45 / +0.03 |
| no picture and under a year old | +1.69 (30) | +0.22 (12) | (2) | −0.33 / −0.03 / +0.27 |
| famous (1,000+ followers or a 1,000-star repository) | +7.46 (23) | +2.12 (13) | (1) | −1.12 / −0.30 / −0.02 |

- Every claim on test: +2.05 a claim.
- Accounts under a year old are weaker inside every claim size (train and test together), and still positive:
  - 0.4–1 SOL claims: +0.72 against +1.74;
  - 1–3 SOL: +1.25 against +2.78;
  - 3 SOL and up: +5.79 against +7.18.
- The answer of 2 Dec holds. Every GitHub filter lowers the SOL a day on train and on test. The few gains in the last four
  weeks (+0.03 to +0.27 a day, skipping young accounts) rest on 2 to 7 claims.
- Famous accounts are average on test. Doubling the buy on them adds +0.30 a day on test in the model, but that buy is
  20 SOL, the size that waits for the sellers to be measured.
- The same holds 25 transactions after the claim.
- Every first claim since the study ended (13, to 3 Dec 13:11 UTC) is platform 2, a GitHub account number, read from
  the claim's own instruction.

Script: scratchpad `upd/gh_corrected.py`.

## The first day after the study, and the weeks before it (owner, 3 Dec morning: "Updates on how profitable it is")

**Nothing runs live, so nothing has been made or lost.** There is no server since 26 Nov, and the 0.1 SOL OKTech test
(playbook § 2e) still waits for the owner's yes. Everything below is paper, scored by the study's own code (`land()` in
`fc_features.py`) at the rule of "Making the most of it": first claims of 0.4 SOL or more, the buy refused 20 % above
the claim's price, sold 10 s after landing, 1, 2, 5 or 10 SOL by the claim's size, with the 3 % round trip and our own
size's push on the price counted.

**The first day the study never saw (2 Dec 08:31 to 3 Dec 07:35 UTC) paid, about at its average, from one trade.** Dune
shows 11 new first claims. Two had no coin (no fee had been paid into the account before the claim), one took 0.32 SOL
(under the rule), and two could not be priced: a 39.4 SOL claim by an account paid by 23 coins, whose latest coin did not
trade within an hour of the claim, and a 1.9 SOL claim on a coin with no trade before it. That leaves six. Results are
at the rule's size; "the bot" is `8GRAFGxf…`; "sellers" are the 13 wallets described below the weekly table.

| claim (UTC) | SOL claimed | size | in the claim's block | first in the next block | what happened |
|---|---|---|---|---|---|
| 2 Dec 13:23:00 | 15.3 | 10 | not filled | not filled | another wallet bought 14 SOL 18 transactions after the claim (+54 %, over the 20 % limit); 10 sellers sold 6 SOL |
| 2 Dec 13:23:03 | 9.4 | 5 | −26 %, −1.32 SOL | not filled | the bot bought 25 SOL 67 transactions after the claim; 10 sellers sold 11 SOL, most in the same block |
| 2 Dec 13:53:03 | 3.2 | 5 | +63 %, +3.14 SOL | +63 %, +3.14 SOL | the bot bought 20 SOL as the next block's first transaction (a buy first in that block must beat it); no seller |
| 2 Dec 16:23:07 | 14.2 | 10 | not filled | not filled | the bot bought 25 SOL 27 transactions after the claim (+72 %); 12 sellers sold 12.5 SOL |
| 3 Dec 03:03:38 | 30.0 | 10 | +3 %, +0.31 SOL | +3 %, +0.31 SOL | the bot bought 30 SOL in the next block; 12 sellers sold 16 SOL |
| 3 Dec 03:32:05 | 14.9 (fees shared 50 %) | 10 | −4.5 %, −0.45 SOL | −4.5 %, −0.45 SOL | another claim bot bought 5 SOL in the next block; 10 sellers sold 11 SOL |

In the claim's own block: 4 buys, +1.68 SOL (+9 % a trade). First in the next block: 3 buys, +3.00 SOL (+20 % a trade).
The study's September-December average is +3.4 and +1.9 SOL a day. One trade made all of it: without it, −1.46 and −0.14
SOL. Later landings lost: last in the next block −3.23 SOL (2 buys), three blocks later −2.45 SOL (2 buys).

**The weeks before: positive in every week but one, far below October.** The same rule by week, SOL:

| week from (Monday) | claims of 0.4 SOL or more | in the claim's block | first in the next block |
|---|---|---|---|
| 28 Sep | 16 | +43.2 | +7.9 |
| 5 Oct | 37 | +44.7 | +28.7 |
| 12 Oct | 37 | +62.7 | +56.1 |
| 19 Oct | 35 | +40.9 | +30.3 |
| 26 Oct | 20 | +15.2 | +15.5 |
| 2 Nov | 11 | +6.9 | +2.6 |
| 9 Nov | 14 | +20.0 | −3.6 |
| 16 Nov | 7 | +0.5 | +2.5 |
| 23 Nov | 14 | +7.2 | +7.7 |
| 30 Nov, to 3 Dec 07:35 | 12 | +3.2 | +3.5 |

The last 7 days made +1.4 SOL a day at either landing (15 and 13 buys), the last 14 days +0.6 and +0.8, the last 30 days
+1.2 in the claim's block and +0.4 first in the next block. The weeks of 5 to 26 Oct made +2 to +9 SOL a day.

**New since November: a group of sellers.** Thirteen wallets, besides the bot, sold within 10 s after 5 of the 6 new
claims: each time 10 to 12 of them, 6 to 16 SOL together, often in consecutive transactions of one block (one operator,
by the look of it). From April to October none of them sold into a claim of 0.4 SOL or more within 10 s; in November
they did into 5 of 47, and into 2 of the 5 on 1 and 2 Dec. The day's one big winner was the claim they left alone. In
November the three trades they sold into lost (−15 % a trade, first in the next block at 1 SOL) against +13 % for the
other 28. That is too few to call, and the group cannot explain November's fall (it was in 5 of 47 claims), but it was
in 5 of the 6 newest. The group was picked from the newest day, so its count there is high by construction; the counts
before it are not.

**What it means.** The rule still makes money on paper, at a fifth to a quarter of October's pace, and only when the buy
lands in the claim's block or first in the next: later, it loses. Whether our buy gets ahead of the bot is still unknown;
only the 0.1 SOL OKTech test can say. Scripts and data: the scratchpad's `dune/fwd_pull.py` (claims, fee payments and
trades from Dune), `fwd_score.py`, `fwd_trend.py`, data in `dune/fwd/`; about 7 Dune credits (about 947 of the trial's
2,500 used in all).

## Making money every day (owner, 3 Dec morning: "find a strategy that makes money everyday with the claims")

**Corrected later the same morning (next section): the numbers here count on the claim bot buying after our buy, which
it almost never does when someone is ahead of it. Without it, the +10 % rule makes +1.1 and +0.7 SOL a day with 12 and
9 losing days of 93, and the first day after the study lost about 3 to 4 SOL.**

**No rule found makes money on every single day, but one change makes losing days rare: since September it lost on 5
days of 93 and made money in every one of 14 weeks.** The change is the sale. The buys stay the rule's (first claims of
0.4 SOL or more, 1, 2, 5 or 10 SOL by the claim's size, the buy refused 20 % above the claim's price). The coin is sold
as soon as it is 10 % above our buy, otherwise at 10 s. The model sells at the price at the end of the block after the
one where the price first reaches +10 %, as a sale that reacts would land, not a resting order. OKTech's sniper has
both settings: a take-profit stage (gain 10 %, sell 100 %) and the sell-all timer (10 s).

**Why not every day: days with nothing to buy.** On 15 of the 93 days since September (buying in the claim's block) and
25 (first in the next block) no claim qualified, or its price was already over the limit. On the days it trades, it
made money on 93 to 94 % of them.

Days up, days down, days with no trade, SOL a day and weeks up and down, all at the rule's size, 3 % round trip and our
own push on the price counted. The level of 10 % was picked on April to August; September to 2 December is the check.

| landing | sale | April–August (153 days) | September–2 December (93 days) |
|---|---|---|---|
| the claim's block | at 10 s (the rule so far) | up 85, down 19, no trade 49; +4.10 SOL a day; 18 weeks up, 1 down | up 63, down 15, no trade 15; +3.39; 14 up, 0 down (worst week +0.5) |
| the claim's block | at +10 %, else 10 s | up 96, down 8; +2.32; 19 up, 0 down | up 73, down 5; +3.17; 14 up, 0 down (worst week +3.5) |
| first in the next block | at 10 s | up 65, down 27, no trade 61; +1.06; 17 up, 2 down | up 55, down 13, no trade 25; +1.88; 13 up, 1 down (worst week −3.6) |
| first in the next block | at +10 %, else 10 s | up 70, down 22; +0.64; 17 up, 2 down | up 63, down 5; +1.58; 14 up, 0 down (worst week +1.6) |

- **November alone:** in the claim's block 21 days up, 2 down, +53.0 SOL (at 10 s: 18 up, 5 down, +35.1); first in the
  next block 17 up, 2 down, +23.2 SOL (at 10 s: 13 up, 6 down, +9.5).
- **The first day after the study** (2 Dec 08:31 to 3 Dec 07:35, never used to pick it): +12.58 SOL in the claim's
  block, 4 buys of 4 up (at 10 s: +1.68, 2 of 4); +10.26 SOL first in the next block, 3 of 3 up (at 10 s: +3.00, 2 of
  3). Four buys are far too few to prove anything; they agree with the history.
- **The price of steadiness is the rare coin that runs far.** April to August made +2.32 SOL a day instead of +4.10 in
  the claim's block, and +0.64 instead of +1.06 first in the next. Since September the cost is 7 % and 16 % a day. In
  November and on the first day after the study the quick sale made more, because the new group of sellers now sells
  into the claim bot's buy within seconds: taking +10 % at once beats waiting 10 s.
- **How the level was picked.** Take profit at 5, 10, 15, 20, 30, 50 and 100 % against April–August. 5 % and 10 % had
  the fewest losing days (7 and 8 of 153 in the claim's block, 24 and 22 first in the next); 10 % kept a little more
  money. Higher levels keep more of the big runs and lose on more days (100 %: 18 losing days of 153 in the claim's
  block). September–December agreed: 5 losing days of 93 at 10 % at either landing (5 %: 5 and 7).

**Tried, not better.**
- Selling in the block after the first buy of 5 SOL or more (in practice the claim bot's): about as steady (8 losing
  days of 93 in the claim's block, 9 first in the next), but OKTech has no such setting.
- Selling after a fixed 1 to 10 blocks, or with a trailing stop of 10 to 30 %: no better than 10 s.
- More claims a day, to fill the empty days. **Big repeat claims** (an account claiming again after 0.4 SOL or more has
  built up; about 25 a day since April) make nothing since September at any size: −1.3 % to +0.2 % a trade in the
  claim's block, −1.4 % to +0.2 % first in the next, at 1 SOL (they made 0 to +4 % a trade in April–August between 1
  and 10 SOL built up; it did not hold). **First claims of 0.1 to 0.4 SOL** make money on average at 1 SOL (+10 % a
  trade in April–August, +2 % to +20 % since September) but win only about half the time. Added to the +10 % rule at
  1 SOL, they filled 26 empty days of the history but added about as many losing days as winning ones (14 more up, 12
  more down), for +0.03 to +0.05 SOL a day: left out.

**Limits.** The take-profit sale is modelled as landing at the end of the block after the price reaches +10 %. If
OKTech's take-profit sells later, the result moves toward the 10 s rows. Where our buy lands (in the claim's block,
ahead of the bot in the next one, or behind it) is still unknown. The check periods are short: 93 days and one day.

**What it means.** The version worth testing is the 0.1 SOL OKTech claim-sniper test already offered (playbook § 2e),
with the take-profit added: 0.1 SOL a buy, first claims of 0.4 SOL or more, 20 % slippage, take profit at +10 % selling
everything, sell-all timer 10 s. It measures both unknowns at once: where the buy lands and how fast the take-profit
sells. It needs the owner's yes and somewhere to run (no server since 26 Nov). Scripts: the scratchpad's
`dune/ev_daily.py` (days and weeks), `ev_base.py`, `ev_exits.py`, `ev_repeat.py`, `ev_more.py`, `ev_month.py`,
`ev_tp.py`, `ev_tp2.py`, `ev_final.py` (the table), `fwd_exit.py` (the first day after); no new Dune credits.

## The buy amount and the sale for each claim (owner, 3 Dec morning: "find most optimal buy amount and sell amount and adjust it to each specific thing")

**First, a correction to the section above.** Its numbers count on the claim bot (`8GRAFGxf…`, about 20 SOL a claim)
still buying after our buy. It almost never does when someone buys before it. Since August it bought 115 claims of
0.4 SOL or more: in 113 of them nobody bought between the claim and its buy. Where another buyer got in first, it
bought after them 2 times in 110. In 43 of the 87 big claims (3 SOL or more) it skipped, the first buy came in the
claim's own block, often earlier than the bot's usual place (a median 88 transactions after the claim), and anything
from dust to 15 SOL. Of 384 wallets with 5 or more claim buys, two others behave the same: `Aq3hx2wx…` (27 of its 29
buys first) and `3nG9zBc6…` (25 of 27). Taking those three out whenever their buy would come after ours, and with
OKTech's take-profit measured from our own buy price (as OKTech does), the "+10 %" rule of the section above makes:

| landing | September–2 December, as written above | if those three do not buy after us |
|---|---|---|
| the claim's block | +3.17 SOL a day, 73 days up, 5 down | +1.08 SOL a day, 66 up, 12 down |
| first in the next block | +1.58 SOL a day, 63 up, 5 down | +0.68 SOL a day, 59 up, 9 down |
| the first day after the study | +12.58 and +10.26 SOL | −3.94 and −2.78 SOL |

In the claim's block, 51 of the 238 buys had the bot buying after ours, and they made +200 of the +295 SOL. Whether the
bot really skips a coin after a small buy of ours cannot be seen in the history; the 0.1 SOL test would show it.

**The other buyers keep coming after a big first buy.** On claims of 3 SOL or more, after a first buy of 20 SOL or
more (52 claims: 36 by the bot, 16 by others), the other wallets bought a median 48 SOL in the next 10 s. After a first
buy under 0.5 SOL, they bought 26 SOL. Only 3 % of the buying after the bot came from wallets that buy only when the bot
does. So a bigger buy of ours takes a bigger share of what they bring.

**The real bot shows what big buys do (its own fills, no model).** It sizes by the claim: a median 10 to 15 SOL on
claims under 1 SOL, 15 to 20 on 1 to 3 SOL, 20 to 25 on 3 to 10 SOL, and 25 SOL on 10 SOL or more. It sells in 10
pieces of about 10 %, the first 3 s after its buy, then about every 2 s, all of it by 30 s. Before its fees and tips it
made, by claim size: +11 % to +13 % (under 1 SOL), +16 % to +23 % (1 to 3), +38 % (3 to 10, pools under 75 SOL), +87 %
to +125 % (10 or more on the bonding curve) and +29 % (10 or more, graduated). By month: +57 % in August, +31 %
September, +37 % October, +7 % November, +2 % December (4 claims).

**The model checked against the bot.** Put in the bot's exact place, with its size and its sale times, the model gives
+615, +176, +296, +43 and +4 SOL for August to December. The bot really made +435, +123, +210, +20 and +1 SOL. Claim by
claim the two move together (correlation 0.98, the median claim 2 % higher in the model), but in total the model says
about 1.4 times what the bot got. The figures below are the model's; expect about 70 % of them.

**What the model finds per claim.** A bigger buy always makes more in the model, up to the largest size tried (30 SOL).
It assumes the other buyers still buy the same after ours, which the history supports only up to the first-buy sizes
it has seen (about 25 SOL). So the sizes below stop at the bot's own. The pool's depth (how much SOL is in the pool)
changed no pick. Take-profit stops working at big sizes. Our own buy lifts the price, so +10 % above our price is rarely
reached in 10 to 20 s. For big buys a timed sale is better: all at 20 s, or the bot's 10 pieces.

**Correction, 3 Dec about 11:40 UTC: the bot's 10 pieces are not better; sell everything at 20 s.** The model's sale
formula (`szlib.value`) held our SOL in the pool at zero once the sales had taken out more than the stake, so every
piece sold after the stake was back was paid as if the stake were still in the pool. A sale in one go (a timer) is not
touched; a sale in parts (the bot's 10 pieces, the two-stage take-profits) on a coin that ran was scored too high, by up
to 12.5 SOL on one 25 SOL buy. The repo's `snipetech.claims` package reproduces every number of this section exactly
with the old formula, and gives these with the fix: the bot's sizes with the 10 pieces on claims of 10 SOL+ in the
claim's block make +7.71 SOL a day on September–2 December (first given as +8.51) and +12.25 on April–August (first
given as +13.94), November +68 (first given as +82); sold all at 20 s, +7.97 and +13.12, November +69. 25 SOL on every
claim sold at 20 s, the small plan, and everything first in the next block are unchanged (one sale each).

Three plans, picked on April–August, checked on September–2 December, if our buy is first and those three snipers do
not buy after it (all at the rule's 20 % limit and 3 % round trip):

| plan | landing | April–August | September–2 December | November | 2–3 Dec |
|---|---|---|---|---|---|
| small and steady: 1/2/5/10 SOL by claim, all sold at +10 % from our price | the claim's block | +1.19 SOL a day | +1.08 a day; 66 days up, 12 down; worst day −1.5 | +11 | −3.9 |
| | first in the next block | +0.35 | +0.68; 59 up, 9 down; worst −1.5 | +5 | −2.8 |
| the bot's sizes: 10/15/20/25 SOL by claim, all sold at 20 s (corrected 3 Dec 11:40: first given with the bot's 10 pieces on claims of 10 SOL+, +13.94, +8.51 and +82, a formula error) | the claim's block | +13.12 | +7.97; 60 up, 18 down; worst −15.8; 14 weeks of 14 up | +69 | −3.2 |
| | first in the next block | +4.01 | +4.47; 54 up, 14 down; worst −15.8; 12 weeks of 14 up | +18 | +6.0 |
| 25 SOL on every claim, sold at 20 s | the claim's block | +14.81 | +9.07; 60 up, 18 down; worst −15.8; 13 weeks of 14 up | +76 | −3.3 |
| | first in the next block | +4.64 | +5.32; 52 up, 16 down; worst −15.8; 11 weeks of 14 up | +22 | +7.6 |

**What it means.**
- The most money per claim, in the model and in the real bot's fills, comes from buying big where the claim is big
  and selling on a timer: 10 SOL on a claim under 1 SOL up to 25 SOL on a claim of 10 SOL or more, all sold within 20
  s (corrected: all at 20 s, no pieces). At about 70 % of the model, that is about +6 SOL a day in the claim's block and +3 first in the next on the
  September–December average. In November it is about +2 and +0.4 a day. It loses on about 1 day in 5 in the claim's
  block (19 of 93) and 1 in 7 first in the next (14 of 93). Its worst days are −13 to −16 SOL (−20 on April–August
  with 25 SOL on every claim). The first day after the study had 4 such buys; 1 made money.
- These big plans barely need the bot to buy after us: with the bot left in, they make about the same (+8.4 and +4.4
  a day). The small plan needs it: +2.9 and +1.4 with it, +1.1 and +0.7 without.
- The small plan is steady but small: about +1 SOL a day at best, 1 losing day in 8.
- Everything still hangs on where our buy lands, and on whether buyers behave the same with us in the bot's place. The
  real bot's own edge fell to +7 % before fees in November and +2 % in December.
- Order of steps: the 0.1 SOL landing test first. It shows where we land and whether the bot still buys after a small
  buy of ours. Then steps up in size, each with the owner's yes: 1, 5, 10 SOL, watching whether the other buyers still
  come. Anything above the standing 0.2 SOL needs that yes.
- Scripts (scratchpad `dune/`): `sz_bot.py`, `sz_bot2.py`, `sz_bot3.py` (the bot buys only first), `sz_first.py` (the
  three snipers), `sz_follow.py`, `sz_crowd.py` (the others keep coming), `sz_botsize.py` (the bot's sizes and sales),
  `sz_calib.py` (the model against the bot), `szlib.py` (sales in three worlds; checked equal to `land()` on 9,810
  cases), `sz_opt.py`, `sz_curve.py`, `sz_policy.py`, `sz_policy2.py`, `sz_final.py` (the table); no new Dune credits.

## The plan after both research runs (3 Dec afternoon; owner: "make everything perfect and then we start running it")

Two research runs on 3 Dec, each track rebuilt by an independent checker from the raw files: run 1 on the landing, the
edge's decay and OKTech's settings; run 2 on which coins (T3), the exit (T4), the size (T5) and a re-derivation of the
model (T7). All paper, in the corrected model; nothing has run live.

**Two errors in the model, found by run 2, fixed in the repo.** The sale formula held our SOL in the pool at zero once
the sales had taken out more than the stake (the 11:40 correction above). And 121 coins already on PumpSwap were priced
with the launch curve's pool, because the pool was picked by price, not by venue. Together they made the model 1.44
times the claim bot's real fills; fixed, 1.00. So the "expect about 70 %" of the sections above was a patch for these
two errors, not a real-world discount, and it is dropped. The 1.00 is partly true by construction (the bot is replayed
on its own trades): it checks the arithmetic, not how other wallets answer our size or where we land.

**Which coins (T3, checked): every coin's first social fee claim of 0.4 SOL or more, nothing else.** 2,382 filters on 31
features (the creator's history, the pool, the market cap, the claiming account, the hour, the claim bot's own choice)
found nothing better than the claim's size. No "never buy" condition holds at both landings. A model scoring each claim
is barely better than a coin toss (AUC 0.52–0.61). The creator's history as a size tilt adds +0.42 SOL a day, but its
95 % range is −0.24 to +1.10: noise. Claims of 0.1–0.4 SOL add +0.38 a day on paper but are coin flips (median −0.01):
left out.

**The exit (T4, checked): one sale of everything 20 s after the buy, at every claim size.** 4,683 exits OKTech can run
were picked on April–August; every pick lost to the plain 20 s sale on September–2 December (−0.50 SOL a day). With the
sale formula fixed, the 10-piece ladder loses 0.56 a day and the bot's own 10 pieces 1.17. A take-profit at these sizes
sells at OKTech's first look: our own buy lifts the price 19–36 %. Over April–August 30 s beat 20 s, and since September
20 s leads; one timer between 20 and 45 s is what the data support, and paper weeks of 20 s against 30 s settle it.

**The size (T5, checked): one sniper at 10 SOL, slippage 35 %, no layers.**
- Above 10 SOL the model's gain rests on one assumption: the wallets selling after our buy sell the same SOL whatever we
  buy. 57 % of the SOL sold in the 20 s after our buy comes from wallets that held the coin before it. If they sell the
  same tokens into our bigger pool (the "mixed case"), 20 SOL makes +1.60 SOL a day on September–2 December instead of
  +7.62, and loses at the last weeks' rate. The history cannot settle it; the live steps measure it.
- 10 SOL is the largest size that stays positive in all three cases (model, mixed, every sale fixed in tokens) on
  April–August, September–2 December and the last four weeks; on April–August alone the best worst case is 10–12.5 SOL.
- Layers (10 + 5 + 5 + 5 by claim size) add +1.2 to +1.9 SOL a day if sellers ignore our size and lose if they answer
  it. Not before the sellers are measured.
- At 10 SOL a buy, slippage 20 % refuses about a third of the buys (our own buy moves a small pool too); 35 % fills
  92–95 %. Never above 20 SOL: no buy above 30 SOL is in the data.

**Where it lands matters more than the size.** 10 SOL a claim, SOL a day (claims of 0.4 SOL+, 20 s sale, world C):

| landing | September–2 December | last 28 days (5 Nov – 2 Dec) |
|---|---|---|
| 25 transactions after the claim (ahead of the claim bot) | +6.72 | +2.45 |
| 50 (level with the bot: a median 44–56 since October) | +5.25 | +1.78 |
| 88 | +4.58 | +1.45 |
| first in the next block | +2.99 | +0.52 |
| 50, if the sellers answer our size (mixed case) | +3.40 | +0.66 |

In milliseconds after the claim, as the landing test measures it (T1's placing, rebuilt with the corrected model:
scratchpad `dune/tracks/S23/value_curve.py`): the front makes +7.06 SOL a day on September–2 December; 15 ms keeps 73 %,
25 ms 55 %, 60 ms 43 %, 100 ms 41 %, 300 ms 31 %, 1 s 25 %, 3 s 13 %, 5 s 3 %, 8 s a loss. The first curve (bot sizes,
the old formula, winners × 0.7) kept a third only to about 120 ms; corrected, a buy anywhere in the claim's own block
keeps a third. The landing test's judge uses the corrected curve.

**The last four weeks rest on a few coins.** Level with the bot: +1.78 SOL a day on 35 claims; without the best coin
(15 Nov, a 23.7 SOL claim, +28.6 SOL) +0.76; without the best three +0.24; the median claim made +0.17. Ahead of the bot:
+2.45, and +1.43 without the best coin. The first day after the study (2–3 Dec): −1.38 SOL on 4 claims (−0.36 with a
fifth claim the study had dropped). First claims of 0.4 SOL+: 71 in September, 139 in October, 44 in the last 28 days.

**Risk at 10 SOL, September–2 December** (mixed case in brackets): worst day −7.8 SOL (−9.1), worst week −0.1 (−9.1),
deepest fall from a high 15 SOL (35), 13 of 14 weeks up (11). Daily loss stops at −5, −10 or −20 SOL change nothing
(they bind on 0–6 of 182 traded days); −20 stays as a safety stop.

**Costs counted:** 3 % of the size (pump.fun both ways, with a margin) and OKTech's bids, 0.0555 SOL a claim at a 0.05
tip (0.0075 at the minimum 0.002). The repo now charges the bids on every buy (`Plan.bids`): run 2 found no earlier
figure had charged the buy's own transaction. The PumpSwap pool constant within the measured 1.76–1.95e10 moves the
10 SOL plan by 0.04 SOL a day at most.

**The 0.1 SOL landing test, corrected expectation.** On the last four weeks' claims, ten claims at OKTech's minimum bids
make about +0.19 SOL landing level with the bot (90 % of outcomes −0.18 to +0.75) and +0.02 first in the next block
(−0.22 to +0.24); at a 0.05 tip, about −0.29 and −0.46. It measures the landing; its SOL result proves nothing.

**The live steps** (`snipetech claims plans`; docs/live-recipe.md):
1. `landing-test`: 0.1 SOL × 10 claims, about a week at 1.6 claims a day. Passes at a third of the front's value,
   averaged; size also needs 7 of the 10 in the claim's block ahead of the claim bot.
2. `claims-2`: 2 SOL × about 20 claims, the owner's yes, a daily stop of about 6 SOL. Real fills within 0.8–1.2 times
   the model at our landing; which price OKTech's slippage is measured from.
3. `claims-5`: 5 SOL × about 20 claims, the owner's yes. The same, and the crowd in the 10 s after our buy at its usual
   size.
4. `claims-10`: 10 SOL × about 60 claims, the owner's yes, a −20 SOL daily stop. At least the mixed case's result (about
   +0.5 SOL a claim at the recent rate), and holders selling at most about 0.2 SOL more per SOL of our size.
5. 15 and then 20 SOL, each with the owner's yes, only if step 4 shows the sellers do not answer our size.

Each step above the test also waits for track T2's market gates (docs/roadmap.md, 3 Dec 11:45): at least 28 first claims
of 0.4 SOL+ in the 14 days before, and the claim bot's own real gross +15 % or more over them. Both fail today: 22 claims
in the last 14 days, and the bot −11.7 %.

**The real claim buyers since the study ended (read from the chain, 3 Dec 14:30 UTC).** The three first-or-nothing
wallets' own trades from 2 Dec 08:31 UTC (after the study's last claim) to now, the SOL of each trade itself (its fees and
tips apart):
- The claim bot `8GRAFGxf…`: on 4 first claims it put in 100.1 SOL and got back 77.4 (−22.7 SOL, −23 %); on one repeat
  claim (an address's 23rd, 2 Dec 14:40) 20 SOL for 9.1 back (−10.9). In all −33.7 SOL on 120 SOL. Its four first-claim
  trades agree with track T2's figures from Dune (−45.1 %, +24.2 %, −20.4 %, −37.4 %; the chain gives +24.1 % for the
  second, with a later 0.1 SOL buy). It has not traded since 3 Dec 03:03 UTC.
- `Aq3hx2wx…`: 7 coins, 45.5 SOL in, −2.5 SOL. `3nG9zBc6…`: 5 coins, 93 SOL in, −4.3 SOL (none of its five on a
  first claim).
- The 10 SOL plan over the same day, on paper, level with the bot: −1.38 SOL on 4 first claims (not all the same four as
  the bot's: its 20 % limit refuses a claim whose price already ran). It buys less and never a repeat claim. Corrected
  by run 3: the plan would have bought 5 claims, −0.36 SOL (−4.73 if the sellers answer our size); the 4 left out the
  2 Dec 09:58 claim.
- No first claim of 0.4 SOL or more since 3 Dec 03:32 UTC: of the 62 claims to 14:20 UTC, 2 were first claims, one of
  0.23 SOL and one paid in another token (Dune, 7.9 credits).

Scripts: scratchpad `upd/bots_fwd.py` and `upd/new_firsts.py`.

**Still open.** The PumpSwap trades the study used miss most PumpSwap sales since mid-October (73 % of the sale SOL on
one sampled coin), and 64 % of the test period's SOL is on PumpSwap coins. (Corrected 4 Dec: the cause is not routing
through aggregators. Dune's lists miss every sale made with PumpSwap's newer `sell_v2` instruction, routed or not, which
started on 12 Oct: 37 % of PumpSwap sale SOL in October, 81 % in November, 68 % in December; see "The claims since the
study, checked on complete trade lists".) Against the bot's real fills the model
is 2–3 % high there; rebuilding those trades from pump.fun's own PumpSwap events (Dune) would close it. Scripts:
scratchpad `dune/tracks/T3` to `T7`, their `-verify` folders, and `S23` (this section's landing curve, test expectation,
last-four-weeks and pool-size checks).

## Buy sizes and exits claim by claim, and what the winners share (research run 3, 3 Dec evening; owner: "do different buy amounts etc different exit things etc, and look at the ones that make money and find a pattern")

**Answer: keep claims-10 as it is.** It buys 10 SOL on every first claim of 0.4 SOL or more and sells everything at
20 s. Nothing OKTech can run beats it on the later months in both sellers' cases: no buy size, exit, filter or rule for
one kind of claim.

**How it was run.** Four tracks, each rebuilt by an independent checker that did not use the track's code.
- Everything was picked on April–August and judged on 1 Sep to 2 Dec and on the last 28 days.
- Both seller cases were run:
  - the model case: sellers keep their pool SOL;
  - the mixed case: sellers' tokens compete with our sale.
- Figures are SOL a day, train / test / last 28 days.
- The baseline is claims-10:
  - model case +8.62 / +5.25 / +1.78;
  - mixed case +7.16 / +3.40 / +0.66.
- Brief and outputs are in the session scratchpad: `dune/BRIEF_U.md` and `dune/tracks/U0`–`U3` with their `-verify`
  folders.

**Buy size × exit (U0).** U0 tried 6 sizes (1–20 SOL) × 132 OKTech exits on 510 claims, at three landings. U3's checker
compared 104,080 cells of the table with its own code and found no mismatch.
- **Bigger buys and longer holds win only in the model case.**
  - 20 SOL sold at 20 s: model +12.32 / +7.62 / +2.43, but mixed +7.67 / +1.60 / −1.32.
  - The best cells on April–August were 20 SOL held 120 s (model) and 15 SOL sold at 30 s and 60 s (mixed). They rank
    115th and 298th of 792 on the later months.
- **Sell-all times at 10 SOL**, later months, model / mixed:

  | Sold at | Model | Mixed |
  |---|---|---|
  | 15 s | +4.90 | +3.26 |
  | 20 s | +5.25 | +3.40 |
  | 25 s | +5.47 | +3.47 |
  | 30 s | +5.07 | +2.98 |
  | 60 s | +5.01 | +2.49 |
  | 120 s | +4.60 | +1.64 |

- **Every family lost to the 20 s sale** on the later months, in both cases: take-profit, stop-loss, trailing stop,
  sell-when-quiet and ladder, each picked on April–August.
- **The money exists, but nothing picks it in advance.** 368 of 510 claims make money at 10 SOL / 20 s (320 in the
  mixed case), and 36 lose in all 792 cells. Taking each claim's best cell in hindsight would give +20.1 a day on the
  later months.

**After the buy (U2, checked).** The first seconds after the buy predict the outcome well: the price at 10 s scores 0.91
out of 1 at telling a winner from a loser. But selling early on that signal always loses:
- −4.80 a day on the later months if we sell at the first chance after a 1 s signal;
- −0.81 a day after a 10 s signal.

None of 8,214 OKTech exits and 2,286 research-only rules, picked on April–August, beats the 20 s sale. A quick exit
does not make a bigger buy safe either.

The checker found one lead. It came from looking at the later months, so it is not a finding:
- selling at 21–23 s beat 20 s at every size and at both early landings;
- 22 s gained +0.37 a day (model) and +0.29 (mixed) on the later months, ranges +0.07 to +0.68 and +0.00 to +0.60;
- April–August alone would have chosen 60 s (model) or 29 s (mixed).

The live fills should compare a 20 s sale with a 22 s one.

**Before the buy (U1, checked).** U1 tested about 97,000 rules on 52 columns known before the buy: the claim, the coin,
its last 24 h, the creator, the GitHub account.
- **Claim size alone never helps.**
- **Three rules pass the bar on paper, but none holds up.** They add +0.03 to +0.22 a day on the later months.
  - One is a coin flip: its tie with a twin rule was broken by column order.
  - The other two fail once the venue is taken as known at the claim, or under another reasonable build.
  - All three lose their gain without their best 5 claims, and none can run on OKTech.
- **What the winners look like:** a few big claims on quiet, older coins that are already on PumpSwap.
- **Correction from the checker.** vlib labels 25 coins as PumpSwap that graduated within the 120 s after the claim.
  With the venue as it was at the claim, PumpSwap claims make +2.80 (train) and +2.15 (test) SOL a claim more than the
  rest, not +5.39 and +2.68.
- **GitHub accounts.** Accounts under 50 days old make +0.81 SOL a claim on the later months against +2.42 for the rest,
  but they still pay: skipping them costs 0.47 a day. OKTech's only GitHub filter, a list of named accounts, would cut
  the later months from +5.25 to +1.69 a day.

**One size and exit per kind of claim (U3, checked).** U3 tried 121 policies, 43 of them distinct; 31 are runnable as
stacked claim snipers set by claim size. All lose to claims-10 on the later months in the mixed case.
- Two research-only rules pass the bar on paper: claims of 0.6–1 SOL, and coins worth $19,133 or more. Both pass at a
  rate random segments match. Their mixed gain (+0.08 a day on the later months) is gone without their best 5 claims.
- OKTech has no maximum claim size, so extra snipers can only add buys on bigger claims. None of those passed.

**The first day after the study (2–3 Dec), corrected.** claims-10 would have bought 5 claims: −0.36 SOL (model), −4.73
(mixed). The −1.38 quoted above left out the 2 Dec 09:58 claim (+1.02).

## Ways around the race with the claim bots (research run 4, 3 Dec evening; owner: "okay so how do we make this profitable think outside the box and learn and figure it out")

Run 4 tested four ideas. Each was rebuilt by an independent checker. The model, splits and judging are those of the
section above.

Status at 20:50 UTC: all four tracks are done and checked. None beats claims-10.

The subagents could not write report files, so each track's findings are in the workflow's returned output and in its
saved `.txt` files (scratchpad `dune/tracks/V1` to `V4` and their `-verify` folders).

**Getting in before the claim (V1): the timing is real, the money is not.**

*The sign.* A wallet whose first transaction is under an hour old pushes a coin's waiting fees into a GitHub fee account
that has never been claimed, taking it to 0.4 SOL or more.
- A claim follows within 2 minutes in 74 % of such pushes on 12 Oct–4 Nov and 65 % on 5 Nov–2 Dec. These shares count every
  false alarm.
- The median gap from push to claim is 5.5 to 6 s.
- In the test period, the pusher is the claimer in 213 of 260 claims.
- The checker found nothing in the sign that is known only later.

*What the track reported.* Buying 10 SOL in the second block after the push, beside claims-10, made +3.16 SOL a day
(model) / +1.66 (mixed) over 5 Nov–2 Dec, against claims-10's +1.78 / +0.66. This was passed to the owner at about
18:55 UTC as promising.

*The check refutes it.* Two errors, both in the sign's favour:
1. **False alarms were sampled.** The track looked up wallet age for only 115 of 287 false alarms (first window) and 115 of
   335 (last 28 days), then scaled up. The checker fetched all of them (439 public-node calls). The last-28-day false
   alarms cost −4.71 / −11.41 SOL, not +2.30 / −2.83.
2. **Claims-10's own data misses first claims that the sign profits from** (next paragraph). The comparison credited the
   sign with claims that claims-10 would also have bought.

*Corrected result.* Sign plus claims-10 against claims-10 with those claims added (world A, as the track chose), SOL a day:

| Window | Model: sign + claims-10 | Model: claims-10 | Model difference | Mixed: sign + claims-10 | Mixed: claims-10 | Mixed difference |
|---|---|---|---|---|---|---|
| 12 Oct–4 Nov | +9.21 | +7.96 | +1.24 (90 % range −0.09 to +2.62) | +5.34 | +4.87 | +0.48 (−0.83 to +1.71) |
| 5 Nov–2 Dec | +3.84 | +4.01 | −0.17 (−1.65 to +1.17) | +2.19 | +2.61 | −0.42 (−1.87 to +0.86) |

- Over 5 Nov–2 Dec: 13 days better and 9 worse; −4.7 SOL in all, and −26.8 SOL without the best 5 events.
- On the 20 last-28-day claims both trade, the sign made +41.0 SOL against claims-10's +44.6 (model), and +29.3 against
  +28.7 (mixed).
- None of the 96 settings beats claims-10 over the last 28 days in both cases.
- A different landing block does not help: −0.15 / −0.41 at block +1, down to −0.47 / −0.75 at block +12.
- A gain survives only in world C, which assumes the claim bots skip a coin we bought seconds before the claim. That is
  untested, and all of the gain comes from 5 events.
- Not built.

**The claims the study never priced (found by V1's check; research run 5 measures them).**

*How they were lost.* The study priced 786 of the 991 first claims.
- `events.sql` ties each claim to the coin of the last fee push before it.
- `analyze.py` drops a claim whose coin had no trade in the 65 minutes before it.
- On a fee account that collects from several coins, the claimer often pushes a dead coin last. The active coin that the
  claim bots buy is then never priced. Coins that were quiet before their claim drop out as well.

*How many.* Counted with each fee account's first crossing of 0.4 SOL, 97 first claims of 0.4 SOL+ were never priced,
against 545 that were:

| Period | Never priced |
|---|---|
| April–August | 44 |
| 1 Sep–4 Nov | 39 |
| 5 Nov–2 Dec | 14 (4 of them on 2 Dec after 08:30, in the forward window) |

That is about one first claim in six.

*What the rebuilt ones made.* The checker rebuilt claims-10 on the 7 of them that the sign fired on. Its method matched
claims-10 to within 0.03 SOL on 56 claims both price.
- 12 Oct–4 Nov: +24.08 SOL (model) / +21.92 (mixed) on 4 claims.
- 5 Nov–2 Dec: +36.30 / +31.24 on 3 claims.

If the rest are like these, the plan's last-four-week result (+1.78 / +0.66 a day) is understated. They may not be: run 2's
T7 found 19 dropped claims of 0.4 SOL+ with no trade at all after the claim, where a buy only loses its costs. Research run
5 (scratchpad `dune/BRIEF_W.md`, tracks `W0` and `W0-verify`) does three things, with a checker:
- it finds which coin a claim sniper buys on a fee account with several coins;
- it lists every first claim of 0.4 SOL+;
- it prices claims-10 on all of them.

**Learning from the winners (V2): dead. Checked: confirmed with corrections.**

*Nobody around the claims is worth copying.* The money goes to wallets that held the coin before the claim, and to one
fast bot (8GRAFG…).

*Copying that bot.* A copy buying 10 SOL right behind it and selling at its first sale makes −0.12 / −0.80 / −1.05 SOL a day
(train / test / last 28 days; 42 / 73 / 19 claims). Every version of the copy loses on test in all three seller cases.

*The check found the copy was priced on only part of what it would trade.*
- The bot also bought 70 coins that are not first claims in our files.
- A copy of the 28 of those it bought in Oct–Nov loses 1.2 to 2.2 SOL each in the mixed case. The bot's own buy lifts the
  price a median +145 % before the copy lands.
- So a real copy loses more than the track's figures.

*The bot's own record.* Aug–Oct +46.1 % on 1,704 SOL; Nov–Dec −0.4 % on 443 SOL.

*Who sells into our first 20 s* (test, 238 claims):
- 39.4 % bought after our landing;
- 0.7 % bought after the claim but ahead of us;
- 49.0 % bought in the hour before the claim;
- 11.0 % held from earlier.

So the mixed case is the right yardstick.

*The track's "sell group".* Its record of −166.8 SOL is not a measured loss: 13 positions that never sold were counted as
worthless. Valued at 24 h after each buy, it is about −28 SOL. That is still not positive, so it is not worth building.

**Trading only when it works (V4): dead. Checked: confirmed with corrections.**
- **Standing aside after losses.** 216 rules were tried. Only 1 beat claims-10 on train, and it lost on test, in the last
  28 days and on the forward day. The checker's own 205 rules found the same single rule. Its train edge comes from one
  day.
- **Betting bigger after a good run.** It only looked better because it bet more. In the mixed case, it lost 1.34 SOL a
  day against claims-10 on test.
  - Each claim's result bends down as the size grows. On test, in the mixed case, 5 / 10 / 15 SOL make +2.65 / +3.40 /
    +2.92 a day.
  - Moving the size around 10 therefore costs more than the roughly 0.3 a day that timing adds.
- **Calendar.** The edge drifts over weeks, and Friday was the weakest day in both periods. The track's "Sundays best"
  does not hold: on test it rests on one claim. Every month, weekday and 4-hour block averaged a profit per claim, so
  skipping any of them throws money away.
- **The one tool worth building** is a free paper-score monitor. It would score every new first claim from the tape and
  alert the owner when the average of the last 40 claims turns negative.
  - Scored in the model case, it would never have fired in the seven months of data.
  - Scored in the mixed case, it would have stopped trading on 11 Nov for 17 claims. That costs 0.50 SOL a day on test in
    the model case (0.33 mixed).
  - So its score must be fixed before it runs.

**Holding longer (V3): dead. Checked: confirmed with corrections.**
- **What was tried.** 120 holds: fixed times from 5 minutes to 6 hours, half now and half later, and trailing stops. Prices
  after 120 s are minute bars; the checker matched the track's bars on all 22,797 shared minutes.
- **The 60-minute hold loses.** No hold that really lasts past two minutes beats selling everything at 20 s.

  | Period | 60-minute hold | claims-10 | Claims |
  |---|---|---|---|
  | September–2 December | −4.57 SOL a day | +5.25 | 238 |
  | Last 28 days | −1.61 | +1.78 | 35 |
  | September–2 December, mixed case | −7.07 | +3.40 | 238 |

  It loses in every month after August.
- **August only looked good** because five coins went 24x to 289x within the hour. Without them, the 60-minute hold loses
  there too (−12.69 a day).
- **No early sign picks such coins.**
  - None of 49 single-feature groups, or of 656 two-feature cells, makes a hold beat 20 s on test.
  - Of 144 holds kept only for coins still rising at 60 or 120 s, 141 beat claims-10 on train and none did on test.
- **The check corrected one result.** Checked at every block, selling half at 20 s with a 10 % trailing stop on the rest
  ties claims-10 rather than trailing it: +0.01 a day on test (range −0.32 to +0.35). It is not a hold: the second half is
  sold at a median 31 s.

## The claims the study never priced (research run 5, 3 Dec evening), and a first look at simple filters (owner: "you have to find a way to properly filter which claims make money", "Bro why not in 30 mins")

**Why.** Run 4's checker found the study never priced about one first claim in six. Two things caused it:
- events.sql tied a claim to the last coin pushed into the fee account;
- analyze.py dropped every coin with no trade in the 65 minutes before the claim.

Run 5 listed every first claim of 0.4 SOL+ and priced claims-10 on each (track W0). An independent checker rebuilt it
(W0-verify): **confirmed with corrections.** Everything is in the session scratchpad, dune/tracks/W0 and W0-verify.

**Which coin a claim sniper buys.** Settled for the claim bots, not for OKTech.
- A claim names no coin: the pump fees program's claim instructions carry no mint.
- **The bots' coin ("TXBIG").** The claim bots buy the coin whose fees the claim's own transaction pushes. When the claim
  transaction pushes nothing, they buy the coin that paid the account the most.
- **The study's rule ("LAST")** is the last coin pushed.
- **Where the two rules differ,** the bots bought TXBIG's coin 17 times and LAST's 3 times, all from September to
  December. All 3 were bought by one bot, Aq3hx2. On 2 of them, another bot bought TXBIG's coin in the same second.
- **OKTech's choice cannot be read from the chain,** so both rules are reported.

**The list.** 646 first claims of 0.4 SOL+:

| Period | Claims |
|---|---|
| April – August | 327 |
| 1 Sep – 4 Nov | 257 |
| 5 Nov – 2 Dec | 54 |
| 2 – 3 Dec | 8 |

- Of these, 93 were missing from the study and 15 were tied to another coin.
- The checker agreed on all 646 and on each claim's SOL.

**claims-10 on the complete list** (model case, SOL a day, with the checker's corrections):

| | April – August | 1 Sep – 2 Dec | 5 Nov – 2 Dec |
|---|---|---|---|
| The study (510 claims) | +8.62 | +5.25 | +1.78 |
| All claims, the bots' coin | +9.15 | +8.33 | +6.61 |
| All claims, the study's coin rule | +9.05 | +6.52 | +4.36 |
| All claims, the bots' coin, without claims that traded on two venues in the first 20 s | +7.84 | +7.16 | +3.73 |

- **Against the study (bots' coin):** +0.53 [90 % +0.10 to +1.06] / +3.07 [+1.71 to +4.68] / +4.83 [+1.31 to +9.28].
  - Since 1 Sep: better on 27 days and worse on 7.
  - Last 28 days: better on 7 and worse on none.
- **The checker's corrections.** Before them the track had +9.06 and +8.35.
  - A transaction the public node failed to return was a buy, not "no trade": +6.85, not +6.66.
  - 5Vz1w7 (26 Nov) moved from the curve to PumpSwap inside the 20 s. The one-pool model overstated it: +62.4, not +84.4.
  - BgUri8VE was priced on the wrong venue: +18.4, not +19.4.
  - The 3 claims where a bot took the other coin are priced at that coin.
- **Concentration, last 28 days.** Without the best 1 / 5 / 10 claims:
  - bots' coin: +4.38 / +1.52 / +0.22;
  - study's coin rule: +2.13 / +0.34 / −0.51.
- **Not yet known:**
  - The mixed and tokens cases were not recomputed with the corrections. Before them, mixed was about 1.6 SOL a day below
    the model over the last 28 days.
  - 26 April – August claims stay unpriced (the public-node budget ran out) and count as nothing.
  - The forward day (2 – 3 Dec) is too few to trust: −0.37 a day on 5 claims.
  - The April – August data cover 123 days, not 153: the first claim is 30 Apr.
- **The drift by month.**
  - The drop after August holds: +7.7 SOL a claim in August, against +2.3 to +5.0 in September – November.
  - The study's further slide into November does not hold. On the complete list November is level with or above
    September and October.
  - What keeps rising is the share of claims with someone ahead of our landing: 8 % in August – September, 17 % in
    October, 23 % in November.
- **T2's market gate has to be set again.** It needs 28 first claims in 14 days. That number was set and counted on the
  study's list (22 at midday, 3 Dec). On the complete list, the 14 days to 3 Dec 06:45 hold 32.

**A first look at simple filters.**
- The owner asked for results in 30 minutes, so this ran beside research run 6.
- A second check rebuilt it blind and matched it to the cent (dune/tracks/Q6 and Q6-verify).
- Run 5's corrections change none of its conclusions (Q6/q6_corrected.txt). The numbers below are corrected. The
  shared-account line prices the bots' own coin on every such claim, without the checker's swap to the coin one bot took
  on 3 of them; with that swap it is +3.94 a claim and +1.78 a day.

The results:
- **Claim size.** Every minimum above 0.4 SOL loses, on April – August and on 1 Sep – 2 Dec. Even claims of 0.4–0.6 SOL
  make money on average.
  - A 1 SOL minimum costs 1.39 SOL a day over 1 Sep – 2 Dec.
  - A 0.5–0.6 SOL minimum gains +0.08 a day over the last 28 days, from 3–4 skipped claims: too few to trust.
- **Venue.**
  - Coins already on PumpSwap make about +4.5 SOL a claim over 1 Sep – 2 Dec; bonding-curve coins make about +1.5.
  - The curve coins still add about 3.3 SOL a day, so either venue alone loses.
- **Shared fee accounts** (1 claim in 7 since September, counting only claims where the two rules disagree).
  - The bots' coin makes +5.01 SOL a claim; the last coin pushed makes −0.06.
  - That is +2.26 SOL a day over 1 Sep – 2 Dec, about +0.4 without the best 10 claims.
  - This is the one lever the first look found. It depends on which coin OKTech's sniper buys.

**Next: research run 6** searches the complete list for a filter. It adds new columns, a 200-shuffle check against luck,
coin-level rules that a watcher could feed to OKTech's coin list, and an independent check of every rule (brief in the
session scratchpad, dune/BRIEF_X.md).

## A filter for the claims that make money (research run 6, 3–4 Dec; owner: "you have to find a way to properly filter which claims make money")

**The answer: no filter makes more SOL a day than buying every claim.**
- What matters is which coin we buy when one fee account is fed by several coins.
- Both rule searches and their independent checks agree: each check says "confirmed with corrections". The one rule that
  had passed did not survive its check.

**How it was searched.** Four tracks, and an independent checker for each of the two rule searches. Each checker rebuilt
the work without the track's code. Everything is in the session scratchpad: the brief is dune/BRIEF_X.md, and the work is
in dune/tracks/X0 – X3, X2-verify and X3-verify.
- **X0** sorted every rule by what can run it:
  - tier A: OKTech today;
  - tier B: OKTech plus a watcher that keeps its coin list current;
  - tier C: our own trigger.
- **X1** built 104 facts about each of the 646 claims, all known before the claim.
  - Every signature list ends before the claim transaction.
  - Separate code rebuilt 20 random rows, and they agree.
- **X2** searched 136,868 skip and keep rules.
- **X3** searched:
  - small scores of 2–4 facts, also refitted month by month;
  - risk filters and daily stop rules;
  - the coin choice.
- **The bar a rule had to clear:**
  - it is chosen on April – August only;
  - it then makes more SOL a day than buying every claim, over 1 Sep – 2 Dec and over the last 28 days;
  - it does so under both coin rules and both seller cases (model and mixed);
  - it beats 200 runs of the same search on shuffled results, which show how much luck alone finds.

**Skip and keep rules (X2; the checker confirmed it, with corrections).**
- **The best rule on April – August is luck.** It skips claims from GitHub accounts with the default picture, on coins
  with 47 or more transactions in the day before.
  - It gained 0.17 SOL a day there, then lost 0.03 a day since September (model case).
  - The shuffled searches find rules just as good.
- **What OKTech can run today** (a minimum claim size, or GitHub-matched or famous accounts only; 22 rules): all make less
  than buying every claim. The best, a 0.52 SOL minimum, costs 0.17 SOL a day since September in the model case and
  about nothing in the mixed case.
- **Rules that need our own trigger:** the best loses 0.7 to 1.3 SOL a day since September. It skips a coin that traded
  in the 37 s before the claim and had fewer than 538 transactions that day.
- **Rules that keep only part of the list** halve the income when they keep half the claims. The best keeps claims of
  1.6 SOL+ on coins whose fee goes to one account, and loses 0.8 to 1.8 SOL a day since September.
- **The checker's corrections change the wording, not the answer:**
  - The day's transaction count is unknown on the busiest coins, so the best rule in fact spares them.
  - The GitHub picture was read on 2 Dec, after the claims, so any rule on it needs the picture at the time of the claim.
  - On other reasonable cut points, "young GitHub account and the creator's first coin" beats luck in the mixed case. It
    loses in the model case, so it misses the bar.

**Scores, risk filters and stop rules (X3; the checker confirmed the answer and refuted the one rule that had passed).**
- **The skip rule X3 passed does not hold.** It skipped claims where the coin's creator had launched no earlier coin and
  the GitHub account was at most 31 days old.
  - It never skipped claims whose coin had no creator history in the Dune data, and the young-account ones among those
    did well.
  - The checker read those creators from the chain. With them, the rule gains +0.02 SOL a day since September and loses
    0.22 a day over the last 28 days (model case).
  - It also fails with other reasonable cuts: an account of 90 or 146 days, or the account's age when the coin was made.
  - Its gain is gone without the 5 biggest losers it skips.
  - Its last 28 days turn on one claim. Counted another way, that claim's creator had launched a coin before (it signed
    an earlier coin's launch, which is recorded under another wallet). The rule would then pass again on that period,
    but it still fails the other cuts and the concentration check.
- **Scores refitted month by month:** each month is scored only with a fit on the months before it.
  - The best gains 0.07 SOL a day since September, but loses in the last 28 days under the study's coin rule.
  - As many of them pass as luck alone gives.
- **Risk filters and daily stop rules** cut April – August's worst day and deepest fall, but not September – December's,
  and they cost SOL.
  - For example, stopping for the day at −4 SOL costs 0.20 a day since September.
  - It also turned the last 28 days' worst day from −0.85 into −7.17.

**The coin choice (X3; the checker confirmed it, with smaller numbers).**
- On 60 of the 646 claims, the fee account is fed by several coins and the two coin rules name different coins.
- **Buying the coin that paid the account the most before the claim** (the claim bots' rule) beats buying the last coin
  that paid. Since September, with run 5's corrections:
  - +1.62 SOL a day in the model case [90 % +0.78 to +2.56];
  - +1.34 in the mixed case [+0.57 to +2.23];
  - better on 16 days and worse on 7; a sign-flip chance check gives p 0.0003.
  - These count the 37 claims where both coins have a price. X3's +2.30 / +1.80 counted 6 unpriced coins as 0.
- **How firm it is.** It rests mostly on the biggest differences: without the best 10 it is +0.16 a day (model) and
  +0.03 (mixed). April – August shows only +0.09 a day, on 8 priced claims.
- **Known before our buy?**
  - On all 60, the deciding payment lands at least 3 slots (median 51) before the claim, and the claim transaction
    pushes nothing.
  - A watcher would have to refresh OKTech's coin list within about 15 s to name that coin (44 of the 60 claims; 10 at
    15 minutes).
  - On 8 other claims since September, the claim transaction itself pushes a coin, and the bots buy that one. A list
    holding the biggest earlier payer would buy a different coin there, whose result was not measured. Those 8 carry
    +29.69 SOL of the bots' rule's September – December result.
  - Only our own trigger, reading the claim transaction, copies the bots' rule exactly.

**Corrected levels and day counts.**
- With run 5's corrections, buying every claim with the bots' coin makes +8.33 SOL a day since September and +6.61 over
  the last 28 days in the model case.
- In the mixed case it is about +6.08 and +5.08. That is approximate: the mixed value of a corrected claim moves with its
  model value.
- April – August is counted as 153 days, but only 106 of them hold a claim, and the first claim is on 30 Apr. Its SOL a
  day reads about a fifth lower than per active day. That scales every rule alike and changes no ranking.

**What it means for the plan.**
- claims-10 stays as it is: buy every first claim of 0.4 SOL+, 10 SOL, sold at 20 s, with no filter.
- On fee accounts fed by several coins, buy the coin the claim bots buy.
  - Whether OKTech can do that depends on its answers to questions 34 and 35 in docs/oktech-playbook.md: how ClaimSniper
    ties a claim to a coin, and which coin it buys on such accounts.
  - Our own trigger would do it exactly.
- The repo's claim code needs no change: it reads the coin from the research file (src/snipetech/claims/events.py).
- Still open:
  - the owner's yes for the 0.1 SOL landing test;
  - T2's market gate, set again on the complete list.

## The tip, and where ClaimSniper will land (research run 7, 4 Dec early morning; OKTech's owner: "a higher tip moves it earlier")

Two tracks, each with a checker. Y1 read the chain; Y2 read our own records of OKTech's copies. Y1's checker reported at
about 05:30 UTC (scratch folder, dune/tracks/Y1-verify/VERDICT.md). Y1's data and arithmetic hold: its rows match the
raw blocks, and four of its five numbers reproduce. Two of its readings were wrong: which door the claim bot's earliest
buys came through, and what the cheap buys failed behind. Each correction below says what it replaces.

**What the claim race pays (Y1).** The 319 first social-fee claims of 0.4 SOL+ from 1 September to 3 December, each
claim's block and the next two, every buy of the claim's coin (1,144 buys, landed and failed; the public node; no Dune
credit). The checker found 1,182: Y1's rule dropped 40 buys whose fee a relay paid, paid from wrapped SOL or tiny (none
of them ahead of a claim bot), and kept 2 failed arbitrage transactions that bought another coin.
- A claim bot's landed buy pays a median 0.32 SOL of priority fee and tip (10 % of them under 0.22, 10 % over 1.60; 122
  buys). Corrected from "over 1.50": Y1's reader skipped transfers of 1 SOL or more to landing accounts the repo does not
  list, three of 8GRAFGxf…'s among them (1.15, 1.53 and 2.00 SOL). The claim bot 8GRAFGxf… pays a median 0.42. That is
  about 100 times OKTech's minimum, and it has not come down (0.32, 0.28 to 0.29, 0.42 and 0.42 SOL from September to
  December; November's 0.42 counts the LandX… landing accounts the repo does not list, and is 0.28 without them).
- They pay through several doors at once: Jito bundles, Nozomi, Helius Sender, Astralane and services the repo does not
  list. All 122 of their landed buys used a durable nonce, which lets one buy go out through several doors and land once.
  Each bot has at most one transaction on chain in any claim (192 bot-claim pairs, 192 transactions): only the copy that
  landed is seen.
- A claim bot was the first buyer after the claim in 120 of the 195 claims anyone bought within three blocks.

**Does paying more put a buy first? The chain cannot tell pay from speed.** Corrected ~05:45 UTC from "Mostly not;
arriving first does" after the checker, and ~05:55 from "The chain shows no sign of it, and cannot show that arriving
first decides either" after a review of that correction: across all buyers the bigger payer did land first in 66 % of
pairs, but the biggest payers are also the fastest bots. Of the five checks below, one was wrong, two are weaker than
they read, one moves by a buy and one stands.
- In the crowd, the bigger payer landed first in 66 % of pairs of buys. But the fastest bots are also the biggest
  payers, so the report looked for checks that separate the two:
  - the leader barely sorts its block by fee: neighbouring transactions are in fee order 53.6 % of the time, where 50 %
    is no order at all (reproduced; 52.5 % by the leader's own key, fee per cost unit). But it covers the whole block,
    most of whose transactions never competed, and cannot say how the leader orders buys that arrive together, as in
    the claim race;
  - the same bot paying more does not land earlier (8GRAFGxf…, 87 buys in the claim's block: rank correlation of its fee
    per compute unit with its milliseconds after the claim +0.145, 90 % range −0.035 to +0.32). But its buys through
    Jito, Helius Sender and Astralane set almost no price and land early; among its priority-fee-only buys it is +0.17
    (−0.12 to +0.47, 36 buys), too few to rule out a moderate effect;
  - of the 22 buys that landed ahead of 8GRAFGxf…, 13 paid less or the same (corrected from 14, with the tips counted
    consistently);
  - the top payers that were not first had arrived late: 14 of 20 failed because someone had already bought;
  - **wrong:** "the claim bot's fastest buys are its Jito bundles with almost no priority fee: first after the claim in
    15 of 15, a median 14.9 ms after it, against 21.9 ms through relays and 24.4 ms with a priority fee only". The
    counts reproduce, but its Helius Sender buys landed a median 12.0 ms after the claim (8 of 8 first) and its
    Astralane buys 12.1 ms (6 of 6 first); the 21.9 ms mixed those with the unlisted LandX… accounts (16 buys, 28.4 ms,
    6 failed) and Nozomi (5 buys, 49.3 ms, 2 failed). It was first in 76 of its 78 landed buys in the claim's block
    whatever the door, 33 of its 35 priority-fee-only ones among them. And since only the copy that landed is seen,
    these figures compare different claims and cannot rank the doors. What they support: through Jito, Helius Sender
    or Astralane its buy sat about 12 to 15 ms after the claim, against 24 ms with a priority fee only, and through the
    LandX… accounts or Nozomi later (28.4 and 49.3 ms), on small counts.
- Buys that paid at most 0.0035 SOL and reached the claim's block sat a median 51.4 ms after the claim (10 % of them
  within 10.3 ms, 10 % later than 128.4 ms; 118 buys, 64 landed). But only 118 of the 752 such buys in the three blocks
  reached the claim's block (16 %): all 752 sat a median 287 ms after the claim. Corrected from 52.9 ms (15.0 and 130.4),
  which left out 6 buys whose fee a relay paid and kept 2 arbitrage transactions.
- Of the buys under 0.01 SOL, 56 of 121 failed (46 %), 51 of them on slippage; counted once per sender and claim, 35 of
  98 (36 %). Only 10 of the 51 came after a claim bot's buy: 26 came after another buy of 5 SOL or more, and 15 when no
  buy had landed since the claim (in 4 of their 5 claims someone had bought earlier in the same block, before the claim).
  Corrected from "half failed (58 of 117), 52 of them on slippage: a claim bot's 20 SOL buy had moved the price first".
- If pay did decide the order, being right behind the claim bots would have cost nothing in half the claims and 0.11 SOL
  in three quarters; being ahead of them 0.42 SOL a buy in half the claims and 0.72 in three quarters (0.97 to 1.66 SOL a
  day for the 10 SOL plan, 15 to 25 % of its +6.6). The checker reproduced these exactly.

**What our own OKTech copies say (Y2, checked).** Copies landed in the leader's own block on 65 to 86 % of buys, with a
median of 1 to 2 buyers ahead, at every bid tried from 0.003 to 0.3 SOL. No clean case of a higher tip landing earlier
exists: "20 times the fee" (6 Nov) was 13 times the whole bid, on quiet wallets, with arms of 9 and 4 never paired, and
"13 tipped buys were never first" counted only the very next place. If ClaimSniper reacts like the copy sniper, it lands
in the claim's block on most claims, about 23 to 205 ms after the claim (the checker's correction of 19 to 149 ms: a
place in the block is 0.64 to 0.74 ms, not 0.5), keeping about 34 to 60 % of the front's value: "go", seldom "full
value". In November a claim's block had a median of only 115 transactions after the claim, so a buy 130 places back
misses the claim's block on about half of claims.

**What it changed.**
- The 0.1 SOL landing test runs two tips: 0.05 (the plan's own) for its first 10 buys, OKTech's minimum 0.002 for the next
  10; the outcomes and what each one means were written before the start (docs/live-recipe.md, "The two tips").
- `snipetech claims check` now records each buy's priority fee, compute units, tip and relay (and whether the landed copy
  carried the tip at all), the slot's leader, SOL sent to accounts no relay list names, and the claim bot's own bid. It
  says on how many claims a bot bought at all, apart from T2's count, grades each arm of a test on its own, and sets
  each against the first by the repo's tip rule (`--arm "<UTC>=<name>"`).
- Two questions went to OKTech (38 and 39 in docs/oktech-playbook.md): which way ClaimSniper sends its buy, and whether
  the tip or the priority fee moves it.
- The checker's corrections leave the test as it is. It named the live split of two tips the right way to find out
  whether pay or arrival orders the race, and 0.05 still a fine value: the report's anchor for it, the tip paid by first
  buyers that were not claim bots, is a median 0.033 SOL over 79 claims with the relay-paid buys kept (0.051 over 75 in
  the report).
- The checker also found that the repo read no compute-unit limit or price from version-1 transactions, which carry them
  as message fields: a third of the non-vote transactions in the 319 claim blocks (51,345 of 155,407), and 301 of the 479
  in the newest block read (slot 476,821,123). The fee paid was read right all along. Fixed the same morning
  (src/snipetech/solana/txmeta.py, tested on two of the claim bot's real buys), so `claims check` reads them.
- Not taken: Y1's advice to widen the test's slippage so a buy behind a big buy fills (most cheap buys that failed on
  slippage were behind another big buy, not a claim bot's: 10 of 51). A refused buy still has a place, which is all the
  test measures, and the plan refuses a buy behind a 20 % rise by design.

## The claims since the study, checked on complete trade lists (research run 8, 4 Dec; owner: "keep looking and don't come back until you found a way")

Track R8D scored the plan (claims-10) on every first social fee claim of 0.4 SOL or more after the study's data ended
(2 Dec 08:30 to 4 Dec 11:19 UTC, 2.1 days); a separate checker redid it from its own listing of the claims and its own
arithmetic on each pool's real reserves.

**The answer: about break-even at the landing we can buy, and one claim carries it.**
- 10 first claims (4.7 a day, against 1.9 a day in the study's last four weeks). Confirmed.
- Level with the claim bot (the study's landing, world C, sellers keep their SOL): 6 bought, 2 made money, −0.45 SOL
  (R8D: −1.06; the checker confirms the same 6 buys and 2 winners). First in the next block: +5.22 (R8D +4.67). One
  claim, 3j7Dux6F, makes +10.41; without it both landings lose.
- With other holders' sales competing with ours (the "mixed" case), R8D's −9.98 was refuted: the study's code takes each
  sale's tokens from the price path with the bots removed, not from the tokens really sold. With each seller's real
  tokens: +2.22 level, +6.38 next block. The study's own mixed figures use the same code and need a rerun.
- Earlier landings (behind every trade within 0 to 30 transactions of the claim) would give +13.8 to +16.7 SOL, but the
  bots pay 0.28 to 3.11 SOL a buy for those places, against the 0.0555 the model charges us. Not a landing we can buy.
- Ten claims cannot tell +6 SOL a day from 0: the window sits in the bottom tenth of what the study's last four weeks
  would give, not outside them.

**Two loud findings, confirmed.**
- **A fourth first-or-nothing claim bot**, `4fYFLhTLahrZU6B5sw5GFGGrtyxNXi7pdEHtki7nf3S5`, active since 11 Sep and in no
  list the study used. It bought first on 3 of the 10 claims, 14 to 18 SOL each, ahead of our landing, after which the
  price had already risen 52 to 94 %. It pays 1.6 to 2.5 SOL of priority fee a buy (its "0.18 tip" was a fee of 1 % of
  every buy to another account, n6BTPZCA); after those costs it made about +15 SOL on these claims and lost about 12.8
  on a repeat claim in the same days. Two of the listed bots tried two of its three claims and failed.
- **Dune's PumpSwap trade lists miss every `sell_v2` sale** (PumpSwap's newer sale instruction, since 12 Oct): checked
  trade for trade on six coins (all buys present; 122 of 122 `sell_v2` sales missing around 262 claims, 0 of 853 other
  trades). Missing share of PumpSwap sale SOL: September 0 %, October 37 %, November 81 %, December 68 %. The vendor's
  files match the chain (160 of 160 on one coin). Every PumpSwap claim since mid-October was scored on a price path
  without those sales; on four forward claims the bias goes either way (world A −1.53 complete against +2.15 on Dune's
  lists; world C with real tokens +2.60 against +1.20).

**Two more errors in the claims model (research run 8, unchecked).**
- It decides the venue from the price alone (`p0 >= GRAD`), so a graduated coin that fell below the curve's last price is
  scored as a curve coin: 317 of 365 such claims in R8A's trades were on PumpSwap by GeckoTerminal, whose pools are
  thinner (the model treats them as 1.35 times deeper; at 1 SOL into a coin of 100 SOL market cap, 3.5 % round-trip
  impact instead of 4.8 %).
- It charges a flat 3 % a round trip. pump.fun's PumpSwap fee falls with market cap (about 1.25 % a side under $30k,
  0.8 % at $1-5M, 0.3 % above $5M), so above $1M the model is 1.4 to 2.4 points too harsh.

**What it means.** The plan's profit rests on numbers that must be redone: PumpSwap claims since mid-October on complete
trade lists, the mixed case with real tokens, the venue from the pool itself, and the fee by market cap. Until then the
0.1 SOL test is a landing measurement, not a profit test. Holding coins hours to days before a first claim does not pay
(R8A: all 64 plain rules lose on 19 Sep – 25 Nov).

Files: scratchpad `dune/tracks/R8D/REPORT.md`, `dune/tracks/R8D-check/REPORT.md` (its `chk_*.txt` files),
`dune/tracks/R8A/REPORT.md`, `dune/tracks/R8X/IDEAS.md`.

## Limits

- 48 first claims in 14 days (about 3 a day); minute candles are coarse; GeckoTerminal refuses minute candles older than
  a few months, so older claims could not be priced.
- The coin is the one whose fees were paid into the address just before its first claim; an address fed by several
  coins was tied to the most recent one. Run 5 rebuilt every first claim of 0.4 SOL+ with the claim bots' coin rule:
  see "The claims the study never priced".
- The exact-trade read leaves out the 15 busiest coins.

## What it means

No bot on this signal alone. The money in Jellykit-type coins exists, but it is one coin in about fifty, and a bot that
buys every first claim to catch it pays for the other forty-nine. The scripts and data are in the session's scratchpad
(`claims/`); `part1.py` to `part4.py` redo every step from the public RPC and GeckoTerminal.
