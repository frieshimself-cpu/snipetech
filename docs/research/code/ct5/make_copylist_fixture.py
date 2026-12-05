"""Real-data fixture for the repo's copylist port (docs/superpowers/plans/2026-12-05-copy-list.md, Task 1).

About 20 coins of 20 Nov 2026 with copies in out/ct5e/copies_2026-11-20.parquet, picked with a fixed seed across the
cases the port must get right (plain copies, coins with many copies, coins that leave the curve before the sale with
and without PumpSwap rows, mayhem coins, launch copies). Writes to OUTDIR:
  pfd_slice.parquet       every slim pump_fun row of those coins that the research's loader read for 20 Nov
                          (the day's files and the next day's 00 hour), all columns
  amm_slice.parquet       every slim pump_amm row of those coins in the files amm_reprice reads for 20 Nov
  companions.parquet      the research's companion pairs (ct5_market.companions(), all 26 days) among the slice's
                          wallets, as addresses: leader, follower, n, mom
  expected_copies.parquet the research's copies of those coins, with the leader's address (`wallet`)
  expected_order.parquet  token_mint, slot_number, row in the order engine_lead.prep_curve leaves the slice
Then re-runs ct5_place_size.pass2x on the slice alone (PumpSwap rows from amm_slice) and checks that it gives the same
copies, so the slice is self-contained.
Usage: python -I make_copylist_fixture.py OUTDIR
"""
import datetime as dt
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__)) + "/"
os.chdir(HERE)
sys.path.insert(0, HERE)
import duckdb  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

import ct5_market as M  # noqa: E402
import ct5_place_size as P  # noqa: E402
import engine_lead as E  # noqa: E402

D = dt.date(2026, 11, 20)
OUTD = os.path.abspath(sys.argv[1])
os.makedirs(OUTD, exist_ok=True)
rng = np.random.default_rng(20261205)

x = pd.read_parquet("out/ct5e/copies_2026-11-20.parquet")
fs = M.day_files(D)
nd = (D + dt.timedelta(days=1)).isoformat()
afs = sorted(__import__("glob").glob(f"{M.PFD_AMM}pump_amm_{D.isoformat()}_*.parquet"))
afs += [f"{M.PFD_AMM}pump_amm_{nd}_00.parquet", f"{M.PFD_AMM}pump_amm_{nd}_01.parquet"]
afs = [f for f in afs if os.path.exists(f)]
c = duckdb.connect()
c.execute("SET threads=2; SET memory_limit='3000MB'")
c.register("mm", pd.DataFrame({"m": x.mint.unique()}))
cs = c.execute(f"""SELECT token_mint m, min(slot_number) cs FROM read_parquet({fs!r}) JOIN mm ON token_mint = mm.m
    WHERE event_type = 'create' GROUP BY 1""").df().set_index("m").cs
nrows = c.execute(f"""SELECT token_mint m, count(*) n FROM read_parquet({fs!r}) JOIN mm ON token_mint = mm.m
    GROUP BY 1""").df().set_index("m").n
x["launch"] = (x.slot == x.mint.map(cs)).to_numpy()
g = x.groupby("mint")
f = pd.DataFrame({"c1": g.landing.apply(lambda v: int((v == "C1").sum())), "grad": g.grad.any(),
                  "amm": g.grad_amm.any(), "may": g["may"].any(), "launch": g.launch.any()})
f["rows"] = nrows.reindex(f.index).fillna(0).astype(int)
plain = ~f.grad & ~f["may"] & ~f.launch


def pick(mask, k, cap):
    pool = sorted(f.index[mask & (f.rows <= cap) & (f.c1 >= 1)])
    return list(rng.choice(pool, size=min(k, len(pool)), replace=False)) if pool else []


sel = set()
sel |= set(pick(plain & (f.c1 <= 2), 7, 3000))
sel |= set(pick(plain & (f.c1 >= 5), 2, 6000))
sel |= set(pick(f.amm, 4, 8000))
sel |= set(pick(f.grad & ~f.amm, 2, 8000))
sel |= set(pick(f["may"] & ~f.grad, 3, 4000))
sel |= set(pick(f.launch & ~f.grad, 3, 4000))
sel = sorted(sel)
print(f"picked {len(sel)} coins:")
print(f.loc[sel].to_string())

c.register("sel", pd.DataFrame({"m": sel}))
sl = c.execute(f"""SELECT r.* FROM read_parquet({fs!r}) r JOIN sel ON r.token_mint = sel.m
    ORDER BY token_mint, slot_number, row""").to_arrow_table()
pq.write_table(sl, f"{OUTD}/pfd_slice.parquet", compression="zstd", compression_level=9)
am = c.execute(f"""SELECT r.* FROM read_parquet({afs!r}) r JOIN sel ON r.token_mint = sel.m
    ORDER BY token_mint, slot_number, row""").to_arrow_table()
