# Our own buyer: `snipetech buy` (23 Nov 2026)

**Where it stands.** The repo can now build, sign and price a pump.fun buy of its own, and send it to Jito as a bundle.
Until now every buy was OKTech's. Everything here is checked on recorded mainnet transactions and a fake chain only.
Nothing has been sent. No live test has run yet. The server's job list does not run it, and the agents cannot start it.
A review of 23 Nov found 28 problems; all are fixed and each has a test (the list is at the end).

**Why it matters.** The place right behind a big wallet's buy is the one that pays on paper (docs/roadmap.md, 23 Nov).
Order-flow networks sell that place as a seat: they hand the buyer the leader's signed transaction before it lands.
OKTech cannot use a seat, because it only reacts to buys that have already landed. This buyer can.

**4 Dec: the speed test.** Can a bot of our own take that place without a seat, by reacting fast enough? The first
condition is that the big buy reaches us while its block is still being made. `snipetech doctor --trigger-latency`
measures exactly that, sends nothing and costs nothing (section "The speed test" below).

## The speed test (4 Dec 2026): does a big buy reach us while its block is still open?

**Why.** The scalper study of 4 Dec (docs/research/2026-12-04-run-8-what-else-pays.md) found the scalpers' money in
the place right behind a big buy, inside that buy's own block. OKTech cannot take that place: it reacts to buys that
have already landed. A bot of our own, on a fast server, might. It is not a given: the check of 24 Nov ("Not done
yet", below) found the fastest reacting wallets a median 42-58 places behind big wallets' buys (corrected 4 Dec 22:05:
in crowded blocks the first outside trade after the leader's run lands a median 30 transactions after the big buy, IQR
13-47, 7 % of the block, about 16 ms; study FB3, 40 blocks read from a public node; the two samples differ). Before any server time
or SOL goes into such a bot, this step measures its first condition on our own machine.

**How to run it.** A list of leaders, if there is one, goes to the server first: `snipetech remote put leaders.txt`
puts it in `inputs/` of the data folder, where jobs run. On the server: `snipetech doctor --trigger-latency 86400 [--min-sol 1] [--wallets
inputs/leaders.txt] [--margin-ms 50]`. From a checkout: `snipetech remote run doctor --trigger-latency 86400 ...`. Its
job limit is its seconds and 10 minutes (`--timeout` still wins), and a doctor job holds no deploy back. It listens on
LaserStream at the "processed" level to pump.fun's bonding curve program and to the claim authority, which co-signs
every social fee claim. (Listening to the fee program would also bring every PumpSwap trade, which holds no trigger and
only loads the machine.)

