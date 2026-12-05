# Copy list live copier Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The book trades the daily copy list: one OKTech copy sniper per listed trader, on the trader's buys of
0.95 SOL or more, 0.2 SOL a buy at a 0.01 SOL bid, sold 10 s after the buy. It is switched on only by
`[book] source = "copylist"`.

**Architecture:** A small module, `book/copylist.py`, turns today's (else yesterday's) `list_<day>.json` into the
rows the book ranks. It keeps one wallet per trader, the paper's `keep="trader"` choice, and also holds the copy
list's arm name and exit. With `[book] source` set to `copylist`, `plan_book` takes those rows in place of the
qualify verdicts. Every wanted wallet goes on the `copylist` arm at `[book] copylist_fill_sol` with the copy list's
exit. `book run` reads the list file in that mode and sends the owner one message per run. A reader,
`snipetech copylist landing`, judges the landing test from the measured fills.

**Tech Stack:** Python 3.11+, pytest. Existing code: the book (`book/policy.py`, `book/run.py`, `book/switch.py`),
the copy list's files (`copylist/store.py`), the OKTech calls through `Service` (faked in tests).

**Spec:** `docs/superpowers/specs/2026-12-05-copy-list-design.md`, section "The live copier (second plan)". Paper
numbers: `docs/research/2026-12-05-copy-list-holdout.md`, "The repo's copy list (18:20)".

## Global Constraints

- Nothing here creates, starts or stops a sniper outside the book's existing live path. Tests use fakes only: no
  OKTech, no RPC, no network.
- The defaults leave today's book exactly as it is. `[book] source = "verdicts"` is the default; with it nothing
  changes and the `copylist` arm is never assigned.
- Exact values:
  - arm `copylist` = `{"priority": 0.001, "tip": 0.009}`, a 0.01 SOL bid;
  - `copylist_fill_sol = 0.2`, `copylist_min_leader_sol = 0.95`, `copylist_max_traders = 80`;
  - the exit `{"max_hold_secs": 10.0, "stop_loss": 0.35, "copy_exit": False}`, named `hold10-stop35`.
- One wallet per trader, chosen the way `copylist.paper.paper_day(keep="trader")` chooses: the listed wallet with
  the most window copies, ties going to the smallest address.
- The list read is today's (the UTC date of the run's `now`), else yesterday's. Nothing older is ever read. When the
  newest of the two files exists but cannot be read, nothing is traded.
- Owner-only (`config.never_tunable`): `book.source`, `book.copylist_fill_sol`, `book.copylist_min_leader_sol`,
  `book.copylist_max_traders`, and every `book.bid_arms.copylist.*` key.
- Repo rules: tests first; `.venv/bin/pytest -q -n 4` green; doc prose lines at most 120 characters; no model names
  in repo files.

## Review Focus

1. **The list file is missing, a day old, two days old, or broken** (not JSON, an entry without a wallet). The book
   then wants nobody: snipers that hold nothing are stopped, and an old or half-read list is never traded. Tests:
   Task 1 (`latest_listing`, `book_rows`) and Task 3 (a run with no list, a run with a broken list).
2. **The source is switched between runs while snipers run.** Verdict snipers not on the list are stopped only when
   they hold nothing. A listed wallet's running verdict sniper is kept until spent. Test: Task 2.
3. **The fee-share rule must not resize the copy list's fill.** 0.2 SOL at a 0.01 bid is 5 % in fees and stays
   0.2 SOL: the standing yes caps a test buy at 0.2 SOL, and the book's rule would make it 0.33. Test: Task 2.
4. **A trader's chosen wallet changes from one day's list to the next** while yesterday's sniper still runs. The
   trader keeps one sniper: the new wallet waits until the old sniper is stopped. Test: Task 2.
5. **The owner's phone.** Forty traders would mean about 80 Telegram lines in the first run and two for every buy
   after it. In copylist mode the owner hears one message per run. Test: Task 3.

---

### Task 1: The book's reading of the copy list

