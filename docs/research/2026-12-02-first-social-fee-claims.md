# First social fee claims as a buy signal (2 Dec 2026)

**Question (owner, 2 Dec, about 10:50 UTC):** "nah we need a bot like bro fee claims are genny sometimes", with the example
Jellykit (`As3rxG4S3zAfWiKfxdJmZNP2YERkif94yio9MZ7Jpump`).

**Answer: they are genuine sometimes, but a bot that buys them loses money. Of the 48 accounts whose first claim fell in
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
bound to this repository), so followers and stars were not read.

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

## Limits

- 48 first claims in 14 days (about 3 a day); minute candles are coarse; GeckoTerminal refuses minute candles older than
  a few months, so older claims could not be priced.
- The coin is the one whose fees were paid into the address just before its first claim; an address fed by several
  coins was tied to the most recent one.
- The exact-trade read leaves out the 15 busiest coins.

## What it means

No bot on this signal alone. The money in Jellykit-type coins exists, but it is one coin in about fifty, and a bot that
buys every first claim to catch it pays for the other forty-nine. The scripts and data are in the session's scratchpad
(`claims/`); `part1.py` to `part4.py` redo every step from the public RPC and GeckoTerminal.
