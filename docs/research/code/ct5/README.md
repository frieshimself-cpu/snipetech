# The research scripts behind the daily copy list (study CT, part 5e)

Copied on 5 Dec 2026 from a cloud session's scratch folder (`dune/tracks/CT0/`). They are unchanged, except that the
scratch folder in paths is written `SCRATCH/`. They produced the numbers in
`docs/research/2026-12-05-copy-list-holdout.md`. The repo's port (`src/snipetech/copylist/`, plan
`docs/superpowers/plans/2026-12-05-copy-list.md`) must match them.

They need pandas and duckdb, which the repo does not install. They read the slim PumpFunData files
(`SCRATCH/pfd/slim/`), made by the session's `pfd_pull.py` from the vendor's hourly files:
- `signature` is dropped and replaced by `sig8`, the signature's first 8 bytes as a big-endian signed int64;
- `row` is added: the row's place in the vendor's file.

| File | What it does |
|---|---|
| `engine_lead.py` | `prep_curve` and `chain_blocks` (each coin's trades in block order), `tx_index`, `prep_amm`; the constants `CF`, `OKT`, `SLOT_S` |
| `ct5_market.py` | `load` (the day's files and the next day's 00 hour), `pass1` and `companions` (the habit rule), `pass2`, `amm_reprice` (the PumpSwap sale) |
| `ct5_place_mixed.py` | the places C1, A1 and others; strict, SOL and mixed readings (`out/ct5d/`) |
| `ct5_place_size.py` | the same at 0.2, 0.5, 1 and 2 SOL, C1 and A1 only (`out/ct5e/`, the checked numbers) |
| `ct5_place_list.py` | the list rule and each coin once (`once_per_coin`) |
| `make_copylist_fixture.py` | the repo's real-data fixture in `tests/fixtures/copylist/` |
| `make_copylist_daycounts.py` | `expected_day_counts.parquet`: `pass1` run on the fixture's slice alone, by wallet address |

**The fixture.** 19 coins of 20 Nov 2026, picked with a fixed seed: plain copies, coins with many copies, coins that
leave the curve before the sale (all four with PumpSwap rows), mayhem coins, launch copies, and coins created on an
earlier day. It holds their slim rows, their PumpSwap rows, the research's companion pairs among their wallets, the
research's 634 copies of them, and the order `prep_curve` leaves their rows in. The research engine, re-run on the
slice alone, gives the same 634 copies with no difference in any value.

**The one-day counts.** `expected_day_counts.parquet` is the research's `pass1` on the slice alone: 605 (leader,
follower) rows, each with its count of coins, and 697 rows with a null follower, whose count is the leader's coins
with a first buy of 0.1 SOL or more (725 in all). The port's `day_counts` must give the same table.

**Race gap 0** (the reproduce review's `verify5e/reproduce/r15_grad_effect.py`, not copied). For a copy whose coin
completes the curve before the sale: the number of coin transactions between our C1 place and the first transaction
that completes the curve. Gap 0 means there is none.