**Files:**
- Create: `src/snipetech/book/copylist.py`
- Modify: `src/snipetech/config.py` (`BookConfig`, `NEVER_TUNABLE_KEYS` / `never_tunable`)
- Test: `tests/test_book_copylist.py`

**Interfaces:**
- Produces, in `book/copylist.py` (this module imports nothing from `book/policy.py`; policy imports it):
  - `COPYLIST_ARM: str = "copylist"`
  - `COPYLIST_EXIT_NAME: str = "hold10-stop35"`
  - `COPYLIST_EXIT_PARAMS: dict = {"max_hold_secs": 10.0, "stop_loss": 0.35, "copy_exit": False}`
  - `latest_listing(folder: Path, today: date) -> tuple[date, dict] | None`
  - `book_rows(listing: dict, min_leader_sol: float) -> list[dict]`
  - `trader_links(listing: dict) -> dict[str, list[str]]`
- Produces, in `config.py`: `BookConfig.source: str = "verdicts"`, `copylist_fill_sol: float = 0.2`,
  `copylist_min_leader_sol: float = 0.95`, `copylist_max_traders: int = 80`. The `bid_arms` default gains
  `"copylist": {"priority": 0.001, "tip": 0.009}`.

What each function does:
- `latest_listing`: the newest of `list_<today>.json` and `list_<today - 1 day>.json` that exists decides, read with
  `copylist.store.read_json`. If it does not parse, or is not a dict with a `listed` list, the answer is None. It
  never falls back past a broken newer file and never reads an older day. No folder: None.
- `book_rows`: one row per trader of the listing's `listed` entries (`wallet`, `copies`, `mean`, `trader`; a missing
  `trader` is the wallet itself). Each row is `{"wallet", "score": mean, "trader", "copies", "copy_plan":
  {"min_leader_sol": min_leader_sol, "lab_version": <the listing's day as the int YYYYMMDD>, "list_day": <day
  string>}}`. Rows are sorted by score, highest first, then by wallet. It raises ValueError on an entry without a
  wallet, on a mean that is not a finite number, or on a listing without a valid `day`: a broken file is never read
  in part.
- `trader_links`: for every trader with two or more listed wallets, each of those wallets maps to the trader's other
  listed wallets. A trader with one wallet is absent. This is the `actors` input of `BookInputs`.

- [ ] **Step 1: Write the failing tests** in `tests/test_book_copylist.py`:
  - `test_book_rows_one_wallet_per_trader`: trader T1 lists `a` (30 copies, mean 0.20) and `b` (40 copies, mean
    0.15); trader T2 lists `c` (25 copies, mean 0.30). Expect wallets `["c", "b"]`.
  - `test_book_rows_tie_goes_to_smallest_address`: two wallets of one trader with equal copies; the smaller address
    is kept.
  - `test_book_rows_copy_plan`: for day `"2026-12-05"`, `copy_plan == {"min_leader_sol": 0.95, "lab_version":
    20261205, "list_day": "2026-12-05"}`.
  - `test_book_rows_refuses_a_broken_entry`: no `wallet` raises ValueError; `mean` NaN raises ValueError.
  - `test_latest_listing_today_else_yesterday`: today's file wins over yesterday's; with only yesterday's,
    yesterday's is read; a file two days old alone gives None; no folder gives None.
  - `test_latest_listing_broken_newest_gives_none`: today's file holds `not json` and yesterday's is good: None.
  - `test_trader_links`: T1's two wallets map to each other; T2's single wallet is absent.
  - `test_copylist_exit_passes_validate_exit`: `oktech.validate_exit(COPYLIST_EXIT_PARAMS) == []` and
    `oktech.validate_exit(COPYLIST_EXIT_PARAMS, Config()) == []`.
  - `test_book_config_copylist_defaults`: the four new fields and the `copylist` arm have the values above, and
    `Config().book.source == "verdicts"`.
  - `test_copylist_settings_load_from_toml`: a config file with `[book] source = "copylist"` and
    `copylist_fill_sol = 1.0` loads with those values (use the loader the other config tests use).
  - `test_copylist_keys_are_owner_only`: `never_tunable` is not None for `book.source`, `book.copylist_fill_sol`,
    `book.copylist_min_leader_sol`, `book.copylist_max_traders` and `book.bid_arms.copylist.tip`.

