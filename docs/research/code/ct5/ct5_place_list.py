"""CT part 5c, step 4b: the daily lists judged at the fairer places of ct5_place.py.

A copy of a buy made in the coin's create block lands a slot after the create at best (CLAUDE.md rule 2): its L1, L3 and
C0 are priced at NB (A0) and its C<k> at A<k>. Each list is chosen and judged at one place: every day from 16 Nov, the
wallets with enough copies in the previous 7 days whose copies made enough money on average at that place; their buys
of 0.95 SOL or more that day, once while held, 10 s sale.

Usage: python -I ct5_place_list.py         prints the tables, writes out/ct5b/place_list.csv
"""
import glob
import os

import duckdb
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__)) + "/"
OUT = HERE + os.environ.get("CT5_DIR", "out/ct5b/")
# CT5_READ=s / m: price with the SOL / mixed reading (net1s/net02s of ct5_place_sol.py, net1m/net02m of ct5_place_mixed.py); CT5_CHOOSE=strict: choose the list with
# the strict reading all the same (the list set before), CT5_CHOOSE=s (default with CT5_READ=s): choose it with the SOL reading
READ = os.environ.get("CT5_READ", "")
CHOOSE = os.environ.get("CT5_CHOOSE", READ)
PFD = "SCRATCH/pfd/slim/pump_fun/"
rng = np.random.default_rng(31)
cols = ["w", "mint", "slot", "ts", "landing", "n_after", "n_next", "between", "net1", "net02"] + ([f"net1{READ}", f"net02{READ}"] if READ else [])
cols += [c for c in os.environ.get("CT5_EXTRA", "").split(",") if c]  # more sizes (ct5_size_estimate.py)
FILES = sorted(glob.glob(OUT + "copies_*.parquet"))
cpath = HERE + "out/ct5b/create_slots.parquet"
if os.path.exists(cpath):
    cslot = pd.read_parquet(cpath).set_index("m").cs
else:
    fs = sorted(f for f in glob.glob(PFD + "pump_fun_2026-1*.parquet") if f.rsplit("_", 2)[-2] >= "2026-11-08")
    cs = duckdb.connect().execute(f"""SELECT token_mint m, min(slot_number) cs FROM read_parquet({fs!r})
        WHERE event_type = 'create' GROUP BY 1""").df()
    cs.to_parquet(cpath)
    cslot = cs.set_index("m").cs
CS = cslot.to_dict()
MINTS, MLIST = {}, []
MAP = {"L1": "NB", "L3": "NB", "C0": "NB", "C1": "A1", "C2": "A2", "C3": "A3", "C5": "A5", "C10": "A10"}
key = ["w", "mc", "slot"]


def mint_codes(arr):
    """Mint strings to small integer codes (one table for the whole run, MLIST holds the strings)."""
    codes, uniq = pd.factorize(arr)
    m = np.empty(len(uniq), np.int64)
    cs = np.empty(len(uniq), np.int64)
    for i, u in enumerate(uniq):
        c = MINTS.get(u)
        if c is None:
            c = MINTS[u] = len(MLIST)
            MLIST.append(u)
        m[i] = c
        cs[i] = CS.get(u, -1)
    return m[codes], cs[codes]


def load_land(land):
    """One place's copies over every day, launch copies priced at the place they can reach (MAP)."""
    dst = MAP.get(land)
    parts = []
    for f in FILES:
        x = pd.read_parquet(f, columns=cols, filters=[("landing", "in", [land] + ([dst] if dst else []))])
        mc, cs = mint_codes(x.mint.to_numpy())
        x = x.drop(columns="mint").assign(mc=mc)
        x["launch"] = x.slot.to_numpy() == cs
        own = x[x.landing == land]
        if dst:
            rep = x[(x.landing == dst) & x.launch].drop_duplicates(key).set_index(key)
            li = np.flatnonzero(own.launch.to_numpy())
            v = rep.reindex(pd.MultiIndex.from_frame(own.iloc[li][key]))
            own = own.copy()
            for c in [c for c in cols if c.startswith(("between", "net"))]:
                own.iloc[li, own.columns.get_loc(c)] = v[c].to_numpy()
        parts.append(own.drop(columns="landing"))
    g = pd.concat(parts, ignore_index=True)
    g = g[g.net1.notna()]
    if READ:
        g["net1c"] = g[f"net1{READ}"] if CHOOSE == READ else g.net1
        g["net1"], g["net02"] = g[f"net1{READ}"], g[f"net02{READ}"]
        g = g.drop(columns=[f"net1{READ}", f"net02{READ}"])
    g["day"] = pd.to_datetime(g.ts, unit="s", utc=True).dt.date
    return g


days = sorted(pd.to_datetime(pd.Series([os.path.basename(f)[7:17] for f in FILES])).dt.date)
judge = [x for x in days if x >= pd.Timestamp("2026-11-16").date()]


