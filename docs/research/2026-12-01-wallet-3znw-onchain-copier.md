# A wallet that copies the owner's tracked traders inside their own block (1 Dec 2026)

**Question (owner, 1 Dec, about 20:10 UTC):** "3zNWpeRBZY7c5eS5fYboheQP5juPqD525qixxbjiVhEQ this is a wallet you reckon is
THAT fast?"

**Answer: it lands right behind the traders it copies, in the same block, usually with no other buyer in between. It is
not faster at reacting. It keeps a buy waiting in every block, through its own on-chain program. Each attempt names one
coin, the 9 to 14 wallets it copies on that coin, and each wallet's SOL balance a moment before. The buy goes through only
if one of those wallets now holds the coin and its SOL balance has dropped: that wallet bought earlier in the same block.
Almost every attempt fails on purpose and costs about 0.000007 SOL; the 0.003 SOL landing tip is paid only when a buy
goes through. It works because it trades a niche: pump.fun coins priced in tokenized stocks and other tokens that are not
SOL. Only a few such coins are live at a time, so it can keep an attempt waiting for each one. 20 of the 25 wallets it
copies are on the owner's own Axiom list, led by theo side, Decu, Cented, Jijo and Bean Side.**

Read from the public Solana RPC (`api.mainnet-beta.solana.com`) on 1 Dec 2026 between 20:40 and 22:30 UTC. The server
and its tape were destroyed on 26 Nov, so nothing here comes from our own data. The scripts stayed in the session's
scratchpad (`w3z/`); "How it was measured" below says enough to redo them.

## How it works

- **Since at least 10 Oct**, the date of the oldest attempt decoded.
- **Its own program.** Almost every transaction calls `BMofZXeaBSzWWdSnMbnRQNFCabDfziwxMMeS32jKUoyf`. The program's upgrade
  authority is the wallet itself (last deployed at slot 473,364,000, about 24 Nov). In three windows (29 Nov and twice on
  1 Dec) every one of the program's 2,962 transactions was the wallet's, and every failure of the wallet's was in it.
- **Attempts that fail on purpose.** Of its 10,000 transactions between 20:42:15 and 20:47:25 UTC, 9,865 failed (98.65 %),
  each inside the program's first instruction: custom error 7 (9,444), 11 (418) or 10 (3). A failed attempt costs about
  0.000007 SOL (6,021 to 14,185 lamports on 48 sampled). It carries one or two tips of 3,000,000 lamports (0.003 SOL) to
  Helius Sender and to accounts starting `Fa1con`, `noz`, `ste11` and `Sp`, other landing services. A failed transaction
  is thrown away whole and pays only its fee, so no tip is paid: none of the sampled failures paid anyone.
- **Spread over the block.** It sends 4 to 15 attempts into one block at different places in it (for example positions
  7, 76, 159, 234 and 307 of one block), so one of them comes soon after wherever the copied wallet's buy lands.
- **What an attempt carries** (58 of 58 decoded, 10 Oct to 1 Dec). One instruction of the program names one coin (a
  pump.fun bonding curve or a Raydium LaunchLab pool, quoted in a token other than SOL), the accounts to buy it, the
  program's "bought" account for that coin (one byte, so it buys a coin once), and 9 to 14 pairs of (the wallet's
  Token-2022 token account for the coin, the wallet), then the Clock. Its data holds a slot (the landing slot or the next:
  a deadline; error 11 is an attempt that landed after it), each wallet's SOL balance in 0.001 SOL (it matched the balance
  at execution for 726 of 749 wallets that did not set it off), and a one-byte weight per wallet that sizes the copy
  (Megga 20 gives 0.4 times the base amount, Cented 65 gives 1.28, Cupseyy 80 gives 1.58).