- [ ] **Step 2: Run them to see them fail**

  Run: `.venv/bin/pytest tests/test_book_copylist.py -q`
  Expected: FAIL (ImportError: no module `snipetech.book.copylist`).

- [ ] **Step 3: Implement `book/copylist.py` and the config fields.** Write each new `BookConfig` field with a
  one-line comment in the style of its neighbours. `never_tunable` answers the copy list's arm with "the copy list's
  bid is the one its paper scored"; the four fields join `NEVER_TUNABLE_KEYS`.

- [ ] **Step 4: Run the tests to see them pass,** then the whole suite:
  `.venv/bin/pytest tests/test_book_copylist.py -q`, then `.venv/bin/pytest -q -n 4`. Expected: PASS; no other test
  changes.

- [ ] **Step 5: Commit** `feat(book): read the daily copy list as the book's rows, one wallet per trader`

### Task 2: `plan_book` trades the list when the source is copylist

**Files:**
- Modify: `src/snipetech/book/policy.py`
- Test: `tests/test_book_policy_copylist.py`

**Interfaces:**
- Consumes: Task 1's `COPYLIST_ARM`, `COPYLIST_EXIT_NAME`, `COPYLIST_EXIT_PARAMS`; `book_rows` and `trader_links`
  shapes (rows as `BookInputs.qualified`, links as `BookInputs.actors`).
- Produces: `policy.COPYLIST_EXIT = ExitChoice(COPYLIST_EXIT_NAME, dict(COPYLIST_EXIT_PARAMS), "copylist", <reason in
  plain words: the copy list's 10 s sale, the copy exit off, a 35 % stop behind the timer>)`. Task 3 sends any exit
  whose `source` is `"copylist"` with its params.

Behaviour:
- **Verdict mode** (`cfg.source` anything but `"copylist"`) is unchanged, except that `usable_arms` never contains
  `COPYLIST_ARM`, and the arm notes at the top of `plan_book` never mention it.
