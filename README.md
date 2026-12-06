# snipetech

**Decide *what* to snipe and *who* to copy on pump.fun — from on-chain evidence, not vibes.**

snipetech replays real pump.fun history with *your* bot's settings — landing latency, size,
priority fee + tip, bot fee, exit rules — and tells you, per deployer and per wallet, whether the
trade makes money **for you**:

- **Which dev wallets are profitable to snipe:** how often they rinse snipers (dev + bundle wallets
  dump within seconds), the outcome mix of their launches, your expected PnL per snipe with a
  confidence bound, the exit rules that would have worked (validated on launches they were *not*
  tuned on), the size to use, and how fast you must land. Verdict: `SNIPE` / `MARGINAL` / `AVOID`.
- **What it costs to get in before the other snipers:** who snipes each deployer's launches and
  exactly what they pay (priority fee + tips, read from their transactions), the bribe needed to
  land at each position, and a bribe sweep with your EV *after* paying each level.
- **What other snipers are doing:** `snipetech sniper <wallet>` reconstructs a competitor's setup —
  exact buy size, compute-unit price/limit, tips and which landing service gets them, bot fees,
  router program, slippage caps, transaction template — plus its entry timing, take-profit /
  stop-loss / time exits, dev-sell reactions, launch filters, related wallets and real PnL.
- **Copytrading:** a wallet's PnL is not your PnL. Every position it took is replayed with you landing
  N slots behind it, behind the other copiers, paying fees on every hop, and exiting after it does.
  You get your EV, the latency at which copying stops working, crowding and copier-farming
  detection, and a projected SOL/month. Verdict: `COPY` / `COPY_FILTERED` / `MARGINAL` / `AVOID`.
- **Strategy research:** search ~300 exit rules, sizes and latencies; run a walk-forward backtest of
  snipe/skip rules (deployer history plus what a launch shows when you land: dev buy, same-slot
  bundle wallets, mayhem mode) over every indexed launch; find repeat deployers and profitable copy
  candidates.
- **Your own wallet:** a post-mortem of where your sniper lost money (by deployer, outcome, entry
  delay), plus calibration of your real landing latency so every simulation matches your bot.
- **Live:** an indexer + signal stream for new launches and copy-target trades, an HTTP API and a
  rules file for your sniper's hot path, and a **Claude agent** that runs all of this for you in plain
  English.

## How it works

1. **Data.** Standard Solana RPC (any provider). pump.fun events are decoded from transactions with
   the official IDLs (vendored from `pump-fun/pump-public-docs`), including 2026 additions: v2/v3
   trades, fees kept on the curve, synthetic migration, mayhem mode, holder-reward coins, and
   PumpSwap's signed `virtual_quote_reserves`. Every semantic is pinned by tests on real mainnet
   transactions: curve reserves are post-trade, PumpSwap reserves are pre-trade, and the wallet
   pays exactly `quote + fee` (plus tips/rent).
2. **Counterfactual fills.** For a recorded state with reserves `(Q, B)` and `k = Q·B`, holding `h`
   tokens means the pool has `h` fewer, so selling them returns `Q·h/(B−h)`. This prices your buys
   and sells exactly through the curve, *including your own price impact*. An immediate round trip
   costs only the fees. It stays valid when reserves jump for reasons other than trades (mayhem
   agent, PumpSwap boosts) and across migration.
3. **Landing model.** Your buy lands `entry_slot_offset` slots after the create (or after the copied
   wallet) at the `start`/`middle`/`end` of that slot's trades. Every exit trigger (take-profit,
   stop-loss, trailing, "dev sold", time) executes `exit_latency_slots` later, at whatever the price
   is *then*. That is why a −35% stop fills at −39% when insiders dump.
4. **Real costs.** The on-chain fee rate in effect at that moment (pump.fun fees are tiered by
   market cap), your platform fee, and priority fee + tip on every transaction.
5. **Honest statistics.** Verdicts use a one-sided bootstrap lower bound of the mean, not the mean.
   Optimizers choose on older launches and report performance on newer, unseen ones (walk-forward).
   Warnings fire for small samples, a single launch carrying all the profit, behaviour changes, and
   being too slow for a deployer whose insiders sell before you land.

## Install

```bash
pip install -e .            # Python 3.11+
snipetech init              # writes snipetech.toml (see snipetech.example.toml for annotations)
export HELIUS_API_KEY=...   # or SNIPETECH_RPC_URL=https://...  (public RPC works but is slow)
export ANTHROPIC_API_KEY=...  # only for `snipetech agent`
snipetech doctor            # RPC latency + tx/s, websocket support, agent credentials
```

The public RPC works for single lookups (the client backs off automatically when rate-limited)
but manages only ~1-2 transactions/s and drops the websocket firehose. Use a paid RPC for
`watch`, `index-launches` and anything with lots of history.

## Workflows

### 0. Calibrate to your bot (do this first)

```bash
snipetech audit <your-sniper-wallet> --days 7 --apply-calibration
```

This measures how many slots after the create your buys actually land, and where in the slot,
then writes `snipe.entry_slot_offset` / `snipe.entry_position` into your config. It also shows
where you lost money: by deployer (with a blocklist suggestion), by launch outcome, and by entry
delay. Set `costs.priority_fee_sol`, `costs.tip_sol` and `costs.platform_fee_bps` to what you
actually pay.

### 1. Should I snipe this deployer?

```bash
snipetech deployer <deployer-wallet>                 # backfills its launches, then analyzes
snipetech deployer <wallet> --family                 # + sibling wallets funded by the same wallet
snipetech deployer <wallet> --buy 1 --entry-slots 0  # what if I were bigger / faster?
```