- **What sets off a buy.** In 40 of 40 buys a listed wallet's token account for the coin already held tokens, and that
  wallet's SOL balance had fallen 0.66 to 6.06 SOL below the snapshot: it had just bought. In 16 of 16 attempts that
  failed with error 7 or 11, none had. Error 10 is an attempt whose pump.fun buy ran and then failed a later check.
  These meanings are read from the patterns, not from the program's code.
- **Arming a coin.** A small transaction opens an account of the program for a coin it starts watching, with the wallet's
  own token account for the coin; instruction `6` closes it again 40 to 141 blocks later and returns the rent. In the
  five-minute window it armed 28 coins and closed 31.
- **The new transaction format.** The attempts and the buys are version-1 transactions (fee settings in the message, no
  compute-budget instructions). `getTransaction` refuses them unless asked with `maxSupportedTransactionVersion: 1`;
  `solana/rpc.py` already retries with the version the error names, and `extract_from_transaction` and `normalize` decode
  them.
- **Rate.** From about 0.5 attempts a second in quiet half-hours to bursts of 85 to 93; quiet roughly 03:00 to 13:00 UTC.
  Six probes from random blocks over 29 Nov to 1 Dec averaged 13.2 failed attempts a second (median 10.4): about 6 to 8
  SOL a day in fees. (A first estimate of 4 SOL a day used probes anchored on its successful transactions, half of them
  just after a quiet stretch: too low.)
- **Selling.** Plain pump.fun `sell_v3` transactions (legacy format, 0.00005 SOL tip to Helius Sender, about 0.000035
  SOL fee), the first a median 3 blocks after the buy. On ROSCOECOIN (below) each slice was a fifth of what it still held.

## The wallets it copies

From 58 decoded transactions (40 buys and 18 attempts, 10 Oct to 1 Dec). The list stays the same for every attempt on one
coin and changes from coin to coin: 26 different lists, 25 wallets in all. On 1 Dec it changed within one or two minutes.
Names are the owner's own labels in `inbox/2026-11-10-axiom-tracked-wallets.json`; 20 of the 25 are on it.

| wallet | name | lists (of 58) |
|---|---|---|
| `Bi4rd5FH5bYEN8scZ7wevxNZyNmKHdaBcvewdPFxYdLt` | theo side | 58 |
| `4vw54BmAogeRV3vPKWyFet5yf8DTLcREzdSzx4rw9Ud9` | Decu | 57 |
| `CyaE1VxvBrahnPWkqm5VsdCvyS2QmNht2UFrKJHga54o` | Cented | 57 |
| `4BdKaxN8G6ka4GYtQQWk4G4dZRUTX2vQH9GcXdBREFUk` | Jijo | 55 |
| `VJSDW6S74YXR4rRR9P4xwhMvLZJQMhrUb8XMFirUsy1` | Bean Side | 52 |
| `ardinRsN1mNYVeoJWTBsWeYeXvuR9UUDGMsCDKpb6AT` | not on the owner's list | 50 |
| `GijFWw4oNyh9ko3FaZforNsi3jk6wDovARpkKahPD4o5` | Lunar | 44 |
| `831yhv67QpKqLBJjbmw2xoDUeeFHGUx8RnuRj9imeoEs` | Trey | 44 |
| `FAicXNV5FVqtfbpn4Zccs71XcfGeyxBSGbqLDyDJZjke` | radiancebrr | 44 |
| `6DQAGJT7VZPVBsuG4kn3AvpyHCEi7B2RFFvMZdbqQqqP` | Cupseyy | 43 |
| `HSeCG7T2KCTuVAARGXZuxBNZg6pas1EdJdjn7Xyy1ENB` | not on the owner's list | 41 |
| `H31vEBxSJk1nQdUN11qZgZyhScyShhscKhvhZZU3dQoU` | Megga | 32 |
| `CkPFGv2Wv1vwdWjtXioEgb8jhZQfs3eVZez3QCetu7xD` | not on the owner's list | 30 |
| `2fg5QD1eD7rzNNCsvnhmXFm5hqNgwTTG8p7kQ6f3rx6f` | Cupsey New | 29 |
| `6S8GezkxYUfZy9JPtYnanbcZTMB87Wjt1qx3c6ELajKC` | nyhrox | 27 |
| `BQVz7fQ1WsQmSTMY3umdPEPPTm1sdcBcX9sP7o6kPRmB` | Limfork.eth | 27 |
| `8MaVa9kdt3NW4Q5HyNAm1X5LbR8PQRVDc1W8NMVK88D5` | daumeneth | 24 |
| `3BLjRcxWGtR7WRshJ3hL25U3RjWr5Ud98wMcczQqk4Ei` | Seb | 23 |
| `G4ZWrLSqLp5kk8b2KVDafRH3ymv1FvjkpHKiyDbaRp5M` | 1 \| Bean - TIkTok Quant | 22 |
| `BCagckXeMChUKrHEd6fKFA1uiWDtcmCXMsqaheLiUPJd` | dv | 12 |
| `BAr5csYtpWoNpwhUjixX7ZPHXkUciFZzjBp9uNxZXJPh` | JackDuval | 9 |
| `99xnE2zEFi8YhmKDaikc1EvH6ELTQJppnqUwMzmpLXrs` | ColerDevs | 6 |
| `HZXdwRRw27kfpYtTqc7bMfrRgK3LSUaiKDFtqoEihik8` | not on the owner's list | 5 |
| `DVMkhiQe1D8yenuEgsW44NjRn9LfVQjGEpZcez5x7Mff` | not on the owner's list | 3 |
| `Hw5UKBU5k3YudnGwaykj5E8cYUidNMPuEewRRar5Xoc7` | Trench | 1 |