**Which road to send by (added 4 Dec ~21:30 UTC).** The margin a buy needs is the big buy's trip to us plus our buy's
trip back, and that trip starts at the place we send to. `snipetech doctor --send-paths 5` (from a checkout: `snipetech
remote run doctor --send-paths 5`) measures the first leg of it from the machine it runs on. It asks each Jito block
engine (Amsterdam, Frankfurt, New York, Tokyo, Salt Lake City) for its tip accounts, at the address the buy command
sends its bundles to, and pings each Helius Sender region and Sender's global address. It sends no transaction. Every
place is asked once a round, five rounds, a second apart (a block engine answers one request a second from one
address); a round takes about a second when every place answers. It prints, per place, `first_ms` (the first good
answer that had to set up a connection), `warm_ms` (the spread of the good answers on a connection already open, which
is what a sender that stays connected pays), `reconnects` (connections it had to open after the first) and any errors;
then `nearest_jito`, the region to give `snipetech buy --region`, and `nearest_sender`, each the place with the lowest
warm median. Which answers are warm the connection itself says (httpx's own trace), never the round: a first round that
failed, a place that closes its connections, or connections dropped while another place hung would otherwise pass a
handshake off as the road. The probe's own client keeps idle connections open and gives up on a request after 3 s.
(Corrected 4 Dec ~22:45 UTC, from a code review: until then every answer after the first round counted as warm, and
the client dropped connections left idle 5 s, which one place hanging to its 10 s limit did to all the others.) A place
none of whose requests got a good answer is never named nearest. Run it before the speed test's day, on the same
machine. What it does not say: how long a block engine or Sender then takes to pass the buy on to the leader. The
Sender addresses follow Helius's documentation; they could not be tried from the session's machine, whose network
refuses those hosts. A wrong one would most likely show up as errors, but a Sender ping is judged by its status alone,
so an address where something else answers 200 would pass as a time. (Corrected 4 Dec: this page said never.)

**What the winners of the place do (study FB3, 4 Dec, its data checked at ~23:00 UTC; 40 crowded blocks read from a
public node).** The wallet that won the first place after a big buy's run paid a median 0.0011 SOL in priority fee and
tips (IQR 0.0002-0.0018; 0.0016 counting SOL sent to accounts our tip table does not know), usually less than the big
buy it followed. That bid was the highest among the coin's later landed transactions in only 14 of the 40 blocks, so
it is a floor, not the price that wins the place. The usual setup: a compute-unit price around 2 million
micro-lamports and a tip of about 0.001 SOL to Helius Sender, Astralane, Jito or Nozomi. 24 of the 40 used a durable
nonce, which lets one buy go down several services at once, each copy with that service's tip, while only one copy can
land. The winner landed a median 30 transactions (IQR 13-47) after the big buy: about 16 ms of a 214 ms slot (IQR
6-27 ms; within 10 ms in 16 of the 40 blocks, within 5 ms in 7). A median 13.5 other transactions naming the coin
failed in each of those blocks (corrected: this page said they were all buys; 280 of the 1,098 visibly were). A failed
one costs only its fee, about 0.00001 SOL, because its tips roll back: losing the race costs speed, not SOL. Our buyer
does none of this yet: it sends one Jito bundle to one
region. Six of the 40 winners had the big buy's exact fee setup: probably the leader's own second wallet, a place no
copy can take.

Every trigger becomes one line of `speed/trigger-latency-<time>.jsonl`. It is not in `jobs/`, because the job tools read
every .json file there as a job. The summary goes to `<that file>.summary.json` every minute, at every drop of the
stream and at the end, and is printed at the end. The minute's summary is built on a separate thread from a copy of
the counts, so the stream waits for it a few ms at a time at most (Python switches threads every 5 ms), never the whole
build. (Added 4 Dec ~22:45 UTC, from a code review: built in line,
at a day's 100,000 triggers it held the stream about 0.6 s a minute, and the updates read meanwhile were stamped late:
the very times the log measures.) A minute's summary that cannot be written goes into the run's `errors`; it is no
drop of the stream. Only the end's summary says `"done": true`, and that says only that
the run reached its end. `secs_down` says how many of its seconds the stream was down: from the start, and from each
drop, to the next update a stream delivered. A day with hours down gives a verdict that many hours short. For a run cut
short, `secs` against `secs_asked` shows how far it got. A dropped stream is opened again; `reconnects` counts the
tries. (Corrected 4 Dec ~20:00 UTC: this page first said `secs` was the time listened. It counted the time down too.)

The time left needs the steps inside a slot (its first shred, its completion). These come only if LaserStream sends
them, which is not checked yet. So if no first shred has come after 5 minutes, the run stops with an error that says
so, instead of listening a whole day for nothing. That covers a feed without those steps, and one that sends nothing
at all (a refused key, say). The summary counts the first shreds (`first_shreds`).

**What a trigger is.** A buy on a bonding curve of `--min-sol` SOL or more (fees included), or a social fee claim of
any size.

**What each line says.**
- `ms_left`: how many milliseconds its block still had when the trigger reached us. It runs to whichever reached us
  first: the next slot's first piece (its first shred) or its own slot's completion. Below zero: too late for its
  block. What "in time" needs is under "What the margin must cover". The first shred of a later slot does not count:
  it comes a slot or more late when the next slot was skipped, or when a drop of the stream lost the next one's. With
  neither known, `ms_left` is empty.
- `ms_to_next_shred` (with `next_shred_slot`) and `ms_before_completed`: the two times `ms_left` is taken from.
- `ms_after_first_shred`: how far into its own slot it came.
- `index` and `block_txs`: its place in the block, and the block's size.
- `behind` and `behind_signers`: how many landed transactions of the same coin stood behind it in that block, and from
  how many fee payers other than its own. Above zero: someone did land right behind it.
- `first_behind` (added 4 Dec ~21:15 UTC; ten since ~22:45, three before): the first ten of those, in block order.
  Each gives its `index`, its `gap` (transactions of any kind between the trigger and it; 0 is right behind), its fee
  `payer`, and what it paid for the place:
  - `priority`: its fee above 5,000 lamports a signature;
  - `tip` and `tip_to`: lamports sent to a known landing service's tip account (Jito, Astralane, Nozomi, Helius Sender,
    bloXroute), and which, counted also when its own program pays them (an inner instruction);
  - `paid_other`: the other SOL its signers sent by plain transfer, as [address, lamports], to accounts that are no
    signer, no listed tip account and none of pump.fun's own instruction (the curve, pump's fee, the creator's share,
    wrapped SOL): an unlisted service's tip or a trading platform's fee, the addresses say which (the tape's own reader
    picks them, `tx.extract_from_transaction`);
  - `cu_price` and `cu_limit`: its compute budget, from its compute-budget instructions or, in the newer transaction
    format (version 1), from the transaction's own settings; None when it sets none;
  - `nonce`: it was sent on a durable nonce (one buy can then go down several services at once, each copy with that
    service's tip, and only one copy can land);
  - `sol`: what its fee payer spent besides the fee, the tips and `paid_other`: a buy's size, roughly; below zero it
    took SOL in, a sale into the trigger;
  - `same_setup`: whether that is the trigger's own fee setup (study FB3's test of one operator: the same tip
    services, a priority fee and a compute price each within 2 %): probably the leader's own second wallet or a launch
    bundle, a place no copy can take. None when the trigger paid nothing to be known by.

  The trigger's own `bid` is in its line too. A follower that reached us before its trigger is named with its bid None:
  the logger reads bids only for transactions after a trigger it holds. (Corrected 4 Dec ~22:45 UTC, from study FB3
  and a code review: until then a tip to an account the list lacks, or paid from inside a program, read as 0 and was
  added to `sol`, and version-1 transactions read no compute budget.)