- **Copylist mode** (`cfg.source == "copylist"`):
  - ranking: `rank_wallets` on `replace(cfg, max_wallets=cfg.copylist_max_traders, min_score=-inf)`. The list's own
    rule chose the wallets, so the verdict bar does not apply. Live pauses apply as in verdict mode.
  - arms and fill: every bookable wallet is on `COPYLIST_ARM`, and its fill is `cfg.copylist_fill_sol` exactly. The
    fee-share sizing (`fill_for`) is not applied. A fill of 0 or less, or one that is not a finite number, makes
    each wanted wallet a `skip` with reason "no copy list fill is set", and nothing is created.
  - creates: `exit=COPYLIST_EXIT`, `min_sol=plan_floor(copy_plan)` (0.95 from the rows), reason
    `ranked #<k> on the copy list`.
  - Everything else is exactly as in verdict mode: the stops, the kill path, holders, retire and restart, one sniper
    an actor (here the actors are a trader's wallets), cannot-pay, non-coin, overlap with other snipers.

- [ ] **Step 1: Write the failing tests** in `tests/test_book_policy_copylist.py`. Build `BookInputs` the way
  `tests/test_book_policy.py` does, with money enough for a 0.2 SOL curve buy, and `BookConfig(source="copylist")`.
  - `test_copylist_creates_one_sniper_per_row`: three rows and no snipers give three `create` actions, each with
    `arm == "copylist"`, `fill_sol == 0.2`, `min_sol == 0.95` and `exit == COPYLIST_EXIT`.
  - `test_copylist_fill_is_not_resized_by_the_fee_rule`: `max_fee_share=0.03` and fill 0.2 still create at 0.2.
  - `test_copylist_caps_traders_not_wallets`: `copylist_max_traders=2`, `max_wallets=1` and three rows give two
    creates, for the two highest scores.
  - `test_copylist_ignores_the_verdict_bar`: `min_score=0.5` and rows with score 0.12 still create.
  - `test_copylist_zero_fill_creates_nothing`: `copylist_fill_sol=0` gives no `create`, and a `skip` naming it.
  - `test_same_trader_waits_for_its_running_sniper`: rows hold wallet `B`; `actors` link `B` and `A`; a running
    book sniper of `A` exists. With the wallet flat: no create for `B` (the reason contains `ONE_SNIPER`) and a
    `stop` for `A`. With the wallet holding a coin: `A` is kept and `B` still not created.
  - `test_switch_from_verdicts`: running `control` snipers for `X` (not listed) and `L` (listed), wallet flat. `X`
    gets `stop`; `L` gets `keep`, with a reason saying its arm changes to `copylist` when it is spent.
  - `test_copylist_kill_path_as_verdicts`: equity below the floor gives the kill action and `stop` for every flat
    active book sniper.
  - `test_verdict_mode_never_uses_the_copylist_arm`: verdict mode with a `bid_model` that favours `copylist`
    (`n` 100, `p75_pos` 0) creates on `control`, and no note mentions `copylist`.

- [ ] **Step 2: Run them to see them fail**

  Run: `.venv/bin/pytest tests/test_book_policy_copylist.py -q`
  Expected: FAIL (creates on `control`, fill 0.333, no `COPYLIST_EXIT`).

- [ ] **Step 3: Implement it in `policy.py`.** Read the mode once at the top of `plan_book`, and keep the copylist
  differences in the ranking, the arm table and the create. Do not fork the function.

- [ ] **Step 4: Run them to see them pass,** then the book's other tests and the suite:
  `.venv/bin/pytest tests/test_book_policy_copylist.py tests/test_book_policy.py tests/test_book_one_actor.py -q`,
  then `.venv/bin/pytest -q -n 4`.

- [ ] **Step 5: Commit** `feat(book): with [book] source copylist the book books the list's traders`

### Task 3: `book run` reads the list and tells the owner once a run

**Files:**
- Modify: `src/snipetech/book/run.py`, `src/snipetech/book/switch.py` (`book_line`)
- Test: `tests/test_book_run_copylist.py`

**Interfaces:**
- Consumes: Task 1's `latest_listing`, `book_rows`, `trader_links`, `COPYLIST_ARM`; `copylist.store.root(cfg)`;
  Task 2's `COPYLIST_EXIT` and copylist-mode `plan_book`.
- Produces: `RunMessage(inner: Notifier)`, a notifier that collects every `send(text)` and has `flush()`. `flush`
  sends one message: the lines joined by newlines, cut at 3,500 characters with `… (<n> more lines in the notes)`.
  Nothing collected means nothing is sent.

Behaviour:
- **In copylist mode** `_run_book`:
  - reads `latest_listing(store.root(cfg), <the UTC date of now>)`;
  - sets `bookable = book_rows(listing, b.copylist_min_leader_sol)`, `actors = trader_links(listing)`, `twins = {}`;
  - reads the non-coin traders for the list's wallets as it does today;
  - does not read the qualify verdicts (`seen["stale"] = 0`) and adds `seen["list_day"]` (None without a list).
- **No list, or a broken one** (None, or ValueError from `book_rows`): `bookable = []` and `actors = {}`. A note goes
  out once a day: "[book] no copy list for today or yesterday: no trader is wanted", or "[book] the copy list of
  <day> cannot be read: <error>". The plan then stops the snipers that hold nothing, because none is wanted.
- **The exit.** `_sent_exit` checks a `"copylist"` exit with `validate_exit(params, cfg)` like a wallet's own. On a
  problem it returns a marker, and the create is skipped with a once-a-day note: no other exit is ever sent in its
  place. The create sends a copylist exit as `exit_params`, with `name` set to its name.
- **The bid.** A copylist create sends the arm's bid exactly: `priority_fee` and `tip` from
  `policy.arm_bid(b.bid_arms[COPYLIST_ARM])`, not `fee_floor`. The fee policy may raise a floor on evidence, and the
  paper priced 0.01.
- **Messages.** `run_book`, in copylist mode, wraps the notifier, its own or `from_env(paths)`, in `RunMessage`, and
  calls `flush()` in a `finally`. Verdict mode keeps one message per line.
- **`book_line`, in copylist mode,** says in plain words that the book trades the copy list (the rule from the
  listing is not needed): one sniper per listed trader, on the trader's buys of `copylist_min_leader_sol` SOL or
  more, `copylist_fill_sol` SOL a buy at a 0.01 SOL bid, sold 10 s after the buy with a 35 % stop behind the timer.
  It keeps the stops and the relied-on / spare / never-strand sentences it has today.

- [ ] **Step 1: Write the failing tests** in `tests/test_book_run_copylist.py`, with the fakes of
  `tests/test_book_run.py` (its fake Service, balances and notifier). Write the list files with
  `copylist.store.write_json` into `<data>/copylist/`.
  - `test_run_reads_todays_list_and_creates`: today's list with two traders. Live mode creates two snipers through
    `oktech_copylist`: the spec string ends `:book:0.95:hold10-stop35`, `exit_params == COPYLIST_EXIT_PARAMS`,
    `buy_sol == 0.2`, `tag == "arm:copylist"`, `priority_fee == 0.001`, `tip == 0.009`.
  - `test_run_with_no_list_wants_nobody`: no list file and one running book sniper, wallet flat. No create, and that
    sniper is stopped.
  - `test_run_with_a_broken_list_wants_nobody`: today's file is `not json`. Same outcome as no list, plus the note.
  - `test_run_reads_yesterdays_list_after_midnight`: only yesterday's file. It is read.
  - `test_run_sends_one_message`: two creates and two starts give one `send`, holding all four lines.
  - `test_verdict_run_still_sends_each_line`: the same plan in verdict mode gives one `send` per line.
  - `test_book_line_names_the_copy_list`: in copylist mode `book_line` contains `copy list`, `0.95` and `10 s`.

- [ ] **Step 2: Run them to see them fail**

  Run: `.venv/bin/pytest tests/test_book_run_copylist.py -q`
  Expected: FAIL.

- [ ] **Step 3: Implement it in `run.py` and `switch.py`.**

- [ ] **Step 4: Run them to see them pass,** then the book's tests and the suite:
  `.venv/bin/pytest tests/test_book_run_copylist.py tests/test_book_run.py tests/test_audit_book.py -q`, then
  `.venv/bin/pytest -q -n 4`.

- [ ] **Step 5: Commit** `feat(book): book run trades today's copy list and sends one message a run`

### Task 4: `snipetech copylist landing`

**Files:**
- Create: `src/snipetech/copylist/landing.py`
- Modify: `src/snipetech/cli.py` (the `copylist` parser and `_copylist`)
- Test: `tests/test_copylist_landing.py`

**Interfaces:**
- Produces: `landing_verdict(rows: list[dict], need: int = 10, pass_at: int = 7) -> dict`, a pure function. `rows`
  are the arm's buy fills in time order, each with `ts`, `sig`, `wallet_copied` and `trades_behind` (an int or
  None). It judges the first `need` rows and returns `{"fills", "judged", "first_or_one_behind", "unknown",
  "median_behind", "verdict", "rows"}`:
  - `verdict` is `waiting` while fewer than `need` fills exist, `pass` at `pass_at` or more with `trades_behind` of
    0 or 1, and `fail` otherwise;
  - a None `trades_behind` counts as unknown, never as landed;
  - `median_behind` is the median of the known ones, or None.