These are well-known public wallets, and the owner's list has 2,630 entries: their being on it does not mean this wallet
uses that list.

## Where it lands

Its 40 buys from 28 Nov to 1 Dec, found through its 174 token accounts of pump.fun coins (the oldest buy in each account's
last 20 transactions).

| | buys |
|---|---|
| after a buy of the same coin by a wallet on that buy's own list | 40 of 40 |
| in the same block as that wallet's buy | 39 (one a block later) |
| other buys between that wallet's buy and its own | none in 16, 1 in 11, 2 in 7, 3 in 4, 4 in 1, 6 in 1 |
| places between the two in the block (29 cases measured) | 4 to 309, median 28 |
| blocks after the coin's launch (26 coins where the launch was found) | 9 to 43 (about 2 to 9 s) |

The wallet whose buy it followed (the last listed buyer before it): Cented 5, Megga 5, theo side 5, JackDuval 5, Decu 4,
`ardinRsN` 3, Trey 2, `HZXdwRRw` 2, `HSeCG7T2` 2, Seb 2, daumeneth 2, radiancebrr 1, Bean Side 1, Cupseyy 1. That wallet
held the coin when its buy started in 40 of 40. It is not a launch sniper: the other 14 coins had more than 1,000
transactions before its buy.

Example: ROSCOECOIN (`2SRUstdV…pump`, quoted in Tesla xStock) launched at 20:45:14 UTC 1 Dec. Cented bought 27 blocks
later at position 351 of block 476,304,733; this wallet bought 1.106 TSLAx of it at position 364 of the same block, no
trade between. It sold everything in 9 slices over the next 82 blocks (about 18 seconds) for 1.492 TSLAx: +35 % before
pump.fun's fees, +30 % after them (1.95 % a side on this coin).