def run(g, win_days, nmin, mmin):
    agg = g.groupby(["day", "w"])["net1c" if "net1c" in g else "net1"].agg(["size", "sum"])
    aggd = {k: v.droplevel(0) for k, v in agg.groupby(level=0)}
    byday = {k: v for k, v in g.groupby("day")}
    res, rows = [], []
    for D in judge:
        win = [x for x in days if (D - pd.Timedelta(days=win_days)) <= x < D]
        st = pd.concat([aggd[x] for x in win if x in aggd]).groupby(level=0).sum()
        st["mean"] = st["sum"] / st["size"]
        lst = st[(st["size"] >= nmin) & (st["mean"] > mmin)].index
        j = byday[D][byday[D].w.isin(lst)]
        jd = once_per_coin(j)
        res.append(dict(day=D, listed=len(lst), copies=len(j), sol1=j.net1.sum(), sol02=j.net02.sum(),
                        copies_d=len(jd), sol1_d=jd.net1.sum()))
        rows.append(j)
    return pd.DataFrame(res), pd.concat(rows)


def once_per_coin(j):
    """One portfolio: a coin already held (bought by an earlier copy, of any listed wallet, whose 10 s sale has not
    come) is not bought again."""
    j = j.sort_values(["mc", "slot", "ts"], kind="stable")
    m, s = j.mc.to_numpy(), j.slot.to_numpy()
    keep = np.zeros(len(j), bool)
    prev, until = None, -1
    for i in range(len(j)):
        if m[i] != prev:
            prev, until = m[i], -1
        if s[i] > until:
            keep[i] = True
            until = s[i] + int(os.environ.get("CT5_HOLD", "48"))
    return j[keep]




def main():
    RULES = {"min5_pos": (7, 5, 0.0), "min20_0.05": (7, 20, 0.05), "min30_0.05": (7, 30, 0.05), "min20_0.10": (7, 20, 0.10)}
    LANDS = ["L1", "L3", "NB", "C0", "C1", "C2", "C3", "C5", "C10", "A1", "A2", "A3", "A5", "A10"]
    out = []
    for land in LANDS:
        g = load_land(land)
        print(land, "copies", len(g), "launch share", round(g.launch.mean(), 4), "all copies' mean net", round(g.net1.mean(), 4),
              flush=True)
        for rname, (wd, nmin, mmin) in RULES.items():
            r, rows = run(g, wd, nmin, mmin)
            if rname == "min20_0.05" and land in ("L3", "C3", "NB", "A3", "C5"):
                rows.assign(mint=np.asarray(MLIST, dtype=object)[rows.mc.to_numpy()]).to_parquet(
                    f"{OUT}strict_rows_{land}.parquet")
            x = r.sol1.to_numpy()
            m = x[rng.integers(0, len(x), size=(4000, len(x)))].mean(1)
            bw = rows.groupby("w").net1.sum().sort_values(ascending=False)
            nl = rows[~rows.launch]
            n = max(r.copies.sum(), 1)
            out.append(dict(landing=land, rule=rname, per_day=round(r.copies.mean()), net1=r.sol1.sum() / n,
                            sol_day=r.sol1.mean(), lo=np.quantile(m, .05), hi=np.quantile(m, .95),
                            up=f"{(r.sol1 > 0).sum()}/{len(r)}", net02=r.sol02.sum() / n,
                            wo5w=rows[~rows.w.isin(bw.index[:5])].net1.mean(), launch=rows.launch.mean(),
                            net_nonlaunch=nl.net1.mean(), nl_day=nl.net1.sum() / len(judge),
                            per_day_d=round(r.copies_d.mean()), net1_d=r.sol1_d.sum() / max(r.copies_d.sum(), 1),
                            sol_day_d=r.sol1_d.mean(), up_d=f"{(r.sol1_d > 0).sum()}/{len(r)}",
                            between=rows.between.mean(), late=(r.day >= pd.Timestamp("2026-11-26").date()).sum() and
                            r[r.day >= pd.Timestamp("2026-11-26").date()].sol1.sum() /
                            max(r[r.day >= pd.Timestamp("2026-11-26").date()].copies.sum(), 1)))
    t = pd.DataFrame(out)
    t.to_csv(OUT + "place_list.csv", index=False)
    pd.set_option("display.width", 250)
    pd.set_option("display.float_format", lambda v: f"{v:+.4f}")
    for rname in RULES:
        print(f"\n== rule {rname} (window days, min copies, min mean = {RULES[rname]}) ==")
        print(t[t.rule == rname].drop(columns="rule").to_string(index=False))
    print("\nnet1/net02 = a 1 / 0.2 SOL copy after every cost; sol_day [lo, hi] = SOL a day at 1 SOL with a 90 % bootstrap"
          " by day; wo5w = without the 5 best wallets; net_nonlaunch / nl_day = copies outside create blocks; between ="
          " trades between, mean; late = net a copy from 26 Nov; _d = one portfolio, a coin held is not bought again")


if __name__ == "__main__":
    main()
