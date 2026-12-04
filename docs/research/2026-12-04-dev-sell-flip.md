# The dev-sell flip on complete trade files: rule or copy? (4 Dec 2026, study DS)

The owner's theory (4 Dec, morning): bots buy right after a coin's creator sells, betting that the team's "main" buy
follows. Run 8 tested it on the first bought files (docs/research/2026-12-04-run-8-what-else-pays.md). Study DS tested
it again on the complete PumpFunData trade files: DS1 the rule on every launch (17 Nov to 4 Dec 15:00 UTC), DS2 the
wallets that trade this way and copying them (1-4 Dec, the days on disk then). Each study had two checkers who rebuilt
its numbers with their own code. Finished about 18:45 UTC.

## The answer

**No. Neither the rule nor copying the wallets that trade this way makes money anywhere OKTech can land. Do not try it
on your wallets.** Every version loses about its fees.

Each version was judged once, on days not used to pick it, after every cost: pump.fun's 1.25 % a side, our own price
impact, and OKTech's 0.0075 SOL a round trip.

| How it would run | Landing | 0.2 SOL: a trade (a day) | 1 SOL: a trade (a day) | Judged on |
|---|---|---|---|---|
| Best rule: the only first-block buyer sells 99 %+, we sell 3 s later (own bot only) | first in next block | −0.0118 (−13) | −0.031 (−33) | 12,804 trades, 0 of 12 days up |
| OKTech Buy-on-Sell (buys when a listed wallet sells), the 30 busiest creators | 1 behind | −0.0136 (−15) | not scored | 12,748 trades, 0 of 12 days up |
| OKTech copy of 1-2 Dec's best list (4cB3hd…, 6ZFYBz…; +24 SOL at 1 SOL on those days), sold at 15 s | 2 behind | −0.0126 (−12) | −0.033 (−32) | 1,405 copies, 3-4 Dec |
| Copies of all 31 such wallets, copy exit | 2 behind | −0.0100 | −0.021 | 57,333 copies, none positive |

- **Free execution still loses.** Before OKTech's fee the rule loses 0.0043 a trade. The copies gain only 1.1-1.6 %,
  less than pump.fun's own 2.47 % round trip. Three rule trades in four lose exactly the fees: nothing happens after the
  sale.
- **The theory mostly does not hold.** On 9 coins in 10, nobody else buys in the block of the creator's sale. A buy of
  1 SOL or more follows within 30 s on only 7 %. haqq6q and FxPeUc make money every day by being first and cheap; this
  pattern is 1-18 % of their first buys, and it made them about nothing.

## How sure: very

- **Confirmed.** Four checkers rebuilt the numbers: DS1's exactly, DS2's within about 1 %. All 16 of DS1's rules lose
  at 0.2 SOL on every judged day, and on 13-16 Nov, days no study had seen (best rule −0.0116). 159 of DS2's variants won
  on the days used to pick them; none won afterwards.
- **Corrected, no sign changes.** DS2's "last 7 days" was only its newer half; over all 64 hours everything still loses.
  DS2 priced holds that ran through a migration at the curve's last price, which flattered its copies. The trade order
  in the files is right 99.79 % of the time, not 99.98 %, and trades go missing in bursts; the rule's loss is known to
  within 0.001 a trade, so this cannot flip it. If the wallet that buys in the create transaction counts as the
  creator, 10 wallets do this as a habit; copying them loses 0.018 per 0.2 SOL.
- **Refuted.** "Nobody can get the place right behind the sale": haqq6q took it 4,930 times; OKTech just cannot choose
  it. "First-block wallets are new for every coin": 85 % of these sales come from wallets seen before, and a Buy-on-Sell
  list of them still loses at every landing. "Our replay matches haqq6q": it beats haqq6q's real trades by 0.7-2.3
  points, so real copies would do worse.
- **Not checked.** Whether our OKTech account has Buy-on-Sell or Signals, and where they would land (never run); how
  other traders react to our buy; coins priced in other tokens (run 9 looks at them). The trade days 6-16 Nov were not on
  disk (the download stopped at its disk floor), and DS2 had only 1-4 Dec.

## Why, and the one lead

**Why.** After a creator sells, the coin usually keeps sliding. Sometimes buyers do follow, after first-block wallets
sell; then the first buyer takes the gain, about 2,300-3,300 SOL over 18 days. 94 % of it went to wallets seen only
once, mostly buying 2 SOL or more and out within seconds, probably the teams themselves. OKTech lands 1-3 buyers later,
where nothing is left.

**The lead (one checker's, in hindsight; nobody has re-checked it).** As the scalper study found, the money is only in
the first place behind the trigger, inside its block, which only a fast bot of our own could take
(docs/own-buyer.md, "The speed test"). The trigger: a first-block wallet that put 2 SOL or more into the launch block
sells within 10 minutes, while the price is at most about 20 % above the launch. First place behind that sale, 0.2 SOL,
sold at 3 s, at our own bot's 0.001 SOL cost: +0.0051 a trade over 7,512 trades (11 of 12 days up). On the unseen
13-16 Nov only +0.0025, and +0.0003 without its best 10 coins. One place later: zero; the next block: −0.0049. 62 % of
that place's profit sits in front of probable team wallets, maybe in the same bundle, out of anyone's reach; in front of
ordinary bots it makes +0.004 to +0.007 a trade, at most about +1 SOL a day, and haqq6q already holds that place on 717
of these sales. It is too small to change the plan: the speed logger's big buys answer the same timing question (does a
transaction reach us while its block is still open), so no trigger was added for it.

**No OKTech settings and no live test.** Nothing survives; DS1's "watch it fire" test (Buy-on-Sell on 30 creators,
0.2 SOL, expected −0.27 SOL) cannot change the answer, since creator sales lose even right behind the sale.

The studies' scripts and per-claim files are in the session's scratchpad (`dune/tracks/DS1`, `DS2`, their checkers and
`DS-SYN`); they were not copied into the repo.