A block lasted about 0.215 s that day (1,444 blocks in 310 s of the wallet's own signatures), not the 0.4 s the first
version of this note used; every time here is at 0.215 s a block (corrected 2 Dec).

## What it makes

All 40 positions were sold in full (tokens sold equal tokens bought, coin by coin).

- In each coin's own quote token, after pump.fun's fees (1.25 or 1.95 % a side; 0.3 or 1 % on routed buys), read from the
  wallet's own token balances: median +2.5 %, mean +11.3 %, 22 of 40 winners, from −38 % to +92 %. Before the fees it is
  +6.2 % and +14.5 %: a trade's `quote` is the amount before fees (`models.py`), so the fee has to be added to a buy and
  taken off a sell.
- First sell a median 3 blocks after the buy (about 0.6 s); out after a median of 84 blocks (about 18 s).
- In SOL, over the three days the 40 buys span (28 Nov 17:23 to 1 Dec 20:45 UTC): about 191 SOL put in (a median buy of
  5 SOL), about +26 SOL made before costs. 22 buys were paid from its stock-token holdings, 15 in SOL routed through
  PumpSwap or Jupiter, 3 with 450 USDC each; it swaps the routed token back about 3 s after its last sell. The 9 coins
  quoted in memecoins lost 2.4 SOL (28.0 SOL in, 25.6 back); valuing them at 1 Dec prices is wrong, as TikTok Coin was 48
  to 60 times its 1 Dec price when they traded. The stock tokens were within 0.94 to 1.14 times their 1 Dec prices.
- Five trades made 86 % of it: TTWO +6.1, DJT +4.9, `A7bdiY…` +4.6, SPCX +3.4 and ANT +3.4 SOL. Forty trades is a thin
  base for a result this concentrated.
- Costs: 0.24 SOL of tips and fees on those trades (34 of the 40 buys paid two 0.003 SOL tips). The failed attempts cost
  about 6 to 8 SOL a day (above), 19 to 25 SOL over the three days, but they also serve the trades below that were not
  measured. On what was measured, no clear profit or loss after the attempts.
- Its SOL balance, read on 20 days of November, stayed between 3.8 and 13.3 SOL with no trend; it held 1,897 USDC on 1 Dec.

Not measured: 54 more positions on coins whose address does not end in "pump" (the one checked is a LaunchLab coin quoted
in BONK, bought with 5 SOL through the same program), and anything before 28 Nov. Every bought position keeps 10 raw
units of the coin, so closed accounts hide little.

## Only coins priced in something other than SOL

- **The 40 buys** (all pump.fun curves, each checked against the curve's own quote mint on chain): 19 in Backpack
  Securities stocks (SpaceX 9, DJT 2, Take-Two 2, and Chewy, Cypherpunk, Anthropic, Bloom Energy, Reddit and the iShares
  South Korea fund once each), 5 in xStocks (Tesla 3, Coinbase 2), 1 in OpenAI PreStocks, 2 in PUMP, 9 in memecoins
  (TikTok Coin 6, Artcoin 2, Winstoncoin 1) and 4 in hSOL, WBTC, ZEC and HYPE. None in SOL. 25 were paid from tokens it
  already held; 15 paid 2 to 5 SOL, swapped into the quote token in the same transaction.
- **The attempts.** 32 failed attempts sampled across the window aimed at 21 pools, 13 pump.fun curves and 8 LaunchLab
  pools, none quoted in SOL (Tesla xStock in 22 of the 32; also SpaceX, NVIDIA xStock, STONK, HIMS, OpenAI and HYPE).
- **A short list at any moment.** It arms a coin for 40 to 141 blocks (9 to 30 seconds) and then drops it. In the five
  minutes it armed 28 coins (none quoted in SOL), 4 to 12 a minute, and never more than 5 at once. That is what makes a
  waiting attempt for every coin affordable.
- **40 is a floor.** The search went through token accounts of coins whose address ends in "pump"; 7 of the 13 curve
  targets sampled do not, and 8 of the 21 targets are LaunchLab pools.

## What it means for us

- This is the landing our paper said pays: right behind the leader, in the leader's own block. The leader profiles of
  12 Nov (`2026-11-12-leader-profiles.md`) found that copies of these same wallets pay only from the first place behind
  them (+0.037 SOL a 2 SOL copy first, −0.068 two back). This wallet is first behind the leader in 16 of 40 and at most
  two back in 34, by already being in the block, not by out-bidding.
- OKTech cannot do it: it sends a copy after it has seen the leader's trade. Our own buyer (`snipetech buy`) cannot
  either. It would need an on-chain program that holds the check, a sender that keeps attempts in every block, and a
  short list of coins to watch, because a transaction must name its coin before it is sent. This wallet arms 4 to 12
  coins a minute. On 12 Nov our tape saw about 42,000 coins a day, about 29 a minute
  (`2026-11-12-finding-winners.md`): arming those the same way would multiply the attempts, and their cost, several
  times, against more competition.
- Copying this wallet itself is pointless: a copy lands behind it, and it starts selling 3 blocks after it buys.
- As a newcomer with the same method (2 Dec, `2026-12-02-other-ways-to-make-money.md`): three more on-chain copiers name
  the same leaders, this wallet wins most first places, and second place loses. Central estimate for a fifth entrant:
  about −85 SOL a month (−210 to +190) after 9 to 13 developer-weeks. First check, for free, this wallet's own full
  profit over two weeks.
- The tape never recorded failed transactions ("What the tape cannot show" in `2026-11-12-winning-bots.md`), so a
  strategy like this one was invisible to our research. The same-block bots of 10 Nov (`2026-11-10-same-block.md`,
  `2026-11-10-three-bots.md`) may land the same way.

## How it was measured

1. `getSignaturesForAddress` on the wallet (10 pages of 1,000) and on its program; `getTransaction` with
   `maxSupportedTransactionVersion: 1` on the successful ones and on 30 failed ones.
2. `getTokenAccountsByOwner` (both token programs) for its holdings; `getSignaturesForAddress` (limit 20) on each of the
   174 token accounts of pump.fun coins, and the oldest buy by the wallet among each account's transactions.
3. For each buy: `getSignaturesForAddress` on the coin's mint before the buy (limit 1,000; the oldest is the launch when
   fewer), then the transactions on that mint within two blocks before the buy, decoded with `normalize(..., foreign=True)`
   (trades quoted in another token come out in `.foreign`).
4. Its sells of each coin from the same token account's transactions; prices from Jupiter's `price/v3`.
5. Five independent checks, one per claim (how it works, the lists, the landing, the returns, the coins), each told to
   refute it against the same raw data and up to 40 more RPC calls. All five came back "partly" or "confirmed"; what
   they changed is below and is already in the text above.

## What the independent checks changed

- **How it works (partly).** Confirmed: the authority, the sole signer, the 98.65 % failures inside the first
  instruction, no tip paid on a failure. Corrected: a failed transaction is thrown away whole, so where the tip sits in it
  does not matter; a failed attempt costs about 0.0000072 SOL; and the daily cost of the attempts is 6 to 8 SOL, not 4,
  because the first probes were anchored on successful transactions, half of them just after a quiet stretch.
- **The lists (partly).** The account after each wallet in the first reading was the next wallet's token account: each
  wallet comes right after its own. That gave the trigger (the wallet holds the coin and its SOL balance fell below the
  snapshot), the deadline, the per-wallet size weight and the "bought" account. The list is not fixed: 26 lists, 25
  wallets.
- **The landing (partly).** "34 of 40 right after a listed wallet" mixed two rules. With each buy's own list throughout:
  40 of 40 after a listed wallet's buy, none between in 16, at most 2 in 34. Nine buys re-checked on chain matched.
- **The returns (partly).** Returns were before pump.fun's fees; after them the median is +2.5 %. Valuing every trade at
  1 Dec prices was wrong for the 9 memecoin-quoted ones (−2.4 SOL, not +$3). The costs are 0.24 SOL, not 0.14. In SOL:
  +26 on 191, five trades 86 % of it.
- **The coins (confirmed).** Every coin bought, attempted or armed is priced in a token other than SOL; 40 buys is a
  floor.