pq.write_table(am, f"{OUTD}/amm_slice.parquet", compression="zstd", compression_level=9)
print(f"slice rows {sl.num_rows}, amm rows {am.num_rows}")

names = c.execute(f"""SELECT DISTINCT (hash(coalesce(user_wallet, '')) >> 1)::BIGINT w, user_wallet wallet
    FROM read_parquet('{OUTD}/pfd_slice.parquet')""").df().set_index("w").wallet
comp = M.companions()
cp = comp[comp.w.isin(names.index) & comp.f.isin(names.index)].copy()
cp = pd.DataFrame({"leader": names.loc[cp.w].to_numpy(), "follower": names.loc[cp.f].to_numpy(),
                   "n": cp.n.to_numpy(), "mom": cp.mom.to_numpy()})
cp.to_parquet(f"{OUTD}/companions.parquet", index=False)
print(f"companion pairs among the slice's wallets: {len(cp)}")

ex = x[x.mint.isin(sel)].drop(columns=["launch"]).copy()
miss = int((~ex.w.isin(names.index)).sum())
assert miss == 0, f"{miss} expected copies with a leader not in the slice"
ex.insert(0, "wallet", names.loc[ex.w].to_numpy())
ex = ex.drop(columns=["w"]).reset_index(drop=True)
ex.to_parquet(f"{OUTD}/expected_copies.parquet", index=False)
print(f"expected copies {len(ex)} ({ex.landing.value_counts().to_dict()})")

# the research's loader on the slice alone, then its own engine
spath = f"{OUTD}/pfd_slice.parquet"
cur = c.execute(f"""SELECT token_mint m, slot_number s, timestamp ts,
    CASE event_type WHEN 'create' THEN 0 WHEN 'swap' THEN 1 ELSE 2 END et, coalesce(action='buy', false) isb,
    coalesce(token_amount,0)::DOUBLE tok, coalesce(lamports_amount,0)::DOUBLE sol, coalesce(fee_lamports,0)::DOUBLE fee,
    coalesce(virtual_token_reserve,0)::DOUBLE vt, coalesce(virtual_lamports_reserve,0)::DOUBLE vs,
    coalesce(real_token_reserve,0)::DOUBLE rt, coalesce(real_lamports_reserve,0)::DOUBLE rs,
    (hash(coalesce(user_wallet, '')) >> 1)::BIGINT w, coalesce(sig8,0) sig8, coalesce(is_mayhem_mode,false) may, row
    FROM read_parquet('{spath}')
    WHERE lamports_mint='{M.WSOL}' AND event_type IN ('create','swap','bonding_complete')
    ORDER BY m, s, row""").df()
c.close()
cur = E.prep_curve(cur)
pd.DataFrame({"token_mint": cur.m.to_numpy(), "slot_number": cur.s.to_numpy(), "row": cur["row"].to_numpy()}).to_parquet(
    f"{OUTD}/expected_order.parquet", index=False)
ix = E.tx_index(cur, "cid")
comp_keys = np.unique(comp.w.to_numpy() * M.MIX ^ comp.f.to_numpy())
tmp = tempfile.mkdtemp(dir=HERE)
try:
    shutil.copy(f"{OUTD}/amm_slice.parquet", f"{tmp}/pump_amm_{D.isoformat()}_00.parquet")
    M.PFD_AMM = tmp + "/"
    out = P.pass2x(D, cur, ix, comp_keys)
finally:
    shutil.rmtree(tmp)
out = out[out.kept].drop(columns="kept")
out.insert(0, "wallet", names.loc[out.w].to_numpy())
key = ["wallet", "mint", "slot", "landing"]
a = ex.set_index(key).sort_index()
b = out.drop(columns=["w"]).set_index(key).sort_index()
print(f"re-run on the slice: {len(b)} copies vs {len(a)} expected; keys equal: {a.index.equals(b.index)}")
if a.index.equals(b.index):
    worst = 0.0
    for col in a.columns:
        if col.startswith("net"):
            d_ = np.nanmax(np.abs(a[col].to_numpy(np.float64) - b[col].to_numpy(np.float64)))
            same_nan = bool((np.isnan(a[col].to_numpy(np.float64)) == np.isnan(b[col].to_numpy(np.float64))).all())
            worst = max(worst, d_)
            if d_ > 0 or not same_nan:
                print(f"  {col}: max diff {d_:.3g}, same NaNs {same_nan}")
        elif col not in ("ts",):
            if not (a[col].to_numpy() == b[col].to_numpy()).all():
                print(f"  {col}: differs")
    print(f"largest net difference {worst:.3g}")
else:
    print("only expected:", a.index.difference(b.index)[:10].tolist())
    print("only re-run:", b.index.difference(a.index)[:10].tolist())
for fn in sorted(os.listdir(OUTD)):
    print(f"{fn}: {os.path.getsize(f'{OUTD}/{fn}') / 1e6:.2f} MB")