- `listed`: its buyer (or fee payer) is on the `--wallets` list.
- `dead`: it sat on a fork that died (written, never counted). None: its slot never settled while the logger listened.
- `wall` and `sent_at`: our clock and LaserStream's own stamp, to join the lines with other records.

**The verdict (the stop rule).** Go when at least half the triggers reached us with more than `--margin-ms` left in
their block. Stop when fewer did. Either way, only when the timed triggers come from at least 30 different blocks
(`slots`), and the 95 % range of the share (`share_low` to `share_high`) lies wholly on that side of a half. Triggers in
one block share that block's end, so they are about one look, not several. Otherwise `go` is empty: not sure yet. A day
of every 1 SOL buy gives thousands, so the verdict is clear unless the share is within a few points of a half. A short
wallet list may give too few: the three leaders of the copy test (Cupseyy, Gake Side, Cooker) together made 41-104
buys of 1 SOL or more a day on 1-3 Dec, each in its own block. The triggers are the listed wallets' buys when a list is given, else every
buy; claims are timed but never part of the verdict. The summary also gives the shares with more than 0, 50, 100 and
200 ms left. (Corrected 4 Dec ~20:00 UTC: until then four buys in time were enough for a go, even four in one block.)

**What the margin must cover.** The trigger and the end of its block travel the same way from the leader to us, so
those trips cancel: `ms_left` is about the time the leader still had once it had made the trigger, less the time the
feed's node took to run it. It is not the time left when we saw it. By then, the leader has already used up the trip
from it to the feed and from the feed to us, and our buy still needs the trip back to the leader. So a buy is in time
only when `ms_left` is more than both trips plus the time to decide. That is about 30-50 ms for a leader near Frankfurt
(the default is 50), and 150 ms or more for a leader in Asia or America. Leaders change every few slots, so the shares
at 100 and 200 ms matter as much as the verdict.