- Produces the CLI action `snipetech copylist landing [--since WHEN] [--json]`:
  - `WHEN` is `YYYY-MM-DDTHH:MM` (UTC) or unix seconds; the default is the arm's first fill;
  - it reads `fills` read-only: `bid_arm = 'copylist'`, buys only, `ts >= since`, ordered by `ts`;
  - it prints the verdict. `landing` needs no `--day`.

- [ ] **Step 1: Write the failing tests** in `tests/test_copylist_landing.py`:
  - `test_eight_of_ten_pass`: behind `[0, 1, 1, 2, 0, 1, 3, 0, 1, 1]` gives `pass` with 8.
  - `test_six_of_ten_fail`.
  - `test_nine_fills_wait`.
  - `test_unknown_place_is_not_landed`: seven landed and three None give `pass` with `unknown == 3`; six landed and
    four None give `fail`.
  - `test_only_the_first_ten_are_judged`: twelve fills whose last two are landed and whose first ten have six landed
    give `fail`.
  - `test_cli_counts_only_copylist_buys_since`: a store with `copylist` buys, `control` buys, a `copylist` sell and
    one `copylist` buy before `--since`. `--json` counts only the `copylist` buys from `--since` on. Check the
    side's stored spelling in `measure/` before writing it.

- [ ] **Step 2: Run them to see them fail**

  Run: `.venv/bin/pytest tests/test_copylist_landing.py -q`
  Expected: FAIL (no module `snipetech.copylist.landing`).

