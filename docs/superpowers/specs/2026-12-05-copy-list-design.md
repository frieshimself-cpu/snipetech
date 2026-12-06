# The daily copy list on the server: design

5 Dec 2026. Study CT part 5e (docs/research/2026-12-05-copy-list-holdout.md) found a daily copy list that pays on paper:
every wallet with at least 20 copies in the 7 days before, averaging more than +0.10 SOL a strict 1 SOL copy, copied
the next day one trade behind its buys of 0.95 SOL or more, each coin once, sold 10 s after our buy. Four independent
checks put it at about +15 to +29 SOL a day at 1 SOL. It was computed in a session's scratch folder, from PumpFunData
files, with scripts that are not in the repo. This design moves it into the repo so that the server computes the list
and papers it by itself every day, and it sets out the live copier the list will feed.

The owner's standing rule ("Figure it all out urself", 10 Nov) is why no design approval is asked for. The owner's yes
is still needed before any live step beyond the standing yes for small tests (CLAUDE.md, rule 1).

## Goal

1. `snipetech copylist` builds each day's copies from the server's tape (or from PumpFunData files), chooses the next
   day's list, and papers the lists, with the same numbers as the research scripts on the same trades.
2. A timer runs it every hour (`copylist daily`), building each day as soon as the tape's copy covers it, so the
   list never depends on a session.
3. The live copier's route is designed here; it is built in a second plan, after the first landing test.
   Corrected 6 Dec: the second plan built the copier on 5-6 Dec, before any landing test, because the landing test
   runs through it (docs/superpowers/plans/2026-12-05-copylist-live-copier.md). No server runs it yet.

## Decisions

**Port the research engine, do not adapt the lab.** The lab (`analysis/lab.py`, `lab.collect`) lands, prices and
charges costs differently, and it is too slow for the whole market (one narrow rule took 17 minutes). The research
engine was checked four times and runs the whole market in minutes a day. The port covers exactly what produced the
checked numbers:
- `engine_lead.py`: `prep_curve` and `tx_index`, the order of each coin's trades and their transactions;
- `ct5_market.py`: loading, companions (the habit rule), the PumpSwap sale of coins that leave the curve;
- `ct5_place_size.py` and `ct5_place_mixed.py`: the places C1 and A1, sizes, strict and mixed pricing, costs, once
  while held;
- `ct5_place_list.py`: the list rule and each coin once.

The scripts live in the scratchpad (`dune/tracks/CT0/`); the first task copies them, unchanged, to
`docs/research/code/ct5/` so the port has a fixed reference in the repo.

**numpy and pyarrow only.** The package depends on numpy and pyarrow, not pandas or duckdb. The scripts use pandas and
duckdb for loading and frames; the port does the same work with `pyarrow.parquet`, `pyarrow.compute` and numpy sorts.

**One frame, two readers.** The engine takes one table of curve trades in block order:

| Column | Meaning |
|---|---|
| `m` | mint |
| `s` | slot |
| `o` | order inside the slot (tape: `pos`, then `ev`; PumpFunData: the reserves chain, as the scripts order it) |
| `sig` | transaction id (groups trades into transactions) |
| `w` | wallet |
| `et` | 0 create, 1 swap, 2 curve complete (the scripts' codes) |
| `buy` | bool |
| `sol`, `tok`, `fee` | lamports, raw coins and fee lamports of the trade |
| `vs`, `vt` | virtual SOL and coin reserves after the trade |
| `rs`, `rt` | real SOL and coin reserves after the trade |
| `may` | the coin was created in mayhem mode |
| `ts` | unix seconds |

- `copylist.frame.from_pumpfundata(paths)` reads the hourly files under `<data>/history/pumpfundata/` (the research's
  source; also used to start a new server's first week). It reads both the vendor's files (with `signature`) and the
  research's slim files (with `sig8` and `row`), and gives both the same transaction ids.
- `copylist.frame.from_tape(db_path, t0, t1)` reads `trades`, `launches` and the completions table. The recorder keeps
  the curve's real SOL reserve (`trades.r_quote_after`, from 5 Dec; NULL means not recorded). On rows recorded before
  it, `rs = vs - 30 SOL` holds on standard curves only, and mayhem copies go unpriced (check reports them apart). The
  strict sale is capped by `rs`, so valuing a mayhem coin strictly did not avoid the gap. The tape holds a day whole
  only where the recorder says so (its coverage records): see **Recorder gaps**.
- `snipetech copylist check --day D` compares the two readers' copies for a day both hold, before the tape is trusted.

**Recorder gaps.** A day's source may not hold every trade. The recorder misses what an outage or a disconnect leaves
out and its replay does not make up; its PumpSwap side skips stretches while its valve is shut or its subscription is
down; a vendor hour file can be missing. The build reads where its source holds every trade (`copylist/coverage.py`):
- the curve holes: on the tape, what the spans of its coverage record `tape` leave out of the 25 hours read (all of
  them when the copy has no record); in the vendor's files, each missing curve hour of the day (the next day's first
  hour missing is where the data ends, as before: the copies selling past it are left out at the data end);
- more than an hour of curve holes inside the day (`COPYLIST_MAX_HOLE_SECS`) refuses the day before a lab slot is
  taken, naming the holes in UTC; up to an hour, the day is built and every copy whose stretch, from the leader's buy
  to our sale, touches a hole is left out (after once while held: a copy we would have held still blocks the coin);
- a graduated copy is also left out when the source does not hold its coin's PumpSwap trades from the curve's
  completion to our sale plus a second: the tape's record `tape:amm_recent`, read as the lab reads it, or a vendor
  PumpSwap file for every hour of that stretch;
- the copies' metadata says what was missing, beside `left_out_data_end`: `left_out_gap`, `left_out_amm_gap`,
  `uncovered_secs`, `amm_uncovered_secs` and the holes. `list` and `paper` name a window day with a hole or a copy left
  out as partial, the way they name a missing day; `paper` also writes its own day's numbers (`coverage`); `check`
  compares only the copies both sources hold whole.

**Companions from earlier days only.** The scripts counted companion pairs over all 26 days, so a copy on 16 Nov used
habits seen in December (the look-ahead check, L2). The port keeps each day's pair counts and gives day D the pairs
counted on the 28 days before D (D - 28 days up to D - 1). On the 7-day list this cost about 1 SOL a day. The research
used at most 26 days, and a server's memory stays bounded: 3.6 GB at 24 days of pairs, and growing.

**Per-day files, not the database.** Under `<data>/copylist/`:
- `copies_<day>.parquet`: one row per copy and landing (C1, A1), the scripts' columns: strict and mixed nets at 0.2,
  1 and 2 SOL, `between`, `n_after`, `n_next`, `grad`, `may`, `race`, `launch`;
- `pairs_<day>.parquet`: that day's companion counts;
- `list_<day>.json`: the rule, the listed wallets with copies and means in the window, their traders;
- `paper_<day>.json`: the day's paper for each list.

A day of copies is about 115,000 rows; Parquet keeps them small and fast, and the live database stays as it is.

**Races are flagged, and the paper counts them as failed.** At the real place 4 of 5 sampled race buys landed at or
after the transaction that completes the curve. The list's choice keeps the scripts' value (so the lists match the
research); the paper prices a race with no transaction between our C1 place and the one that completes the curve
(`race_gap0`, the reproduce review's gap 0) as a failed buy that costs only the bid and a transaction fee.

**The paper judges three lists, two ways.** The lists: 7 days and +0.10 (first choice), 14 days and +0.10, and the
07:15 rule (7 days and +0.05). Each coin once, 1 SOL, a 0.01 bid, mixed pricing, the checked penalty at 0.01
(−0.0503) taken off and named. That is the checked penalty without the completion races: the research's −0.056
already contains them, and the paper prices each gap-0 race itself as a failed buy, so −0.056 counted them twice.
Two ways of keeping one copy of a coin:
- the files' order, as the research did;
- one wallet per trader (the trader's wallet with the most copies in the window), the planned live setup.

**Traders.** Wallets that buy the same coin in the same slot on half or more of the smaller one's copies, at least 10
times in the window, are one trader (the robustness review's rule). The list and the paper report the five largest
traders' share every day.

**Wiring.** `copylist` joins `ops.ALLOWED`. A build takes a lab slot (`analysis/lab_lock.py`), marked as the
machine's own work so the research agents give way to it: a day of whole-market trades is held in memory. The commands
are `copylist build`, `list`, `paper`, `check` and `daily`. A unit `snipetech-copylist` runs `copylist daily` every
hour at :47 UTC; it joins `ops.UNITS` and `ops.HOLD_UNITS`, so a deploy waits for it, and `deploy/setup.sh` switches
its timer on (it writes research files only, trades nothing and reads no key). Each run reads the date once
(D = yesterday) and catches up the last five days:
- each day without its copies file is built from the tape, oldest first, so a day's companions include the day before;
- today's list is written when the run built a day or the list is missing;
- each day with copies and no paper is papered.

A day whose source falls short (the copy ends before D + 1 01:00, more than an hour of recorder holes) is refused with
its reason, writes nothing, and is tried again the next hour; the run goes on to list and paper. Why hourly, not at a
fixed hour: a day's build needs the trades up to 01:00 the next day, read from the tape's copy (`<stem>.ro.db`), never
the live database. The copy is taken by the operator round's `snapshot-db --limit-secs 7200`, started every 30
minutes, when one is due (every 3 hours). On the old server a copy took 13.7 minutes on 11 Nov (46 GB) and 41-69
minutes on 18-20 Nov, longer each day, so the copy that covers D + 1 01:00 lands between about 01:40 and 05:30, and
later as the database grows. The snapshot timer's own unit (20 minutes) no longer fits a copy, and once a copy takes
more than 96 minutes the next is not started (`infra/snapshot_db.py`: the last copy's time and a quarter more must fit
the 7200 s). A fixed hour lost the day, and its list, whenever the copy came late; the hourly run builds the day from
the first copy that covers it.

## The live copier (second plan)

- **Route: OKTech snipers through the book.** OKTech lands in the leader's block. Our own buyer reacts to a landed buy
  and lands about 30 places behind in a crowded block (docs/own-buyer.md), far behind the place the list was priced at.
- **One sniper per trader, not per wallet.** 84 % of the list's same-slot groups are one trader's wallets; one sniper
  each would buy one coin several times in a slot.
- **Settings:**
  - leader floor 0.95 SOL; a 0.01 bid;
  - a 10 s timed exit: `holdN` exists, but `validate_exit` demands a stop-loss, so it needs a 35 % stop or a reviewed
    exception;
  - 0.2 SOL a buy in the landing test (the standing yes); 1 SOL only with the owner's yes.
- **The book's wanted set** comes from `list_<day>.json` for an arm `copylist` (the book keeps 6 wallets today; OKTech
  allows 200 snipers a key). Corrected 6 Dec: 200 is OKTech's cap on all tasks a key; it runs at most 40 at once
  ("40 running / 200 tasks", docs/oktech-audit-2026-11-06.md), and takes 20 creates a minute.
- **Open, for OKTech:** can one sniper follow many wallets, or skip a coin the wallet already holds (playbook questions
  7 and 20)? Either would give each coin once across traders.
- **Built on 5-6 Dec, before any landing test** (docs/superpowers/plans/2026-12-05-copylist-live-copier.md). How it
  works: docs/architecture.md, "The copy list's live copier ([book] source copylist)". The decisions:
  - one wallet per trader: the trader's listed wallet with the most copies in the window, a tie going to the smallest
    address, as the paper's `keep="trader"` chooses (+23.31 SOL a day against +22.72 for the files' order, over the
    18 whole days at 1 SOL); a trader's wallets are linked across today's and yesterday's lists;
  - the 35 % stop stays behind the 10 s timer, not waived: a price stop is the one exit not seen failing on a
    sniper's last buy (oktech.py, `EXIT_MAX_STOP_LOSS`); what it does to the paper's numbers is not known;
  - the second buys stay open: each trader's sniper buys on its own, so about 21 buys a day (16 Nov - 3 Dec, beside
    about 301 once-per-coin buys a day) are a second buy of a coin another trader's copy holds; the paper does not
    count them, and the OKTech questions above would close the gap;
  - the bid (0.001 + 0.009), the fill (0.2 SOL) and the floor (0.95 SOL) go out exactly, only the owner sets them,
    and at most 40 traders run at once, the best by list mean (80 until 6 Dec, read from the 200 tasks above). On the
    repo's own paper at 1 SOL over the 18 whole days, the best 40 make +23.15 SOL a day against +23.31 for every
    listed trader (worst day +11.40 for both): the cap costs about 0.2 SOL a day, under 1 %;
  - added 6 Dec, after the final review: a run makes at most 18 snipers, and the rest wait for the next run; a list is
    traded only when chosen from a whole window (`copylist_min_window_days`, 7 days); the landing test ends itself at
    `copylist_stop_after_buys` buys (its paste sets 10); and the book makes, starts and stops nothing while OKTech
    lists no wallet under the name its creates give (the address cannot be checked).

## Testing

- **Synthetic markets** for each rule: the place one trade behind across the block's end, a companion inside the
  leader's run, a launch copy, once while held, a race, a mayhem coin, the costs. Each has a value worked out by hand.
- **A real-data regression.** A slice of the research's PumpFunData files (a few hours, a few dozen coins with
  leaders' buys), with the research scripts' own output for that slice, generated once in the scratchpad and stored
  under `tests/fixtures/copylist/`. The port must match it column by column.
- **The tape reader** against the tape fixtures already in `tests/fixtures/`.
- `.venv/bin/pytest -q -n 4` green before every push.

## Not in this design

The SOL reading; landings other than C1 and A1; the block readings (the paper takes the checked penalty; reading the
place from the tape's `pos` and fees comes later); the live copier's code (built since, by the second plan:
docs/superpowers/plans/2026-12-05-copylist-live-copier.md).