**The price of the place (added 4 Dec ~21:15 UTC).** For the buys the verdict is about, the summary's `front` takes,
for each buy, its first follower without the buy's own fee setup (`same_setup` not true): the first wallet of the
place a bot of our own would race for. It says how often there was one (`with_follower`) and stood within 0, 2 and 10
transactions (`first_gap_le`); the spread of its priority fee (`first_priority`, lamports); the spread of its tip over
the followers whose tip went to a listed service (`first_tip`), with their share (`first_tip_found`: a tip the list
does not know is no tip of 0) and the services (`first_tip_to`); the share that paid other accounts
(`first_paid_other`), the spread of those sums (`first_paid_other_lamports`) and the ten accounts paid most often
(`first_paid_other_to`), so the day's unlisted tip accounts can be read off it; the share on a durable nonce
(`first_nonce`); and the ten fee payers that took the place most often (`first_payers`). `front_any` gives the same
from the first follower of any kind. (Corrected 4 Dec ~22:45 UTC, from a code review: `front` read the first follower
even when it was the leader's own run, which FB3 found in 6 of 40 crowded blocks.) A day of it prices the place on
thousands of blocks; the trade files carry no fees, and the public node gives them only a block at a time.

**What it does not say.** Whether a buy sent at that moment would land behind the trigger. That is the live step: at
most 0.5 SOL at risk, and the owner's yes first. Nor whether the bid the followers paid would buy the place for us:
they may also see the trigger earlier than we do, or send from closer to the leader.

**How the day is judged besides the verdict (study FB, 5 Dec; docs/research/2026-12-05-fast-bot-study.md).** A go
says the big buy reached us while its block was open. It does not say we would have been first behind it: the
winner of that place lands about 16 ms after the big buy, and the trip from the big buy to us and back takes 30-50 ms
even for a leader near Frankfurt. So each line is also read for the place our buy would have taken: where in the
block it would have arrived (the trigger's `index` and `block_txs`, the slot's length and our trips), and how many of
the ten named followers (`first_behind`, the leader's own wallets apart) stood ahead of it. Those places are priced
with rule C's values at 1 SOL and a 0.003 round trip: +0.075 right behind the leader's run, +0.027 one later, +0.010
two later, +0.003 three later, -0.007 first in the next block. Go on to SOL only if the places won are worth money
at 1 SOL. At 0.2 SOL nothing pays at a place a bot can count on, so the case needs 1 SOL a buy, which is the owner's
call. If the places do not pay, the road left is a bought seat (`--behind`, below). Study LC (5 Dec) measures from
about 2,000 public-node blocks how the place falls with each ms of delay, so the day's lines can be read against it.
The first live test after a go, inside the standing yes: about 100 buys of 0.02 SOL from the sniper wallet behind
rule C's triggers, sold at 3 s, stopped at 100 fills or 0.5 SOL lost, each fill recording our real place, the bid,
failed sends and who stood ahead. It measures the place, not profit (fees alone cost about 0.2-0.35 SOL), and it
needs a fast sender and the owner's yes for this buyer's first send.

**Its limits.**
- It reads the processed stream: a transaction comes after the leader's block has run it, not when its shreds arrive.
  The stream's protocol also has a shred-level subscription (`SubscribeDeshred`), which would come earlier; whether
  LaserStream serves it is not checked.
- Every update is stamped as it is read. A backlog on this machine stamps the end of a block late, and the time left
  looks longer than it was. So the logger decodes only what may be a trigger: a balance that moved by 98 % of
  `--min-sol` or more, or a transaction that names the claim authority. And the summary's `feed_lag_ms` gives the spread of
  the slot steps' delay against LaserStream's own stamp. A spread of a few ms is fine against a 50 ms margin; a wide
  one says by how much the times cannot be trusted. (Corrected 4 Dec: this page first said a slow machine could only
  make the verdict gloomier. It can make it rosier.)
- A leader can make two versions of one slot, and the logger knows a slot only by its number. A dead status for one
  version that comes before the slot is confirmed ends all its triggers as dead, even if the other version landed
  (after the confirmation, a dead status changes nothing). This is rare, and it loses triggers rather than tilting the
  verdict.
- `behind` and `first_behind` leave out only the trigger's own buyer and fee payer, so a leader's companion wallets
  count as followers. `same_setup` flags the ones that copy the trigger's fee setup, and `front` passes over them, but
  a companion set up differently passes as an outsider. Each line keeps every named follower's fee payer and setup, so
  a leader's run can be cut out afterwards with FB3's companion pairs (wallets seen together in a leader's next trades
  on earlier days). None of it is part of the verdict.
- A follower's tip sent in a separate transaction of its bundle never reaches the logger (that transaction names
  neither pump.fun nor the claim authority), so such a tip is not counted: `first_tip` is the spread over the tips
  found, and `first_tip_found` says how often one was.
- The 95 % range counts each trigger once, though triggers in one block or one transaction tend to fare alike. On the
  trade files of 1 and 3 Dec that widens the true range by at most about half a point (every 1 SOL buy) to one point
  (a list of the most active buyers), so it matters only when the share is within about a point of a half.
- A stream that stays open but stops sending data, still answering the pings, is not caught by the logger itself:
  `first_shreds` stops growing in the per-minute summary. Nothing on record shows LaserStream doing this.

Code: `src/snipetech/solana/trigger_latency.py`. Tests: `tests/test_trigger_latency.py` (real mainnet transactions in
the stream's form, forks that die, skipped slots, copies of a transaction or of a slot step, a block that completes
before the next slot's first shred, buys listed by buyer or by fee payer, claims kept out of the verdict, a dropped
stream and the time it was down, a feed without first shreds or with nothing at all, and the stop rule with its 95 %
range and its 30 blocks; since 4 Dec ~22:45 also a real Axiom buy whose tip goes to an unlisted account, a tip paid
from inside a router, a durable nonce, version-1 compute settings, a leader's second wallet flagged and passed over
by `front`, and a minute's summary built off the loop while the stream is read on). The send-path probe:
`src/snipetech/solana/send_paths.py`, `tests/test_send_paths.py` (warm and cold told by the connection, on a fake
client and on a real local server that keeps or closes its connections).

## How to run it

- `snipetech buy MINT --sol 0.02` is a dry run. It reads the coin, works out the quote, builds the buy and asks the
  chain to simulate it. It prints the quote, the least coins it will accept, every account's role, what the wallet
  must hold and the simulation. Nothing is sent, and nothing in it can be sent: the simulated buy is unsigned and
  carries no blockhash of the chain's. With the wallet's key present, the key signs a copy over no blockhash; that
  copy is checked on this machine and never leaves it.
- `--send` sends the bundle and prints its id. That is a live trade, and CLAUDE.md rule 1 applies in full:
  - No live trade without the owner's explicit yes in chat for that specific step: the wallet, the size and how long.
  - The owner's standing yes (12 Nov 2026) covers small live **tests** only: from the sniper wallet, at most 0.2 SOL a
    buy and at most 2 SOL lost a day. Inside both numbers, a test needs no further yes.
  - Each such test is written into docs/live-recipe.md before it starts (what it tests, the sniper or buyer, the stop
    rule) and again after (every fill).
  - Anything else needs the owner's yes for that step: a run for profit, a bigger size, another wallet.
  - **This buyer's first live send waits for the owner's yes in chat, whatever its size** (the owner was told so on 23
    Nov ~22:15 UTC, when the build began: "Nothing goes live until you say yes to a 0.1 SOL test"). Sending our own
    signed buys is a new way of placing live buys, which the hourly round's rules also put to the owner first.
- `--slippage C` (default 0.10): the buy fails rather than fill at a price more than C above the quote's.
- `--tip SOL` (default 0.001, at most 0.01): the tip to Jito. It is always the transaction's last instruction.
- `--behind B64`: the leader's signed transaction, as a seat hands it over (see below). A blank value is refused.
- `--region R`: the Jito block engine: amsterdam (the default), frankfurt, ny, tokyo or slc.
- Run it with the server's own database (on the server, the default `--db`). The /stop flag, the wallet guard and the
  record of our buys are all read and written beside the database the command opens (`--db`, `SNIPETECH_DB`). A run
  against another database never sees the owner's /stop or the server's guard.

## What it checks before anything is sent

- **The per-buy cap.** `--sol` is at most 0.2 SOL, the owner's standing yes. The ceiling is in the code
  (`BUY_MAX_SOL`). `[operator] buy_max_sol` can lower it, never raise it, and a value that is not a number above 0 is
  refused (a setting of `inf` used to switch the cap off). Raising the ceiling is the owner's decision and a reviewed
  change of the code. Exactly 0.2 SOL is allowed.
- **The tip's own cap.** The tip is at most 0.01 SOL (`BUY_MAX_TIP_SOL`). Before, the tip was held only to the buy's
  cap, so one send could put 0.2 SOL into the curve and tip another 0.2 SOL away.
- **The owner's /stop flag** (operator/STOP, the same flag the runner and the guard read). A send is refused before the
  chain is asked anything. The flag is read again after the buy is built and right before the bundle goes out, since
  each read before it can take minutes of retries. A dry run still runs and says that a send would be refused.
- **The owner's wallet-wide guard** (the day stop and the floor, as for every sniper start). A send is refused while
  the guard holds, or while it cannot tell. A dry run asks it too (it only reads) and says what it would refuse.
- **The day stop sees these buys.** Each buy is written into the store's record of our own buys (`own_buys`) before its
  bundle goes out. The guard counts the buys on that record, and the sales that close them, in the day's result. A buy
  that cannot be written into the record is not sent. Only the guard reads this record so far: the agents' fill tools,
  the loss alert and the book still read these trades as the owner's own.
- **The wallet's SOL.** The wallet must hold the buy, its network fee (0.001005 SOL), the tip, the coin's token account
  (0.0015 SOL when it is new), the wallet's pump.fun volume account (0.0013 SOL, opened by a wallet's first buy) and the
  cost of selling the coin back. A buy never leaves the wallet unable to pay its own exit.
- **The key.** A send needs SNIPER_SECRET. The key is read as the sale reads it. It is never printed, logged or put in
  an error. A test checks every path of the command for it, including a key for another wallet, a refusing block
  engine, a lost answer and a gateway's error.
- **A bundle needs a tip** of at least 1,000 lamports (Jito's least).
- **Every safeguard is handed in.** A send from code (not only from the command) is refused unless the /stop check, the
  guard and the record are all given.

## What an answer from the block engine means

- **Refused, nothing sent:** the block engine said no (its own error message), or a 4xx such as 400 or 429.
- **Not known:** a 5xx from the gateway in front of it (502, 503, 504), a page that is not a JSON-RPC answer, or no
  bundle id. The bundle may have been taken and may still land. The command says so and names our transaction's
  signature: look it up before sending again. A second send is a different transaction (it tips another tip
  account), so it could buy twice.

## What it refuses, and why

- **A coin that has left its curve** (the curve reads complete). It trades on PumpSwap now; buying there is a later
  step.
- **A curve priced in another token** than SOL, and a curve that names WSOL as its quote explicitly. Every landed buy
  is on a curve with the default quote key; a WSOL one might take the SOL from the wallet's WSOL account.
- **Mayhem-mode and cashback coins.** There is no landed buy of either through this instruction to check the accounts
  against. Holder-reward coins are covered: two landed buys of such coins (one of ours, one of another wallet) show
  the same accounts.
- **A coin with a creator rate of its own.** pump.fun lets a coin set its own creator fee when it is made. Every landed
  buy is of a coin without one (the default, 30 basis points). On a coin at 100 basis points the quote would be 0.69 %
  too high. Such a coin is refused until a landed buy of one shows what the program charges.
- **A coin of the older token program.** Every landed buy checked is of a Token-2022 coin.
- **A buy that would take the curve's last coins.** The program then keeps buying past the curve's end, and that part
  is not quoted here.

## How it was built from our own buys, not from memory

- **The instruction** is the one OKTech's curve buys from our wallet use: `buy_exact_quote_in_v3` (spend this much SOL,
  get at least this many coins). The account list comes from our wallet's landed buy of 23 Nov, 03:22:01 UTC (0.02 SOL
  of G21H7ob4…pump, signature gXv9uz3u…). `tests/fixtures/pump_buy_v3_template.json` is that buy, taken out of the
  landed transaction by `tests/fixtures/build_pump_buy_v3_template.py`, and re-derived per coin.