- [ ] **Step 3: Implement `landing.py` and the CLI action.** Handle `landing` before `_copylist`'s `--day` check. In
  the `copylist` command's help text, keep "it trades nothing" for the command itself, and add that the book trades
  the list when `[book] source` is `copylist`, and what `landing` judges.

- [ ] **Step 4: Run them to see them pass,** then the suite: `.venv/bin/pytest tests/test_copylist_landing.py -q`,
  then `.venv/bin/pytest -q -n 4`.

- [ ] **Step 5: Commit** `feat(copylist): judge the copy list's landing test from the measured fills`

### Task 5: The record

**Files:**
- Modify: `docs/architecture.md`: a new last section, "## The copy list's live copier ([book] source copylist)".
  It covers: what the book reads and when; one wallet per trader and why (84 % of same-slot groups are one trader;
  the paper's `keep="trader"` made +23.31 a day against +22.72); the arm, fill, floor and exit; the 35 % stop as a
  departure from the paper's plain 10 s sale, kept because a price stop is the one exit not seen failing on a
  sniper's last buy (oktech.py, `EXIT_MAX_STOP_LOSS`); the known gap of about 21 second buys a day; one message a
  run; `copylist landing`.
- Modify: `docs/live-recipe.md`: an entry "Planned, not started: the copy list's landing test". It gives the
  settings as the server's config must hold them (`[book] source = "copylist"`, `copylist_fill_sol = 0.2`,
  `daily_risk_sol = 2.0`, which halts the book after 10 buys, `day_stop_sol = 2.0`); what it tests (7 or more of
  10 first or one behind); the stop rule; and that the entry is written again with every fill when it starts.
- Modify: `docs/roadmap.md`: one top section (what exists, what is not proven, what the owner does next). Also
  `README.md` (the book's line), `docs/index.md` (this plan's row) and the spec's live-copier section (a line
  pointing here, and the decisions: one wallet per trader, the 35 % stop, the second buys).
- Test: none of these files is read by a test. Run `git diff --name-only` before committing.

- [ ] **Step 1: Write the docs** with the numbers above, every prose line at most 120 characters.
- [ ] **Step 2: Check** that no added line exceeds 120 characters or names a model.
- [ ] **Step 3: Commit** `docs: the copy list's live copier, its landing test and what is not proven`

---

## Not in this plan (said so the gap is visible)

- **One sniper per coin across traders.** Live, each trader's sniper buys on its own, so about 21 buys a day (18 days
  of 16 Nov - 3 Dec, against 301 once-per-coin buys) are a second buy of a coin another trader's copy already holds.
  The paper does not count them. One sniper following many wallets with OKTech's `ctbotMinWallets` 1 and
  `singleSnipe` would close it; that is OKTech playbook questions 7 and 20, unanswered.
- **The 35 % stop's effect on the paper.** The copies hold only the price at the 10 s sale, not the path before it.
- **The exit's name in the measured fills.** `measure/exits.preset_name` calls a timer with a stop and no copy exit
  `custom`, so the fills of this arm are `custom`, and the exit shadow does not replay them.
- **Turning it on.** That is the owner's step, or a standing-yes test of at most 0.2 SOL a buy written into
  `docs/live-recipe.md` before it starts. Neither happens in this plan.
