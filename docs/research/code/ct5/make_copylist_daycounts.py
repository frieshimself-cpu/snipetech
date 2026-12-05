"""Expected one-day companion counts for the repo's copylist port (plan Task 4): the research's own ct5_market.pass1
run on the fixture slice alone (tests/fixtures/copylist/pfd_slice.parquet), with wallet addresses. One table:
leader, follower, n — a pair row per (leader, follower) the research counted, and per leader one row with a null
follower whose n is the leader's coins with a first buy of 0.1 SOL or more (the research's `mom`).
Usage: python -I make_copylist_daycounts.py FIXTURE_DIR
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__)) + "/"
os.chdir(HERE)
sys.path.insert(0, HERE)
import datetime as dt  # noqa: E402

import duckdb  # noqa: E402
import pandas as pd  # noqa: E402
import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

import ct5_market as M  # noqa: E402
import engine_lead as E  # noqa: E402

FX = os.path.abspath(sys.argv[1])
spath = f"{FX}/pfd_slice.parquet"
c = duckdb.connect()
cur = c.execute(f"""SELECT token_mint m, slot_number s, timestamp ts,
    CASE event_type WHEN 'create' THEN 0 WHEN 'swap' THEN 1 ELSE 2 END et, coalesce(action='buy', false) isb,
    coalesce(token_amount,0)::DOUBLE tok, coalesce(lamports_amount,0)::DOUBLE sol, coalesce(fee_lamports,0)::DOUBLE fee,
    coalesce(virtual_token_reserve,0)::DOUBLE vt, coalesce(virtual_lamports_reserve,0)::DOUBLE vs,
    coalesce(real_token_reserve,0)::DOUBLE rt, coalesce(real_lamports_reserve,0)::DOUBLE rs,
    (hash(coalesce(user_wallet, '')) >> 1)::BIGINT w, coalesce(sig8,0) sig8, coalesce(is_mayhem_mode,false) may, row
    FROM read_parquet('{spath}')
    WHERE lamports_mint='{M.WSOL}' AND event_type IN ('create','swap','bonding_complete')
    ORDER BY m, s, row""").df()
names = c.execute(f"""SELECT DISTINCT (hash(coalesce(user_wallet, '')) >> 1)::BIGINT w, user_wallet wallet
    FROM read_parquet('{spath}')""").df().set_index("w").wallet
c.close()
cur = E.prep_curve(cur)
ix = E.tx_index(cur, "cid")
pc, mc = M.pass1(dt.date(2026, 11, 20), cur, ix)
pairs = pd.DataFrame({"leader": names.loc[pc.w].to_numpy(), "follower": names.loc[pc.f].to_numpy(),
                      "n": pc.n.to_numpy().astype("int64")})
coins = pd.DataFrame({"leader": names.loc[mc.w].to_numpy(), "follower": None, "n": mc.mom.to_numpy().astype("int64")})
out = pd.concat([pairs, coins], ignore_index=True).sort_values(["leader", "follower"]).reset_index(drop=True)
schema = pa.schema([("leader", pa.string()), ("follower", pa.string()), ("n", pa.int64())])
pq.write_table(pa.Table.from_pandas(out, schema=schema, preserve_index=False).replace_schema_metadata(None),
               f"{FX}/expected_day_counts.parquet")
print(f"pairs {len(pairs)} (n total {int(pairs.n.sum())}, max {int(pairs.n.max()) if len(pairs) else 0}); "
      f"leaders with coins {len(coins)} (coins total {int(coins.n.sum())})")