- **Five more landed buys** through the same instruction derive alike: two of ours (6 Nov) and three of other wallets.
  Each transaction chooses two accounts itself:
  - The buyback fee recipient is one of several that pump.fun accepts. The six buys name five different ones. Ours
    names the one our 23 Nov buy (and our 5 Nov sell) landed with.
  - On 6 Nov, OKTech bought into a "seed account" (switched off by the 6 Nov audit). Ours opens the wallet's own token
    account, as the 23 Nov buy did.
- **The transaction** has the landed buy's shape. It sets the same compute budget (100,000 units at 10,000,000
  micro-lamports), opens the coin's token account, makes the buy, and then pays the tip to Jito. Unlike the landed
  buy, it has no durable nonce (ours uses a recent blockhash, as the sale does) and no lookup table. The landed buy
  tipped Astralane in the middle; ours tips Jito, last.
- **The quote** is pump.fun's own arithmetic. It reproduces eight landed buys to the coin: three of ours and five of
  other wallets, normal, holder-reward and mayhem coins, from 1.8 to 359 SOL of market cap. (The ninth exact-in buy in
  the fixtures takes a curve's last coins, the kind of buy this buyer refuses.) Of the SOL spent, the most whose fees
  fit goes into the curve. The fees are 0.95 % to pump.fun and 0.30 % to the creator, each rounded up. The coins are
  priced on one lamport less than goes in. (On most coins half of pump.fun's fee goes to its buyback; that comes out
  of the fee, never on top.) The dry run checks this arithmetic, with the buy's own spend and rates, against the
  program's own fill in the simulation, and shows the rates the program charged beside the quote's.

## How a seat would use `--behind`

1. The seat hands over the leader's signed transaction, as base64, before it lands.
2. `snipetech buy MINT --sol X --behind <base64>` asks the chain to simulate the leader's transaction as it is. What
   the leader buys is its own fill in that simulation: pump.fun's trade record of the coin in the log. This also works
   when the leader buys through a router (Axiom's buys do). The quote and the least coins out stand on the curve the
   leader leaves, not on today's curve, and that curve must be the one the leader's fill ends on.
3. With `--send`, the bundle is the leader's transaction first and ours right after it. The block engine lands both in
   that order or neither. Our buy can never land in front of the leader's.
4. If the leader's transaction fails in simulation, or buys none of this coin, the buy is refused. If the leader lands
   on its own first, our bundle cannot land, and it costs nothing.

## Not done yet

- **No live test.** The first step is a dry run on the server's RPC (nothing sent). The first send, a test of at most
  0.1 SOL, waits for the owner's yes in chat, and is written into docs/live-recipe.md before it starts and after.
- **What it is for (the check of 23 Nov, docs/roadmap.md 24 Nov 01:10):** a seat right behind a big wallet's buy,
  bought from whoever holds that order flow, with `--behind`. Sent on its own, reacting to a landed buy, it would land
  about where OKTech's copies land (the fastest reacting wallets stand a median 42-58 block places behind those buys,
  OKTech about 68; corrected 4 Dec: in crowded blocks the first outside trade lands a median 30 transactions behind,
  study FB3), so it is not built to race. The speed test of 4 Dec (above) measures, on our own machine, whether
  racing without a seat is possible at all.
- **Not on the server's job list** (`ops.ALLOWED`), and not an agent's command. Adding it to the job list is its own
  step.
- **PumpSwap buys**, and mayhem, cashback and own-creator-rate coins, wait for a landed copy to build from.
- **Speed.** Each run reads the guard and the coin, and simulates the leader's transaction, before it builds anything.
  A resident buyer that holds those reads ready is the next step for racing a seat. It must hand in the /stop check,
  the guard and the record, as the command does; the code refuses a send without them.
- **The default region** (Amsterdam, where the order-flow network in the roadmap streams from) is a guess. Which block
  engine is nearest the machine that sends is not measured yet. The check exists since 4 Dec (`snipetech doctor
  --send-paths 5`, "Which road to send by" above); it has not run on a sending machine, because there is no server.
- **The other readers of the bot's trades** (the agents' fill tools, the loss alert, the book's records) do not read
  the record of our own buys yet. Only the wallet-wide guard does.

## The review of 23 Nov, and what changed

- Safety: a blank `--behind` sent the buy alone (now refused). A dry run signed a landable buy over a live blockhash
  and gave it to the RPC (now unsigned, no blockhash). /stop was read only once (now again before the send). The
  per-buy cap could be switched off by a setting (now a ceiling in code). The tip could be as large as the buy (now
  its own cap). A gateway's 5xx said "nothing sent" (now "not known"). The day stop did not see these buys (now on a
  record the guard reads). A send from code needed no safeguards (now refused without them).
- Correctness: a coin's own creator rate and an explicit WSOL quote are refused. The volume account's rent is counted.
  The leader's buy is told by its own fill, not by two reads of the curve from different moments. The quote's
  evidence is eight landed buys, not nine.
- Tests: the blockhash, the commitment levels, `--slippage`, the exact cap, the wallet's need to the lamport, the
  check on a fill that disagrees, a wrongly signed leader, every refusal path for the key, and the key exported on the
  machine running the tests.

Code: `src/snipetech/solana/buy.py`, `src/snipetech/solana/bundle.py`, the record in `src/snipetech/store.py`
(`own_buys`), the guard's reading in `src/snipetech/operator/risk_guard.py`. Tests: `tests/test_buy.py`,
`tests/test_bundle.py`.
