# Other ways to make money (2 Dec 2026)

**Question (owner, 2 Dec, about 09:00 UTC):** "is there anything else we could do to make money"

**Answer: nothing found makes reliable money without someone watching it. Two leads are real but unproven: the
same-block copier of the 1 Dec study and a paid seat behind the big wallets. A free check comes before any spending on
either. Selling the tools (a fee-taking trading service) is the one part of this market that has reliably paid, but the
market has shrunk by nine tenths and a newcomer working alone would most likely lose money in year one. Idle SOL can
earn about 5 % a year staked.**

Four studies ran in parallel on 2 Dec, each told to ground every number in our record, the chain or a cited source:
our own record (the roadmap, the live tests, the research index), the same-block copier as a newcomer (on the 1 Dec data
and the public RPC), a fee business (DefiLlama and press), and other legitimate angles (web). The server is gone, so
none of this uses our tape. Prices: SOL about $72 to $73 on 2 Dec.

## What was already tried

From 5 to 26 Nov the project tried about 23 families of ways to make money on pump.fun. Every kind of launch snipe
loses when it is bought a block after the launch (−0.0098 SOL a 0.2 SOL trade over 152,171 trades). Every simple copy
loses at OKTech's landing, 1 to 3 buyers behind the leader. Bigger bids did not buy the place, and bigger sizes made it
worse. The one rule still positive on paper (Cented's, Decu's and Yugi's buys of 2 SOL or more, +0.0195 SOL a 1 SOL
copy) was about flat live at 0.2 SOL; its bigger runs lost about 3.7 SOL. Details: `roadmap.md` (24 Nov, 18:30) and
`live-recipe.md`.

## The leads, ranked

| | what it would make | what it costs | evidence | verdict |
|---|---|---|---|---|
| 1. Stake idle SOL (liquid staking: JitoSOL, INF, JupSOL…) | 4.8-5.5 % a year in SOL | one transaction | DefiLlama yields, 2 Dec | do it; not a business |
| 2. Same-block copier, as a newcomer | central −85 SOL a month (−210 to +190) | 9-13 developer-weeks, 20-80 SOL, 6-8 SOL a day of attempts | 40 trades of the incumbent, 3 days | do not build; check the incumbent first, free |
| 3. A paid seat behind the big wallets (Inertia) | paper: +0.69 SOL a 6 SOL copy one place behind Cented | the owner's ID (KYC), at least 45 % of the profit, a server | paper only, 23 Nov | untested; ask before paying |
| 4. Sell the tools (a fee-taking trading service) | $0-2,400 a month for a newcomer alone | $25k-90k of lawyer and security review; users' keys at risk | DefiLlama, Nov 2026 | not without a partner who brings traders |
| 5. A tokenized-stock pool position (Raydium or Orca, wide range) | −$70 to +$900 a year on 10-50 SOL | 5-20 SOL changed into USDC and the stock token | Bitquery, 4 weeks | a four-week test at most |

### 2. The same-block copier, as a newcomer

The 1 Dec study (`2026-12-01-wallet-3znw-onchain-copier.md`) found a wallet that lands right behind the big wallets by
keeping a conditional buy in every block, on coins priced in tokens other than SOL. As a second entrant:

- **Niche:** about 3,500 coins armed a day (2,700 on the median probe), but only about 30 triggers a day, a listed
  wallet buying an armed coin.
- **Competition:** the incumbent was the first outside buyer in 28 of its 40 measured trades (counting the leaders' own
  companion wallets as the leader). Three more on-chain copiers name the same leaders (`J3u38yts`, `3KspVijg`,
  `7cJfdpYK`); `J3u38yts` was first in 4 of the 40.
- **Value of a won trigger:** at 2 SOL a copy +0.22 to +0.30 SOL on average. Second place, right behind the incumbent's
  buy (which lifts the price a median 17 %), loses a median 7 to 12 %.
- **Arithmetic:** winning every first place at 2 SOL makes 6.6 to 9.0 SOL a day against 6 to 8 SOL of attempts: about
  break-even. Winning a third to a half of them: central −2.8 SOL a day, about −85 SOL a month.
- **Build:** an on-chain program, a sender, launch arming, watch lists and an exit: 9 to 13 weeks for one experienced
  Solana developer. A fee bug repeats on about a million attempts a day.
- **Cheapest test, in order:** (1) measure the incumbent's full profit over 7 to 14 days from public data, about a day
  of work and no money: go on only if it clearly nets well above +5 SOL a day after its attempts; (2) a paper replay of
  the trigger over every non-SOL launch; (3) a check-only program that never buys; (4) 0.2 SOL copies on one or two
  leaders inside the standing yes.

A correction to the 1 Dec study: a block lasted about 0.215 s that day, not 0.4 s (fixed there).

### 3. A paid seat behind the big wallets

`roadmap.md` (23 Nov, 21:15 and 22:05; 24 Nov, 03:00): on paper at 6 SOL a copy right behind the leader, Cented +1.90 a
copy (353 copies in the week), Decu +1.68, theo side +1.03. Lunar already fills the very next place behind Axiom users,
so one place back is the realistic case: Cented +0.69 a copy. Inertia answered the owner: it takes at least 45 % of the
profit and needs KYC. Never tested. A free first step: ask OKTech question 30 (`oktech-playbook.md` § 4): can a copy
ride in the bundle that carries the copied wallet's own buy? A yes would be a seat through the service we already use.

### 4. Selling the tools

DefiLlama (read 2 Dec 2026), Solana trading apps and bots:

- Fees fell from $288.6M in Jan 2025 to $25.1M in Nov 2026 (−91 %). Axiom 55 %, Fomo 20 %, pump.fun's Terminal 12 %,
  GMGN 10 %: four firms 97 %. 28 of 53 listed apps earned under $1,000 in the last 30 days.
- Axiom: $14.07M of fees in Nov 2026, $6.58M kept after cashback and referrals (53 % paid back); $799.3M all-time.
- Small entrants (Nova, TradeWiz, Maxbid, Telemetry, copyfomo) peaked in their first months and shrank; only funded or
  bought ones kept growing (Fomo, over $90M raised; Padre, bought by pump.fun).

Worked example at 1 % a side, 40 % paid back, $72 a SOL:

| user volume | fees a month | after payback and running costs | traders needed (15-20 SOL a day each) |
|---|---|---|---|
| 100 SOL a day | 30 SOL ($2,170) | about $700 | 5-7 |
| 1,000 SOL a day | 300 SOL ($21,700) | about $10,000 | 50-70 |
| 10,000 SOL a day | 3,000 SOL ($216,800) | about $118,000 | 500-700 |

A newcomer alone, on another company's page and extension: a dozen to a few dozen daily traders, 50 to 300 SOL a day,
$0 to $2,400 a month after costs, and a loss in year one once a lawyer and a security review ($25k-90k) are paid.

Risks: holding users' private keys (Bloom: about $947k drained from users' wallets on 26 Oct 2026; DEXX: $21-30M in Nov
2024); US money-transmission law where a service has custody of users' assets; the EU's MiCA licence since 1 Jul 2026;
the host page or the extension's owner can block or remove it; fees must be shown before every trade. It is not passive.

### 5. Smaller and passive

- **Staking:** 4.8-5.5 % a year (JitoSOL 4.76 %, INF 5.21 %, pSOL 5.48 %); 0.5-2.7 SOL a year on 10-50 SOL. It does not
  protect against SOL's price (−48 % in a year).
- **Lending USDC:** 4-11 % a year (Jupiter Lend, Kamino), for money taken out of SOL; smart-contract risk (Drift lost
  about $285M on 1 Apr 2026).
- **A tokenized-stock pool position:** Bitquery (14 Oct-10 Nov 2026) measured all liquidity providers together at +11 %
  a year on Raydium's concentrated pools and +24 % on Orca, but −37 % on Meteora and −6 % across all 656 such pools; a
  wide range left alone beat a tight one. Only where holding xStocks is allowed (not the US, Canada, the UK or
  Australia), and it swaps SOL exposure for US-stock exposure.
- **Not worth it for us:** referral income (needs an audience), selling tools or alerts (crowded, free elsewhere),
  hackathons and bounties (low odds), launching a coin for something real (needs a product or an audience; curve
  creator fees average about $10 a coin), pump.fun callout rewards (median $13 a wallet), airdrops, liquidity in
  memecoin pools (losing), arbitrage (professionals take it within a minute).
- **Restarting OKTech copying:** the 1 SOL day of the best paper rule still waits for the owner's yes; the record
  expects 1 to 2 SOL a day with losing days, and it needs a rebuilt server. Its live runs so far were flat or losing.

pump.fun's fee page (updated 30 Nov 2026) now lists a "Block0" fee on trades in a coin's creation block, 0 % today: it is
getting ready to charge launch-block snipes.

## Excluded

Anything that deceives or harms other traders: rug pulls and dev dumps; bundled launches that hide who holds the supply;
sandwiching other people's swaps; wash trading and volume bots, including farming referrals, cashback or callouts with
our own trades; copycat or mass launches to farm creator fees; paid or undisclosed shilling and calling coins we hold;
selling signals while trading ahead of subscribers, or bait wallets that lure copy traders; many wallets posing as many
users for airdrops or referral matches; fake fee claims or takeovers; selling "guaranteed profit" bots from paper
results. Also excluded: sending a coin's dust to the copiers' listed wallets to set off their buys.

## What to do

1. Stake the SOL that is not trading.
2. Spend nothing on servers or agents until a test shows an edge that pays for them.
3. The free checks first: the incumbent copier's two-week profit from public data, and OKTech's question 30.
4. Build or buy (the copier, a seat, a fee service) only if those checks pass, and only with the owner's yes for that
   step.

## Sources

- Our record: `roadmap.md`, `live-recipe.md`, `research/README.md`, `autopilot.md` STATE paragraphs.
- The copier: `2026-12-01-wallet-3znw-onchain-copier.md`; the newcomer study's scripts and data in the session's
  scratchpad (`money/copier/`).
- DefiLlama fees: https://defillama.com/fees, https://defillama.com/protocol/axiom and the protocol pages named above
  (read 2 Dec 2026); The Block, 25 May 2025 (Axiom's fee tiers); Fortune, 22 Jun 2026 (Fomo); Cointelegraph, 24 Oct 2025
  (Padre bought by pump.fun).
- Risks: investingLive (Bloom, Oct 2026); Cointelegraph, 29 Nov 2024 (DEXX); The Block, 21 Aug 2025 (DOJ on custody);
  ESMA statement of 17 Apr 2026 (MiCA transitional periods).
- Yields: https://yields.llama.fi/pools (2 Dec 2026); Bitquery,
  https://bitquery.io/investigations/tokenized-stocks-liquidity-pools-lp-returns (Nov 2026); pump.fun fees,
  https://pump.fun/docs/fees (updated 30 Nov 2026).