Every deployer report now includes **Competition** (who snipes, what they pay, bribe needed to be
#1/#2/#3…) and a **bribe sweep**: for each bribe level, the rank you'd have landed at and your EV
after paying it. The recommended bribe is picked on older launches and checked on newer ones, and
lands in `recommended.bribe_sol` for your sniper.

### 2. Find dev wallets worth sniping

```bash
snipetech index-launches --hours 6        # every launch, ~1 RPC call each (~2,600/hour)
snipetech profitable-devs --backfill 20   # repeat deployers ranked by your EV, with the bribe to land early
snipetech top-deployers --backfill 20     # fetch early trades for the 20 most active, rank by EV bound
snipetech backtest --days 7               # which snipe/skip rule (deployer history + dev buy, bundles, mayhem) made money?
snipetech optimize --days 7               # best exits/size/latency across all indexed launches
```

### 3. See what the other snipers are doing

```bash
snipetech snipers --days 3                # wallets that land first on indexed launches, by realized PnL
snipetech sniper <wallet> --days 3        # reconstruct its settings and behaviour
snipetech sniper <wallet> --deep 20       # + the whole market during its last 20 holds (trailing stops)
snipetech label <program-or-address> "BotName" --kind router   # name routers / tip destinations in reports
```

A profile separates what is **exact** (read straight from its transactions) from what is
**inferred** (patterns in its behaviour):

| Exact | Inferred |
|---|---|
| buy size (exact budget when it uses `buy_exact_sol_in`) | entry timing and rank among snipers |
| | entry market cap; wallets it buys right after (copy targets vs shared snipe targets) |
| | trailing stops (sells a steady % below the peak; needs the market while it held: `--deep` or `watch`) |
| compute-unit price & limit, priority fee | take-profit / stop-loss levels (exit clusters) |
| tips and the landing service paid (Jito accounts verified on-chain; separate bundle tip txs included) | time-based exits |
| bot/platform fees (bps of trade) vs flat fees | sells when the dev/bundle sells |
| router program, pump instruction, full tx template | partial exits |
| slippage caps (`max_sol_cost` / `min_tokens_out` / `min_sol_output`) | launch filters (its picks vs everything launched) |
| durable nonce, lookup tables, tx version, separate fee payer | related wallets (same funder, co-buying) |

Private config files never touch the chain, so nobody can read "the" config; this is everything the
chain reveals about it, with exits attributed in order (dev-sell reaction → take-profit band →
stop-loss band → trailing stop → time) so one behaviour isn't mistaken for another.

### 3b. Study every factor behind a wallet's trades

`sniper` says *how* a wallet trades (fees, tips, sizes, exits). `study` says *why*: for every
entry it snapshots the market at that moment and compares it with the tokens that were trading at
the same moment but that the wallet passed on; for every sell, with the moments it kept holding.

```bash
snipetech watch --tape                    # record every trade of every token (pump.fun curve,
                                          # PumpSwap, Raydium LaunchLab; ~1 GB/day) while it trades
snipetech label --file kols.txt --kind kol  # your KOL list: one address per line, optional name
snipetech study <wallet> --days 1         # contrast its entries/exits with what it passed on
snipetech study <wallet> --days 7 --backfill-entries 40   # + describe older entries from fetched windows
```

Factors at each moment, using only what happened before it:

| Group | Factors |
|---|---|
| Price action | change over 5s / 30s / 60s / 5m, distance from the 5m high / low, market cap, curve progress, age |
| Volume & flow | volume, buys, sells, buy share, net flow, unique buyers per window; largest buy, buys ≥ 1 SOL |
| Wallets | KOL wallets buying (your list), "smart" wallets buying (`--auto-smart N`), holders and top-10 share |
| Dev & deployer | dev buy at create, dev has sold, snipers in the first 3 slots, deployer's earlier launches |
| Socials | X link kind (tweet / community / profile), seconds since the linked tweet (decoded from the tweet id), tweet → launch delay, telegram, website, launch tool (pump.fun, j7tracker, uxento...) |
| Market | market-wide trades and launches, the token's volume rank among all tokens (trending) |
| Exits | position value, peak since entry, drop from peak, hold time (+ all of the above) |

Each factor gets an AUC (0.5 = no difference, 1.0 = separates perfectly) and its best cut; a depth-3
decision tree turns the strongest into rules, scored with time-ordered cross-validation so rules
that only describe the past are labelled as such. Tokens quoted in other assets (tokenized stocks,
wXRP, PUMP) are kept apart from SOL trades and valued at the asset's price; routing hops
(SOL → DJT → token) are not counted as entries. Tweet engagement (likes, the author's followers)
needs an X data source and isn't measured.

### 3c. Run it through OKTech

snipetech decides; [OKTech](https://oktech.me)'s snipers buy and sell. Wallets with a COPY verdict
become `ctbot` snipers (copy its buys above the size the analysis says are worth copying, under its
market-cap ceiling, which OKTech applies to the price of our own fill: docs/oktech-features.md; sell when it sells;
plus the optimized own exits where those beat mirroring).
Deployers with a SNIPE verdict become `normal` snipers on their launches, with the recommended size,
bribe (split into priority fee + tip) and exits.

```bash
export OKS_KEY=...                  # OKTech: Sniper page -> API (never put it in a URL or this repo)
snipetech oktech status             # key permissions, wallets, the snipers snipetech made
snipetech oktech plan --wallet SNIPER          # what would be created / replaced / removed, and why
snipetech oktech plan --json                   # the exact payloads
snipetech oktech push --wallet SNIPER          # apply (asks first); --prune also removes stale ones
```

Each sniper's `externalId` comes from its settings, so pushing twice never duplicates; a changed
verdict replaces the sniper (the old one is stopped and deleted). Snipers are always created idle:
start capped ones with `oktech guard` (or `oktech start`); the key's "Allow starting" only permits
that. Settings OKTech can't express (e.g. "at most N other buyers") are listed as notes in the plan
rather than silently dropped.

`push` only ever changes its own snipers (verdict copies are recorded as kind `vcopy`, dev snipers as `dev`):
snipers made with `copylist`, the book's, probes and strategies are never replaced or pruned by it. It retires an
old sniper only after its replacement exists and never while the sniper wallet holds a coin. Verdict snipers are
capped (`[oktech] verdict_max_buys`, 5) and never bigger than `[oktech] max_buy_sol` (1 SOL) a buy. `oktech stop`
and `delete` refuse while a coin is held (`--force` strands it on purpose); `oktech start`, `guard` and `cycle`
refuse while the owner's `/stop` flag is set, and, since the audit of 22 Nov, while the owner's wallet-wide guard
(`/risk`, below) holds or cannot tell (`cycle` also reads it before each re-arm; `start --force` starts all the same,
a guard with `--watch-only` starts nothing).

What every sniper we make sends (audited against the chain and OKTech's app on 6 Nov, see
`docs/oktech-audit-2026-11-06.md`): seed account off (the tokens are in the wallet from the first
slot; with it on every fill was two transactions and a 6023 race), one send per transaction, sells at
`[oktech] sell_tip_sol` (0.002 SOL, the bid) + `sell_priority_sol` (0.0001, sent with every sale; OKTech does not
charge it: a landed sale and each failed twin pay the sniper's buy priority, corrected 12 Nov, docs/oktech-playbook.md
1d) whatever the buy bid, every fee from the policy per kind of task (`fees.py`), preconfs requested, and a
compute-unit limit only when `[oktech] compute_units` or a bid arm's `cu` says so. `oktech holdings --address W` lists
the wallet's *positions* by the one rule every stop decision uses (`positions.py`: WSOL and stablecoins never count,
dust is anything under 0.001 SOL at the tape's price, unpriced tokens are listed apart).

### 3d. Run it 24/7 on a server

One command on any Ubuntu/Debian server (as root or with sudo):

```bash
curl -fsSL https://raw.githubusercontent.com/frieshimself-cpu/snipetech/refs/heads/claude/stoic-babbage-5e6pck/deploy/bootstrap.sh | sudo bash
```

It installs snipetech under `/opt/snipetech`, asks for your Helius and OKTech keys (hidden input, stored
only in `/etc/snipetech/env`, mode 600, and checked against both APIs), and starts:

* `snipetech-tape` — records every trade of every token (several GB/day: give it 500 GB of NVMe);
  on PumpSwap, each coin's first 30 min after its curve (`[live] amm_recent_secs`, coverage `tape:amm_recent`);
* `snipetech-daily` — fetches the history of the best deployers and scores each kind of market event as a buy
  signal, with a report of each in `/var/lib/snipetech/reports/<date>/` (the strategy lab and the wallet checks
  run around the clock from the operator's round, not from here);
* `snipetech-ops` — remote operations at `https://snipetech.<your-ip>.sslip.io` (Caddy, automatic TLS).

`deploy/setup.sh` also switches on `snipetech-copylist.timer`, on the first install and on every re-run: every hour
at :47, `snipetech copylist daily` builds the last five days still missing from the tape's copy, writes today's copy
list and papers each of those days that has copies but no paper yet. It writes research files only, under
`/var/lib/snipetech/copylist/`; it trades nothing and reads no key.

Re-running the command updates the code and keeps keys and data (`SNIPETECH_REKEY=1` asks for the keys
again). Anything else on the server is left alone; an existing Caddy config gets one site block
appended (backed up, rolled back if it doesn't validate). A machine close to the validators
(Frankfurt / Amsterdam / New York) keeps the tape's gaps short.

### 3e. The operator — Claude on the server, every 15 minutes

`snipetech operate` is one unattended round: a script gathers the facts (services, tape lag, jobs, the sniper wallet's
SOL and wrapped SOL and holdings, every OKTech sniper's state, fills since last time, the paper test, today's spend),
compares them with the previous round, and calls Claude **only when something changed** or the daily analysis is due.
Claude gets a deliberately small tool set — read a job log, run a read-only query, start a research job from a fixed
list (one `lab` at a time), write a note — and nothing that touches OKTech, wallets or keys. Spend is capped per day
(`[operator] daily_usd`, default 15) and per turn (`turn_usd`, default 2); the owner's `/budget` overrides both (below). Notes land in `operator/notes.md`;
decision-level notes (a wallet clearing all three gates, a sniper running or a coin held when none should be, equity
moving more than `equity_alert_sol`, the tape stalled, a service down, the budget reached) also go to Telegram when
`TELEGRAM_BOT_TOKEN` is in `/etc/snipetech/env`.

```bash
snipetech operate --dry-run          # the snapshot and the gate's decision, never a Claude call
snipetech operate --telegram-setup   # after you messaged your bot once: stores your chat id, sends a hello
snipetech operate                    # one real round; --analyst forces the daily analyst turn
sudo systemctl enable --now snipetech-operator.timer   # every 15 minutes from now on
```

Config (`/etc/snipetech/snipetech.toml`): `[operator] wallet = "<sniper wallet>"` is required; `expected.json` in
`operator/` says what "all quiet" means when a live test is on (`{"snipers_running": N, "held": N}`); a request you
drop into `operator/inbox.md` is read on the next round. The design is in
`docs/superpowers/specs/2026-11-06-operator-agent-design.md`.

**Alerts, digest, commands, dashboard.** Every round also checks, in code, what you pay for — Anthropic credit
left, Birdeye compute units, SolanaTracker and Vybe monthly requests, the wallet's SOL float against the book's
needs, disk, failed transactions in the last hour — and sends one Telegram line per critical item per day with the
exact thing to do (`[resources]` thresholds in the config; `snipetech config set resources.anthropic_credit_usd <n>`
after a top-up). The failed transactions it can explain are named and page nobody: a sale's failed twins, buys the
wallet's plain SOL could not pay, sends the measure stage has not read yet and, since 23 Nov, buys refused on their
own price limit (a copy sniper's ceiling at work); only the rest pages ("check OKTech sells and the send count"). The
first round after `digest_hour_utc` (07:00 UTC) sends a digest: the wallet's balance and how many coins it holds (no
longer its change since the last digest, which was mostly your own transfers), snipers, spend today and over 7
days, resources not ok, the automatic test's day, notes written. The bot obeys these commands from your chat only
(also `/book`, `/sell`, `/budget`, `/test` and `/risk`, below): `/status`, `/stop` (writes a STOP flag so no running
sniper is expected, in force from the moment the one-minute pass reads it, and stops every running sniper unless the
wallet holds a coin one of ours may hold — a stopped sniper strands its coin, so holders are named and left alone;
your own hand-bought coins, coins you ignore and strays keep none running, and before any stop it reads the wallet
a second time and looks on the chain for a buy on its way; docs/live-recipe.md, "The ends of a live run"), `/resume`.
`/sell <coin address>` sells all of that coin from the sniper wallet within a minute, on the pump.fun curve or, for a
coin that has left it, on PumpSwap (signed with `SNIPER_SECRET` from `/etc/snipetech/env`; a coin it cannot sell is
said, to be sold by hand in Axiom or OKTech), `/sell` alone lists the coins held with the exact line to send for each,
`/sell all` sells every coin, none of them ever buys or touches a sniper, and the watchdog's alert for a coin nobody
is selling ends with that coin's `/sell` line. A live page at `https://<host>/dash` shows services, resources, the
wallet, jobs, the last decisions and notes, candidates and fills, refreshing every 15 s; it is served by
`snipetech-ops`, asks for a password (`DASH_TOKEN` from `/etc/snipetech/env`, any user name) and does not exist until
that token is set.

**What the agents may spend, and how often the analyst runs, without SSH.** The server's config file pins every
`[operator]` value, so you set the agents' budget from Telegram. `/budget` shows the budget that applies and today's
spend. `/budget 200` allows 200 $ a day and, for whatever you do not name, lets the agents work harder: up to 6 $ and
40 tool calls a turn, and an analysis every 2 hours. Whatever the budget, a turn starts no new reply after 20 minutes
(the round is ended at 30), so it always finishes its notes. `/budget 200 turn 4 calls 30 every 3` sets each value;
`/budget default` goes back to the config. A value outside its bounds (at most 500 $ a day; at most 25 $ a turn and
never more than the day; 5 to 80 tool calls; an analysis every 0.25 to 24 hours, or 0 for once a day) changes nothing
and the reply says why. The values live in `operator/BUDGET`; from the cloud session, with your OK in chat,
`snipetech remote --wait run operate budget --daily-usd 200 --turn-usd 6 --tool-calls 40 --analyst-every-h 2` does the
same. The agents cannot change it: their job tool refuses `operate`. Besides the daily analysis after 06:00 UTC, the
analyst now runs every 2 hours by default (`[operator] analyst_every_h`; your `every` wins). Each of those turns reads
the day's report and adds a dated update at its end (what changed since the last analysis, the hypothesis it tested
and the result, the next test) and never replaces it; before 06:00 the update goes to yesterday's report, so the
morning analysis still writes the day's. A post-mortem waits when an analysis is due within the hour, since that turn
reviews the same trades. An analysis or post-mortem between the daily ones starts only while its own turn and two
more still fit in the day: the last turns are kept for the operator rounds that carry the alerts (a sniper running, a
coin held, the tape stalled). At the config's 15 $ a day and 2 $ a turn, the extra analyses pause once 9 $ is spent;
`/budget 200` moves that to 182 $.

**Discover and qualify (the learning loop, phase 2).** Two timers do the wallet work by themselves.
`snipetech discover run` (hourly) puts every source's wallets into one `candidates` table: the tape's consistent
winners, the wallets that made the most SOL on the tape after their landing fees, bots and traders (`winners`, every
six hours; `snipetech winners` prints the ranking), your tracked list, SolanaTracker's 90- and 30-day boards, Birdeye's gainers and hot-coin top traders,
Vybe's 30-day board, the first buyers of coins that ran 5× within ten minutes, and (with `GMGN_API_KEY` set) the
wallets on GMGN's KOL and smart-money lists plus the winners of its hottest pump.fun coins. Platform wallets and
flagged bots are banned, a failing source is reported and skipped, and each source has its own budget. `snipetech qualify run`
(every 30 min) takes the candidates whose review is due, labels them `cand`, runs **one** by-wallet lab where live
copies land (`+3x`: behind the 3rd buy after the leader's, counted across slots, never cheaper than right behind the
leader and never in the create slot; further back only when the measured landing or `[qualify] landing_pos` says so)
and writes a verdict per wallet: `qualified` (history, venue, tape n and lower bound, crowding, relationship and
create-slot gates all passed, and its own copies after its latest pick too: 20+ over 6+ h, lower bound above 0, and no
loss since its first pick; reviewed daily), `candidate` (not enough evidence yet, 72 h; "forward pending" while it
waits for those later copies, reviewed daily) or `retired` (loses, loses after its pick, buys in create slots, trades
elsewhere, bot pace, or tied to dev teams; a week). Each run keeps a wallet's copies since its first pick, so the
tape's pruning never drops one. A wallet the book copied before these rules (7 Nov) keeps the verdict it was armed on,
or at least its score, while one of the book's own snipers still buys for it (the book records which at every run),
and its verdict says whether it still qualifies (`kept_armed`): the owner decides. docs/architecture.md has why. A lab
runs at most once per
`lab_interval_h` and never beside another lab: every lab on the box takes the same `lab.lock`, so the daily job,
an ops job and the qualify timer queue instead of colliding. That one lab uses `[lab] workers` cores (auto: all but
two, at most 12), each worker reading the database read-only, with exactly the results of one core. When `remote
update` lands under a running job, that job's next lab runs on one core: its workers would import the new code. The
operator reads the result with `read_verdicts` and the dashboard shows the counts and the qualified wallets.

```bash
snipetech discover run --sources tape,owner,coinfirst   # one run, local sources only; --json prints the summary
snipetech qualify run --max 100                         # one lab over the 100 most overdue candidates
snipetech remote sql "select status, count(*) from candidates group by status"
sudo systemctl enable --now snipetech-discover.timer snipetech-qualify.timer snipetech-measure.timer snipetech-book.timer snipetech-events   # once, after deploy/setup.sh
```

**Measure (phase 3).** `snipetech measure run` (every 5 min) turns every buy and sell of the book wallet into a
`fills` row audited from the chain and the tape: position in the slot, the copied wallet's buy and how many trades
and what price gap we landed behind it, priority fee, tip and compute units from the transaction, PnL per round trip
(FIFO, partial sells), and failed sends as rows of pure cost. Each copy buy also records where on its curve the copied
wallet bought (`leader_progress`), and every run reports the landings by that. From those it keeps `bid_model` (what
each bid arm buys: position, gap, fee, failures) and `wallet_live` (live expectancy per copied wallet, 7-day
half-life); once an arm has 30 fills, the 75th percentile of the buys we landed behind becomes the landing the labs
measure at when it is further back, so paper and live agree. `measure
backfill --since <unix> --until <unix>` replays a past window (the 6 Nov copy test). The operator reads it all
with `read_fills`.

**The book (phase 4), dry first.** `snipetech book run` (every 5 min) ranks the qualified wallets (a wallet's live
mean after 10 live fills, else its verdict score; `min_score` floor), keeps one capped copy sniper per wallet in the
top `max_wallets`, assigns bid arms (`[book] bid_arms`; the alternative arm for an `explore_share` of wallets), sizes
each fill so the arm's fee is at most 3 % of it (an arm that cannot is skipped and named), and applies the stops:
equity floor, day stop, daily risk, and the owner's wallet-wide guard (`/risk`, below). The floor and the day stop are
your `/risk` values where you set them, a number or off (the config file pins every default, and changing it needs
SSH); the daily cap of SOL bought (2 SOL) goes with your day stop's off and stays while your day stop is a number, and
a stop you switched off never halts the book. It never stops a sniper while the wallet holds a coin. With `enabled = false` (the default) it only writes `[book dry] would …` notes, once
per action per day, and calls OKTech for nothing; the owner reads a day of those before flipping `enabled = true` in
the config file, after which every stop, create and start is a Telegram line. `--live` on the command line is
refused while the config says disabled.

**The copy list as the book's source (6 Dec; the owner's setting).** With `[book] source = "copylist"` (the default
is `"verdicts"`) the book trades the daily copy list in place of the qualify verdicts. Each run trades today's list,
else yesterday's (never an older one, never past a newer file that cannot be read), and only a list chosen from a
whole window (`copylist_min_window_days`, 7 days). It keeps one wallet per listed trader, at most
`copylist_max_traders` (40: OKTech runs at most 40 snipers a key at once), the best list mean first, and gives each a
copy sniper on the trader's buys of `copylist_min_leader_sol` (0.95 SOL) or more: `copylist_fill_sol` (0.2 SOL) a buy
at the `copylist` arm's 0.01 SOL bid, sold 10 s after the buy with a 35 % stop behind the timer. A run makes at most
18 snipers (OKTech takes 20 creates a minute); the rest wait for the next run. No list, or one not chosen from a whole
window, means nobody is wanted. The stops above apply as they are, the owner hears one message a run, and only the
owner sets these keys. With `copylist_stop_after_buys` set (the landing test's paste sets 10), the book switches
itself off once that many of its buys are on the tape since it was switched on. In both sources the book makes,
starts and stops no sniper while OKTech lists no wallet under the name `[oktech] wallet` gives (SNIPER when empty); it
cannot check that wallet's address. `snipetech copylist landing` judges the landing test from the measured fills. How
it works and what is not proven: docs/architecture.md, "The copy list's live copier"; the test: docs/live-recipe.md.

**Events (phase 5).** `snipetech events poll` (a service, once a minute) writes the trending and graduating lists
from SolanaTracker and Birdeye into an `events` table, once per appearance (pump.fun's own feed sits behind a
Cloudflare browser check and is not used). `snipetech events scan` (hourly) adds the exact chain facts: the first
trade that lifts a coin's curve past 10, 30 and 60 SOL of real reserves, measured from the coin's own starting
reserves, and the creator's outgoing SOL in the day around any launch that reached 60 SOL, which becomes a
`paid_by_dev` edge that the qualify stage's relationship gate reads. The nightly event-expectancy lab (each event
kind as a trigger at the measured landing) is the next step of this phase.

**GMGN (a data source that only reads).** With `GMGN_API_KEY` in `/etc/snipetech/env`, `snipetech gmgn <action>`
looks things up on GMGN: `ping` (does the key work, which plan answers), `kol` and `smart-money` (the wallets on
GMGN's lists with name, X handle, profit and win rate), `who <name>` (a name or X handle to wallets),
`wallet <address>` (profit, win rate, how many GMGN users follow it, its last trades), `fees <address>` (the priority
fee and tip it pays on its buys), `token <mint>` (card, risk, top holders and traders with tags such as sniper,
insider, bundler), `top-traders [mint]`, `trending`, `new-pairs`, `candles <mint>`, `gas` (the fees GMGN's own users
pick), `created <address>`. Every action prints JSON; `--raw` prints GMGN's answer as it came. The discover stage
reads GMGN at most once an hour (`[gmgn] every_hours`) and labels the wallets GMGN names (`kol`, `wallet`; never over
a label of yours; `[gmgn] label = false` switches it off). GMGN never trades for us: the client has no code for a
swap or an order and refuses any path that is not on its list of reads. How the API is called, what it weighs and
what is not verified yet: `docs/research/2026-11-12-gmgn-api.md`.

**Remote operations.** `snipetech-ops` only accepts requests signed with an Ed25519 key listed in
`deploy/ops_authorized_keys` — public halves only, so nothing secret is ever exchanged — and refuses
anything older than 5 minutes or replayed. It can: show status, run allowlisted snipetech commands as
background jobs, read reports and job logs (never the database or the env file), drop wallet lists
into `inputs/`, run one read-only SQL query at a time, tail the services' journals, start the daily
job, and update itself to the latest commit of its branch. Output is scrubbed of the keys in the
server's environment. From the operator's machine:

```bash
snipetech remote keygen ~/.snipetech/ops_key            # prints the line for deploy/ops_authorized_keys
export SNIPETECH_OPS_URL=https://snipetech.1-2-3-4.sslip.io SNIPETECH_OPS_KEY=~/.snipetech/ops_key
snipetech remote status
snipetech remote --wait run lab --latency 0 --position start
snipetech remote ls reports && snipetech remote read reports/2026-11-05/event-edge.txt
snipetech remote sql "SELECT count(*) FROM trades"
snipetech remote put kols.txt && snipetech remote --wait run label --file /var/lib/snipetech/inputs/kols.txt --kind kol
snipetech remote update                                    # pull, reinstall, restart
```

Turn it off on the server with `sudo systemctl disable --now snipetech-ops`.

**Runs without the timers, and a book switch without SSH.** Until the loop's timers are enabled, every operator
round (every 15 minutes, already enabled) starts the stages that are due as background jobs: measure and the book every
round, the event feeds, discover hourly, qualify every 30 minutes (one lab at a time), the read-only database copy
hourly, the event scan every 3 hours (no unit runs it), the strategist once a day after 05:10 UTC. A stage whose
timer is active is left to systemd. A stage that ends cleanly wakes nobody; a failed one is a decision note, repeated
every six hours while it keeps failing; stages that cannot start at all are raised the same way. Finished stage jobs
are pruned after three days; `remote jobs` always lists running jobs first.
The live book is switched on by `[book] enabled = true` in the owner's config file or, without SSH, by `/book on` in
Telegram from the owner's chat (or `snipetech remote --wait run book on`). `/book off` stops what the book runs
within 15 minutes, except a sniper still selling a coin, which keeps running until the coin is sold (a stop never
strands a coin); each book sniper makes at most 3 buys, so that is all it can add after a stop. `/stop` halts
everything. If the config file keeps the book on, `/book off` says so. The strategist can never switch it on.
`/book bar 0.001` (or `snipetech remote --wait run book bar 0.001`) sets the score a qualified wallet needs to be
copied, in SOL a trade at our landing; `/book bar default` goes back to the config's 0.005. `/book status` says
whether the book is on, its bar, and what its last run saw (halted and why, or no wallet above the bar and the best
one it has, or how many wallets it copies). Each loop stage runs under its own time limit (minutes for measure and
the book, two hours for qualify), so a hung stage cannot hold its slot.

How the book uses OKTech since the 6 Nov feature audit (docs/oktech-audit-2026-11-06.md, the playbook in
`src/snipetech/playbook.py`): **one copy sniper per leader** across the account (OKTech buys a coin once per wallet, so
a second sniper only crosses exits; `oktech copylist --create` and `oktech push` refuse a leader another active sniper
copies unless `--allow-overlap`); **each sniper is relied on for its first buy** and keeps two spares
(`retire_after_buys` 1 of `max_buys_per_sniper` 3): once it has bought and the wallet holds nothing, the book stops and
deletes it and creates a fresh one, because the buy that uses up OKTech's cap can be left with no exit (DTAU, 4siK);
**a wallet is paused after 5 losing live copies** (`live_kill_n`: even the optimistic end of its live range is below
zero), whatever its verdict says; **each wallet is copied only on buys of its own floor or more**
(`copy_plan.min_leader_sol` from the lab, never below `min_copy_sol`); only verdicts written by the lab since it
simulates the live sniper are booked (older ones are re-qualified first, and `/book status` counts them); the paid bid
arm is retired. **Every copy sniper is kept to coins and bids in the tip** (12 Nov, after a copy bought USDC and a
0.005 SOL priority fee was charged again on every sell): the book's snipers and the hand-made ones
(`oktech copylist`) are sent `platforms` pump.fun + PumpSwap and a 50 million dollar market-cap ceiling on the copied
wallet (OKTech has no setting that refuses a coin by its address). The live tests of 23 Nov settled both parts:
`platforms` does not keep a copy sniper to a venue (sent pump.fun alone, it copied PumpSwap trades), and the ceiling
is a limit on the price of our own fill, fee included, at OKTech's own SOL price, so a buy over it fails on chain for
its priority fee (docs/oktech-features.md, "What a copy sniper does on chain"). A buy bid goes out
with the priority fee at OKTech's minimum and the rest as the tip: `oktech copylist --bid 0.035` sends 0.001 + 0.034,
and the book sends its bid arms the same way (docs/oktech-features.md, "What every copy sniper is sent since 12 Nov
2026"). **The unsold-coin watch** (`book/watch.py`) runs in the one-minute pass and at the end of every book
run: a coin still held a minute after one of its exits was due (dead exit, copy exit, stop-loss, timer), or held over
6 minutes by a sniper that is gone, gets one Telegram line (`[watch] Nobody is selling …`: the coin, the leader, the
exits that were due, its value, how to sell it) and again every 15 minutes while held. It never sells.

**Exits per wallet (off until you switch it on).** Every new book sniper sells with `lab`: when nothing trades for 1 s,
at −30 %, after 300 s, or when the copied wallet sells half its bag. The qualify lab also scores every wallet on a small
menu of exits OKTech can run (`src/snipetech/exits_menu.py`: `lab`, `hold60`, `ride`) and keeps a wallet's own exit
only when it beat `lab` on the wallet's newer trades, the ones it was not picked on; the verdict's `copy_plan` says
which (`exit_name`, `exit_source`), and the choice never changes whether a wallet qualifies. Measure replays every exit
on the menu from each live buy six minutes after it (table `exit_shadow`), so each post-mortem can say which exit would
have done better. Only you switch the book over (`snipetech config set book.exit_mode per_wallet`; the strategist
cannot): it then sends a wallet's own exit only if its family is in `book.verified_exits` (`lab, hold60`: each of their
rules has sold one of our live coins) and it passes the safety check (a stop-loss of at most 35 %, a timer of at most
600 s). The live `hold60` has no stop-loss, so it is never sent per wallet until one is added; `ride` joins the list
only after one small capped test fill (your yes on wallet, size and duration) shows its trailing stop selling a live
coin, and the switch is worth making once 20 or more shadowed live trips show a wallet's exit ahead of `lab`. A
running sniper keeps its exit; the new one comes with its replacement, and the Telegram create line names it.

**The kill switch within a minute.** `snipetech-commands.timer` runs `operate --commands` every minute: it only polls
the owner's Telegram commands (`/stop`, `/resume`, `/status`) and acts on them, no snapshot and no Claude, so a `/stop`
takes effect within a minute instead of at the next 15-minute round. The round and the minute pass share one file lock
(`operator/commands.lock`) and one Telegram offset, so a command is handled exactly once.

**A live test from Telegram (`/test`).** The owner starts and ends a capped live test without SSH. `/test` lists the
hunt strategies the forward paper test backs where a live hunt fill lands (100 forward trades or more, lower bound above
zero) and the plan for the best one, ending with the line to send: `/test <id> go`. That message is the owner's yes for
exactly that plan and only writes `operator/TEST.json`; the next operator round checks everything again, creates the
strategy's own hunt sniper and starts one `oktech cycle` job (the round's jobs survive deploys; the minute pass would
kill it): the strategy's own size a buy (0.5 SOL at most), at most 10 buys one coin at a time, 120 minutes, and a floor
1 SOL below the balance it starts from (the owner's stop); only strategies positive also with outliers capped, and
scored at no less than the measured cost of a trade (`paper freeze` scores at it unless `--per-tx` says otherwise). A
test ends with nothing left armed: its sniper is stopped as soon as the wallet holds nothing (until then the test is
"closing"). One test at a time, also counted on OKTech (any active sniper that is not the book's refuses one), and none
starts while the tape is behind; `/stop` cancels one not started and ends a running one; no agent tool can write the
file or start a test (`operator/live_test.py`, docs/live-recipe.md).

**The wallet-wide guard (`/risk`).** The owner's rule of 7 Nov: no new live trade once the day is 1 SOL down or the
wallet is under 10 SOL. It is on from the start. `/risk` shows it with today's result; `/risk stop 1.5` and `/risk floor
9` change it (a day stop of 0.1 to 5 SOL, a floor of 0 to 1000 SOL), `/risk stop off` and `/risk floor off` switch a
stop off (your widened yes of 7 Nov: "Just make it so live trading never stops"), `/risk default` puts both back on at
1 and 10. From the cloud session, with your OK in chat: `snipetech remote --wait run operate risk --day-stop 1.5
--floor off` (`--default` to go back). Only the word off switches a stop off: a missing or broken file leaves it on. A
stop that is off never trips; with both off the guard reads nothing and blocks nothing, and `/risk` and `/status` say
"off (the owner, <time>)". The book's floor and day stop follow your values (above). The day's result is our own
trading only: today's closed round trips from the measure
stage's fills plus the coins our buys still hold at the tape's price, so a deposit or a withdrawal moves nothing; our
trades the fills do not have yet are read from the tape, and a stalled measure stage (40 minutes, with trades since)
is a day the guard cannot tell, which starts nothing. While
it holds, nothing new starts: the book creates and starts nothing and stops its snipers once the wallet holds nothing,
`/test go` and the round's start of a test refuse, and a running cycler stops re-arming (it reads the guard before each
re-arm, like `/stop`). While the wallet holds a coin one of ours may hold, every book sniper keeps running and can
still buy up to its cap (3): the book cannot tell which one holds the coin, and a stopped sniper strands it; `/sell
<coin>` sells it. Since the audit of 22 Nov your own hand-bought coin (read coin by coin, as `/stop` reads it), a coin
you ignore and a stray seen 10 minutes keep none running, except a book sniper with no fee record beside your coin
(it may have bought it), and each stop reads the wallet again 5 s later and looks on the chain for a buy on its
way. One Telegram line when it trips, and `/status` shows it. The values live in `operator/RISK`; the agents
cannot write it (`operator/risk_guard.py`).

**The automatic test (`/test auto`).** The owner's standing yes of 7 Nov ("Yes, use this plan", widened at about 12:10:
"Just make it so live trading never stops"): when a strategy passes on paper it trades live by itself, block after
block, at its own size (0.2 SOL a buy at most), each block at most 10 buys one coin at a time and 120 minutes, with no
limit on blocks or hours. A strategy may lose 1 SOL by its own trades, read from the measure stage's fills after every
block (failed sends included, and the worse of two readings while the book's copies from the same wallet cannot be told
apart for sure; only its own sniper's trades, told by the fees it pays, so your hand trades in the wallet are never its
result): there it is at its floor and dropped for good, whatever its number of trades. Each block's floor is the
wallet it starts from less what is left of that 1 SOL, so a deposit or a withdrawal moves the floor and never drops a
strategy. Once it has 10 live round trips of its own it is judged after every block on the live mean per trade: at least
half of the paper mean and above zero, it goes on; below that it is dropped for good, and the next strategy that passes
on paper takes over with a floor of its own (with none, it waits for one); a strategy that comes back keeps its live
record. A fault (a cycler that died, OKTech not answering or refusing, a coin left unsold, the wallet unreadable, the
measure stage stalled) holds it until it clears and never drops it; so does a wallet with no room for a block, the
first block too since 23 Nov: a curve buy is paid in plain SOL only, so a block waits until the wallet's plain SOL pays
one buy with its fees and the coin account's rent (0.252 SOL for a 0.2 SOL buy; said once a day), and while the test
is on at the book's size or below the round's conversion of wrapped SOL keeps that much plain. A coin left unsold is
never counted at its whole cost while the wallet holds it; a cycler that dies, or a start that leaves its sniper idle,
twice in a row holds new blocks for 4 hours, then longer (the count is the strategy's own, begun again only by a block
that runs to its end), unless a deploy changes the code or you send `/stop` then `/resume`. You hear a
strategy start, a drop, a hold and its clearing; never a line per block (the day's blocks are in the digest), and
`/status` shows it. `/test auto on` is the yes, for the sniper wallet `/test auto` names (`snipetech remote --wait run
operate autotest --on --approved "<your words>" --wallet <the wallet you named>` from the cloud session); nothing starts
by itself on another wallet. It never turns itself off: `/test auto off` does (a running block runs to its end); `/stop`
holds it while the flag is set and `/resume` lets the same strategy go on. Its files are `operator/AUTOTEST` (yours) and
`operator/autotest.json` (the strategy running and the ones dropped); the agents can write neither
(`operator/autotest.py`, docs/live-recipe.md).

**The strategist (learning loop, stage 6).** Every day at 05:10 UTC (`snipetech-strategist.timer`) it counts the live
round trips since its last turn or applied change. Under 20, it notes why it waited and stops: no Claude call, no cost.
From 20 on, one turn on the analyst model reads the week's numbers from the tables — fills and the bid model per arm,
live expectancy per copied wallet, verdict counts, the event-edge table, past parameter changes, how many round trips
are new — and the lessons and open ideas below, and proposes at most one change to `[book]` / `[qualify]`. The
owner's `[autotune]` table says which keys it may touch and how far (`book.fill_max_sol` ≤ 1 SOL, `book.min_score` within
×0.5–×2, `book.explore_share` 0–0.3, the control arm's tip 0.002–0.02 SOL, `book.live_kill_n` 5–15, `book.min_copy_sol`
0.1–2 SOL, `qualify.max_gap3_pct` 5–30, `qualify.min_n_tape` 10–40, `qualify.landing_pos` in +3/+6/+9). Never tunable,
whatever the table lists (`config.never_tunable`): `book.enabled`, wallets and keys, the daily caps, the wallet count,
the buys per sniper, and the buy priority fee (OKTech charges it again on every exit). A patch inside the bounds is
applied (written to `autotune.toml` next to the database, which is merged over the owner's file leaf by leaf, only for
keys the bounds list; the owner's file is never touched; each change is an `events` row of kind
`param_change` and a Telegram line); one key outside the bounds turns the whole patch into a question on Telegram and
nothing changes. `snipetech strategist run --dry-run` shows the evidence and the proposal without applying; the turn is
capped at `[autotune] turn_usd` (10 $) and shares the operator's daily ledger; `--force` skips the once-a-day and
20-trade checks.

**How the agents learn: lessons, ideas, post-mortems.** The operator, the analyst and the strategist share one memory in
`operator/`: `lessons.md` (append-only, one dated line per lesson, with its evidence and how many trades it rests on)
and `ideas.json` (what to try next: why, how to test it — a lab run, a paper strategy, a live measure or a code change —
the effect expected, its status, and whether it needs your yes). Every turn's message carries the last 10 lessons and
the 5 best open ideas. The daily analysis now includes a post-mortem of every live round trip since the last one: why
each won or lost, each loss put in one cause (a late or crowded landing, a leader that dumps, an exit too early, an
exit too late or none fired, fees and failed duplicate sends, a bad coin), the causes counted, and the live result
against what each wallet's verdict predicted. It then writes at least one lesson (or says why there is none), updates
the ideas, and may start one research job to test the best of them. Between the daily analyses, 5 new live round trips
start a post-mortem turn of their own: at most one every 3 hours, paid from the same daily cap, its report in
`operator/postmortem-<date>-<time>.md`. The money in a post-mortem is worked out in code, not by the model
(`measure/attribution.py`): each trip's price move before any cost, pump.fun's fee, the buy and sell fees and the failed
duplicate sells add up to its whole result, each cost counted once, and the causes come ranked by SOL with the change
that would have saved the most and who can make it (the strategist inside its bounds, you, or OKTech). After each
post-mortem you get those numbers on Telegram in a few lines: the trips, the price move, the costs, the net, the
biggest cause and that change. The six-hour research digest ends with what was learned since the last one and
the ideas tested next; an idea that needs money, a code change or a setting outside the strategist's bounds says
"needs your yes" and waits for it. Nothing in this loop trades or changes a live setting; only the strategist changes
settings, inside the `[autotune]` bounds, as before.

### 4. Is copytrading this wallet worth it?

```bash
snipetech copy <wallet> --days 14 --size 0.5 --latency 1
snipetech copy-rank <w1> <w2> <w3>        # or --file wallets.txt
snipetech discover-wallets --days 3       # profitable round-trippers in your indexed data
```

### 5. Run it live next to your sniper

```bash
snipetech watch                  # indexes every launch's first 15 min + emits signals (JSONL)
snipetech serve                  # HTTP API on 127.0.0.1:8787
snipetech export                 # snipetech-rules.json for your sniper to load at startup
snipetech list add <addr> --list block --reason "rinsed me 5x"
snipetech list add <addr> --list copy_target    # watch follows it live
```

`watch` needs a websocket-capable RPC that tolerates the pump.fun firehose (Helius, Triton,
QuickNode...); the public endpoint drops it. Run it for a day or two and `top-deployers`,
`backtest` and `discover-wallets` gain a complete dataset with no extra RPC cost.

### 6. Ask the agent

```bash
snipetech agent
> is 7xKX…2b worth sniping at 0.5 SOL? I land 1 slot late
> compare these copy targets: A…, B…, C… — which should I follow and at what size?
> index the last 3 hours, find the deployers I should be sniping, and block the rinsers
snipetech agent -p "audit my wallet 9yQ… and tell me what to change"
```

The agent (Claude Opus 5.5 with adaptive thinking, via the Anthropic tool runner) calls the same
analyses through 15 tools. It answers from real tool output, prefers walk-forward numbers, and
only changes lists or settings when you ask.

## Example (real mainnet output, abridged)

```text
$ snipetech deployer GUjnwzeGHsjUJYEjwL43iVr3KRYKUtJeigBu396bHCms --launches 8
VERDICT: AVOID   score 8.7/100
  • EV +0.0098 SOL/snipe but lower bound -0.0875 is not above 0
  • but the newest 3 launches (unseen by the optimizer) lost -0.2618 SOL/snipe
  • rinses snipers in 50% of launches (insiders dump within 30s)
  → skip this deployer's launches

Outcomes (sniper's view):      runner 12%   rinse 50%   rug 38%
Behaviour:
  dev buy median 1.5012 SOL (8.2% supply)
  insiders dump after median 20s; dev sells in 100% of launches
  peak mcap median 35.6 SOL; graduation 0%; mayhem 100%
  cadence: 528 launches/day, median gap 47s, median 31.5 trades per launch window

Your strategy:  n=8  EV +0.0098 SOL (bound -0.0875)  win 38%  maxDD 1.1159
Walk-forward:   picked [TP+100% SL-50% hold30s devexit] on 5 older launches →
                unseen 3: EV -0.2618 SOL  win 0%

Entry latency (slots after create):   0 → +0.018   2 → +0.066   10 → +0.040
Recent launches:
  3unodQ…pump  Know  rug     -0.2360  stop_loss    0.97x  dump 31s
  7cJtWb…pump  Know  rinse   +0.4443  dev_sell     1.93x  dump 5s
  5Ktg4o…pump  Know  runner  +0.6114  take_profit  2.23x  dump 22s
```

## Sniper integration

**Hot path: HTTP lookup.** Sub-millisecond, served from the local cache, no RPC:

```ts
const v = await fetch(`http://127.0.0.1:8787/v1/deployer/${createEvent.creator}`).then(r => r.json());
if (v.verdict === "SNIPE" || v.verdict === "ALLOW") buy(mint, v.recommended?.buy_sol ?? 0.5, v.recommended?.exit);
```

**Zero-latency: rules file.** Load `snipetech-rules.json` (`snipetech export` / `GET /v1/rules`)
into memory and check `snipe_deployers` / `skip_deployers` sets. Each deployer entry carries the
recommended `buy_sol` and exit rules.

**Push: signals.** `snipetech watch` prints one JSON object per signal and POSTs it to
`live.webhook_url`:

```json
{"kind": "launch", "mint": "...", "deployer": "...", "action": "skip", "verdict": "AVOID", "mayhem": false, ...}
{"kind": "copy", "wallet": "...", "mint": "...", "side": "buy", "sol": 1.2, "copy_verdict": "COPY", "recommended": {...}}
```

| Endpoint | |
|---|---|
| `GET /v1/deployer/{addr}` | cached verdict + list overrides + funding-family fallback (`?refresh=1` re-analyzes) |
| `GET /v1/mint/{mint}` | the launch and its deployers' verdicts |
| `GET /v1/copy/{wallet}` | cached copy verdict (`?refresh=1`) |
| `GET /v1/rules` | everything in one document |
| `GET /v1/signals?since={id}` | signals from `watch` |
| `GET/POST/DELETE /v1/lists/...` | allow / block / watch_deployer / copy_target |

Set `api.api_key` to require an `X-API-Key` header.

## Reading the verdicts

| Verdict | Meaning |
|---|---|
| `SNIPE` / `COPY` | EV lower bound > `verdict.min_ev_sol` on enough history |
| `COPY_FILTERED` | profitable only with the reported filter (validated on unseen positions) |
| `MARGINAL` | positive mean, but the lower bound isn't — size down or wait for data |
| `AVOID` | negative EV for you after latency, fees and tips |
| `INSUFFICIENT_DATA` | fewer than `snipe.min_launches` / `copy.min_positions` |
| `ALLOW` / `BLOCK` | your manual overrides (a blocked *funder* blocks its fresh wallets too) |

Launch outcomes (sniper's view): **rinse** = dev + same-slot bundle wallets dumped within
`rinse_window_secs`; **rug** = they dumped later; **runner** = your position hit `runner_multiple`
before insiders dumped; **graduated** = curve completed; **dead** = nobody came; **chop** = the rest.

## Limitations

- Copytrading simulates pump.fun bonding-curve and PumpSwap trades. Positions on other DEXes
  (Raydium, Meteora, …) are counted as unsimulated, not guessed.
- Counterfactuals assume other traders' token amounts would not change because of you. That's
  accurate for normal sizes and conservative-to-neutral for large ones; check the size sweep.
- Snipes held past migration are valued on the PumpSwap pool where trade data exists, else at the
  last known price.
- Insiders are the dev wallets, wallets that co-sign the create transaction and, with transaction
  fingerprints, creation-slot buyers paid for or funded by the team plus untipped buys bundled right
  behind a tipped create. Without fingerprints (live-only data) every creation-slot buyer counts as
  an insider. Wallets the dev funded in other slots are only linked with `--family`.
- The bribe sweep assumes you are fast enough to land in the same slots as the snipers you outbid;
  fees decide ordering among equally fast bots (the report shows how often the higher bribe actually
  landed first).
- Past behaviour is evidence, not a guarantee. Deployers adapt, which is why recent-behaviour
  warnings and walk-forward numbers exist.

## Development

```bash
pip install -e ".[dev]" && pytest          # tests use real mainnet fixtures + synthetic markets
python scripts/update_idl.py               # refresh the vendored pump.fun IDLs after a program upgrade
```

Layout: `solana/` (RPC, IDL decoding, normalization), `ingest.py` (backfills), `store.py`
(SQLite), `sim/` (market paths, entries/exits), `analysis/` (launches, deployer, copytrade,
optimizer, policy backtest, audit), `service.py` (orchestration), `live.py`, `api.py`, `agent/`,
`cli.py`.
