"""CT part 5c, step 1: every wallet's copies with a 10 s sale, the whole market, 9 Nov - 4 Dec 14:55.

For every net buy (per transaction) of at least 0.95 SOL by any wallet on the pump.fun curve, the copy that lands
L1 / L2 / L3 / L5 transactions of the coin after the leader's run (his own and his companions' transactions right
behind it, clipped to the block's end) or NB (first in the next block), bought with 1 or 0.2 SOL and sold 10 s later
into the recorded curve (strict reading), as engine_lead.py prices it, with judge_lead.py's costs:
    profit = sold - size - 0.0075 (OKTech's round trip at its minimum bid)
    net    = profit - 0.0097 * (size + profit) (the sale's place behind others, study CT part 1)
A coin that completes the curve before the sale is sold at the curve's last state (flag grad): engine_lead.py sells
it on PumpSwap; the check against engine_lead.py's rows says how much that changes.

Companions (engine_lead.py's habit rule): wallets that buy 0.1 SOL or more within the 5 transactions after the
wallet's first buy of a coin (0.1 SOL or more) on at least max(5, half) of its coins. Pass 1 counts them over all
days; pass 2 prices the copies. One day at a time (its 24 hour files and the next day's first), two threads.

Usage: python -I ct5_market.py            writes out/ct5/companions.parquet and out/ct5/copies_<day>.parquet
"""
import datetime as dt
import glob
import math
import os
import sys
import time

import duckdb
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__)) + "/"
sys.path.insert(0, HERE)
import engine_lead as E  # noqa: E402  (prep_curve, tx_index, constants)

PFD = "SCRATCH/pfd/slim/pump_fun/"
PFD_AMM = "SCRATCH/pfd/slim/pump_amm/"
OUT = HERE + "out/ct5/"
WSOL = "So11111111111111111111111111111111111111112"
CF, OKT, SLOT_S = E.CF, E.OKT, E.SLOT_S
SALE = int(math.ceil(10 / SLOT_S))
T0 = dt.datetime(2026, 11, 9, tzinfo=dt.timezone.utc).timestamp()
T1 = dt.datetime(2026, 12, 4, 14, 55, tzinfo=dt.timezone.utc).timestamp()
LANDS = (("L1", 1), ("L2", 2), ("L3", 3), ("L5", 5), ("NB", -1))
SIZES = (1.0, 0.2)


def size_tag(B):
    """Column tag of a size: 1 SOL "1", 0.2 SOL "02", 0.5 SOL "05", 2 SOL "2"."""
    return "1" if B == 1.0 else "02" if B == 0.2 else f"{B:g}".replace(".", "")
MIX = np.int64(1000003)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def days():
    d = dt.date(2026, 11, 9)
    while d <= dt.date(2026, 12, 4):
        yield d
        d += dt.timedelta(days=1)


def day_files(d):
    fs = sorted(glob.glob(f"{PFD}pump_fun_{d.isoformat()}_*.parquet"))
    nxt = sorted(glob.glob(f"{PFD}pump_fun_{(d + dt.timedelta(days=1)).isoformat()}_00.parquet"))
    return fs + nxt


def load(d):
    c = duckdb.connect()
    c.execute(f"SET memory_limit='3000MB'; SET threads=2; SET temp_directory='{HERE}duck_tmp';")
    fs = day_files(d)
    cur = c.execute(f"""SELECT token_mint m, slot_number s, timestamp ts,
        CASE event_type WHEN 'create' THEN 0 WHEN 'swap' THEN 1 ELSE 2 END et, coalesce(action='buy', false) isb,
        coalesce(token_amount,0)::DOUBLE tok, coalesce(lamports_amount,0)::DOUBLE sol, coalesce(fee_lamports,0)::DOUBLE fee,
        coalesce(virtual_token_reserve,0)::DOUBLE vt, coalesce(virtual_lamports_reserve,0)::DOUBLE vs,
        coalesce(real_token_reserve,0)::DOUBLE rt, coalesce(real_lamports_reserve,0)::DOUBLE rs,
        (hash(coalesce(user_wallet, '')) >> 1)::BIGINT w, coalesce(sig8,0) sig8, coalesce(is_mayhem_mode,false) may, row
        FROM read_parquet({fs!r})
        WHERE lamports_mint='{WSOL}' AND event_type IN ('create','swap','bonding_complete')
        ORDER BY m, s, row""").df()
    names = c.execute(f"""SELECT DISTINCT (hash(coalesce(user_wallet, '')) >> 1)::BIGINT w, user_wallet wallet
        FROM read_parquet({fs!r}) WHERE lamports_mint='{WSOL}' AND event_type='swap' AND action='buy'
        AND lamports_amount >= 0.9e9""").df()
    c.close()
    return cur, names


def prep(d):
    t = time.time()
    cur, names = load(d)
    n0 = len(cur)
    cur = E.prep_curve(cur)
    ix = E.tx_index(cur, "cid")
    log(f"{d}: {n0} rows loaded and chained in {time.time() - t:.0f}s")
    return cur, ix, names


def tx_big_buyer(cur, ix):
    """Per transaction: the wallet of its first buy of 0.1 SOL or more (0 if none)."""
    big = (cur.isb.to_numpy() & (cur.et.to_numpy() == 1) & (cur.sol.to_numpy() >= 0.1e9))
    tx = ix["tx"]
    w = cur.w.to_numpy()
    out = np.zeros(len(ix["tf"]), np.int64)
    r = np.flatnonzero(big)
    # first big row per transaction: rows are in transaction order, so take the first occurrence
    tt, first = np.unique(tx[r], return_index=True)
    out[tt] = w[r[first]]
    return out, big


def pass1(d, cur, ix):
    """Companion statistics of one day: per (wallet, coin) first buy of 0.1 SOL or more, the distinct big buyers in
    the next 5 transactions of the block."""
    bigw, big = tx_big_buyer(cur, ix)
    cid, w, tx = cur.cid.to_numpy(), cur.w.to_numpy(), ix["tx"]
    r = np.flatnonzero(big)
    mom = pd.DataFrame({"w": w[r], "cid": cid[r], "t": tx[r]}).drop_duplicates(["w", "cid"])
    t = mom.t.to_numpy()
    lw = mom.w.to_numpy()
    blast = ix["blast"]
    pairs = []
    for o in range(1, 6):
        tt = t + o
        ok = tt <= blast[t]
        f = np.where(ok, bigw[np.minimum(tt, len(bigw) - 1)], 0)
        m = ok & (f != 0) & (f != lw)
        pairs.append(pd.DataFrame({"mi": np.flatnonzero(m), "w": lw[m], "f": f[m]}))
    p = pd.concat(pairs, ignore_index=True).drop_duplicates(["mi", "f"])
    pc = p.groupby(["w", "f"]).size().rename("n").reset_index()
    mc = mom.groupby("w").size().rename("mom").reset_index()
    return pc, mc


def companions():
    path = OUT + "companions.parquet"
    if os.path.exists(path):
        return pd.read_parquet(path)
    pcs, mcs = [], []
    for d in days():
        cur, ix, _ = prep(d)
        pc, mc = pass1(d, cur, ix)
        pcs.append(pc)
        mcs.append(mc)
        log(f"{d}: pass 1 pairs {len(pc)}")
        del cur, ix
    pc = pd.concat(pcs).groupby(["w", "f"]).n.sum().reset_index()
    mc = pd.concat(mcs).groupby("w").mom.sum()
    pc["mom"] = pc.w.map(mc)
    comp = pc[pc.n >= np.maximum(5, 0.5 * pc.mom)][["w", "f", "n", "mom"]].reset_index(drop=True)
    comp.to_parquet(path)
    log(f"companions: {len(comp)} pairs over {comp.w.nunique()} wallets")
    return comp


def pass2(d, cur, ix, comp_keys):
    cid, s, ts, et = cur.cid.to_numpy(), cur.s.to_numpy(), cur.ts.to_numpy(), cur.et.to_numpy()
    isb, tok, sol, fee = cur.isb.to_numpy(), cur.tok.to_numpy(), cur.sol.to_numpy(), cur.fee.to_numpy()
    vt, vs, rt, rs = cur.vt.to_numpy(), cur.vs.to_numpy() / 1e9, cur.rt.to_numpy(), cur.rs.to_numpy() / 1e9
    w = cur.w.to_numpy()
    tx, tf, tl, blast, key = ix["tx"], ix["tf"], ix["tl"], ix["blast"], ix["key"]
    ncoin = int(cid.max()) + 1
    may = np.zeros(ncoin, bool)
    may[cid[cur.may.to_numpy() & (et == 0)]] = True
    may[cid[(et == 1) & (np.abs((cur.vs - cur.rs).to_numpy() - 30e9) > 1e6)]] = True
    comp_row = np.full(ncoin, np.iinfo(np.int64).max)
    ce = np.flatnonzero(et == 2)
    np.minimum.at(comp_row, cid[ce], ce)
    wtx = w[tf]
    # the leader's net buy per transaction: rows of the transaction's own wallet
    sw = np.flatnonzero((et == 1) & (w == wtx[tx]))
    ev = pd.DataFrame({"t": tx[sw], "nt": np.where(isb[sw], tok[sw], -tok[sw]),
                       "cost": np.where(isb[sw], sol[sw] + fee[sw], 0.0)})
    ev = ev.groupby("t", sort=True).agg(nt=("nt", "sum"), cost=("cost", "sum")).reset_index()
    t_all = ev.t.to_numpy()
    lead_w, lead_c = wtx[t_all], cid[tf[t_all]]
    # the leader's earlier net buys of the coin today (any size), in transaction order
    isbuy = (ev.nt.to_numpy() > 0).astype(np.int64)
    nb = pd.DataFrame({"w": lead_w, "c": lead_c, "b": isbuy}).groupby(["w", "c"]).b.cumsum().to_numpy() - isbuy
    day0 = dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp()
    tsl = ts[tf[t_all]]
    sel = (ev.nt.to_numpy() > 0) & (ev.cost.to_numpy() >= 0.95e9) & (tsl >= max(day0, T0)) & (tsl < min(day0 + 86400, T1))
    t = t_all[sel]
    lw, lc, lsol, nbuy = lead_w[sel], lead_c[sel], ev.cost.to_numpy()[sel] / 1e9, nb[sel]
    # the run: the leader's own and his companions' transactions right behind it, at most 12, inside the block
    rend = t.copy()
    active = np.ones(len(t), bool)
    for _ in range(12):
        nt_ = rend + 1
        ok = active & (nt_ <= blast[t])
        idx = np.flatnonzero(ok)
        wn = wtx[nt_[idx]]
        inrun = (wn == lw[idx]) | np.isin(lw[idx] * MIX ^ wn, comp_keys)
        upd = idx[inrun]
        rend[upd] = nt_[upd]
        active[:] = False
        active[upd] = True
        if not len(upd):
            break
    slot_l = s[tf[t]]
    n_after = blast[t] - rend
    rows = []
    for lname, k in LANDS:
        if k < 0:
            j = tl[blast[t]]
            our = slot_l + 1
        else:
            j = tl[np.minimum(rend + k, blast[t])]
            our = slot_l.copy()
        ok = (j < comp_row[lc]) & (vs[j] > 0) & (vt[j] > 0) & (et[j] != 2)
        sale_slot = our + SALE
        x = np.searchsorted(key, (lc.astype(np.int64) << 33) | (sale_slot - 1), "right") - 1
        x = np.maximum(x, j)
        grad = x >= comp_row[lc]
        x = np.where(grad, comp_row[lc] - 1, x)
        x = np.maximum(x, j)
        res = {"t": t, "w": lw, "c": lc, "slot": slot_l, "ts": tsl[sel], "landing": lname, "lead_sol": lsol,
               "nbuy": nbuy, "n_after": n_after, "our": our, "grad": grad, "may": may[lc]}
        for B in SIZES:
            s_in = B / (1 + CF)
            T = vt[j] * s_in / (vs[j] + s_in)
            okB = ok & (T < rt[j])
            sold = np.minimum(vs[x] * T / (vt[x] + T), rs[x]) * (1 - CF)
            profit = sold - B - OKT
            net = profit - 0.0097 * (B + profit)
            tag = size_tag(B)
            res[f"net{tag}"] = np.where(okB, net, np.nan).astype(np.float32)
            res[f"T{tag}"] = np.where(okB, T, np.nan)
        rows.append(pd.DataFrame(res)[ok])
    out = pd.concat(rows, ignore_index=True)
    mints = pd.unique(cur.m)
    out["mint"] = mints[out.c.to_numpy()]
    out["cs"] = s[np.minimum(comp_row[out.c.to_numpy()], len(s) - 1)]
    out = amm_reprice(d, out)
    # once while held, per leader, coin and landing (in time order)
    out = out.sort_values(["w", "c", "landing", "our", "t"], kind="stable").reset_index(drop=True)
    keep = np.zeros(len(out), bool)
    g = (out.w.to_numpy(), out.c.to_numpy(), out.landing.to_numpy())
    our = out.our.to_numpy()
    prev = None
    until = -1
    for i in range(len(out)):
        cur_g = (g[0][i], g[1][i], g[2][i])
        if cur_g != prev:
            prev = cur_g
            until = -1
        if our[i] > until:
            keep[i] = True
            until = our[i] + SALE
    out["kept"] = keep
    return out.drop(columns=["c", "t", "T1", "T02", "cs"])


def amm_reprice(d, out):
    """Copies whose coin completed the curve before the sale: sold on the coin's PumpSwap pool as engine_lead.py does
    (the pool with most rows within 6000 slots of the completion; the pool's state after the last row at or before the
    sale's slot - 1, never before its first row; capped at its real SOL; less the pool's fee). A coin with no pool
    rows keeps the curve's last state (grad_amm False)."""
    out["grad_amm"] = False
    gi = np.flatnonzero(out.grad.to_numpy())
    if not len(gi):
        return out
    g = out.iloc[gi]
    cs = g.groupby("mint").cs.first().reset_index().rename(columns={"mint": "m"})
    fs = sorted(glob.glob(f"{PFD_AMM}pump_amm_{d.isoformat()}_*.parquet"))
    nd = (d + dt.timedelta(days=1)).isoformat()
    fs += sorted(glob.glob(f"{PFD_AMM}pump_amm_{nd}_00.parquet")) + sorted(glob.glob(f"{PFD_AMM}pump_amm_{nd}_01.parquet"))
    c = duckdb.connect()
    c.execute(f"SET memory_limit='3000MB'; SET threads=2; SET temp_directory='{HERE}duck_tmp';")
    c.register("cs_t", cs)
    amm = c.execute(f"""SELECT r.token_mint m, pool_address p, slot_number s, timestamp ts,
        CASE event_type WHEN 'create' THEN 0 WHEN 'swap' THEN 1 ELSE 2 END et,
        CASE action WHEN 'buy' THEN 1 WHEN 'sell' THEN 2 WHEN 'deposit' THEN 3 WHEN 'withdraw' THEN 4 ELSE 0 END act,
        coalesce(token_amount,0)::DOUBLE tok, coalesce(lamports_amount,0)::DOUBLE sol, coalesce(fee_lamports,0)::DOUBLE fee,
        coalesce(virtual_token_reserve,0)::DOUBLE vt, coalesce(virtual_lamports_reserve,0)::DOUBLE vs,
        coalesce(real_lamports_reserve,0)::DOUBLE rs, 0::BIGINT w, coalesce(sig8,0) sig8, row
        FROM read_parquet({fs!r}) r JOIN cs_t ON r.token_mint = cs_t.m
        WHERE lamports_mint='{WSOL}' AND event_type IN ('create','swap','liquidity')
          AND slot_number >= cs_t.cs AND slot_number <= cs_t.cs + 6000
        ORDER BY p, s, row""").df()
    c.close()
    if not len(amm):
        return out
    amm = E.prep_amm(amm)
    aix = E.tx_index(amm, "pid")
    pc = amm.groupby(["m", "pid"]).size().reset_index(name="n").sort_values("n", ascending=False)
    pool_of = pc.drop_duplicates("m").set_index("m").pid
    apid, a_s = amm.pid.to_numpy(), amm.s.to_numpy()
    a_first = pd.Series(np.flatnonzero(np.r_[True, apid[1:] != apid[:-1]]))
    a_first.index = apid[a_first.to_numpy()]
    avt, avs, ars, afr = amm.vtA.to_numpy(), amm.vsA.to_numpy(), amm.rsA.to_numpy(), amm.fr.to_numpy()
    p2 = g.mint.map(pool_of)
    has = p2.notna().to_numpy()
    if not has.any():
        return out
    rows_i = gi[has]
    pid = p2[has].astype(np.int64).to_numpy()
    af = a_first.loc[pid].to_numpy()
    sale = out.our.to_numpy()[rows_i] + SALE
    tgt = np.maximum(sale - 1, a_s[af])
    x = np.searchsorted(aix["key"], (pid << 33) | tgt, "right") - 1
    x = np.maximum(x, af)
    for B in SIZES:
        tag = size_tag(B)
        T = out[f"T{tag}"].to_numpy()[rows_i]
        sold = np.minimum(avs[x] * T / (avt[x] + T), np.maximum(ars[x], 0)) * (1 - afr[x])
        profit = sold - B - OKT
        net = profit - 0.0097 * (B + profit)
        col = out.columns.get_loc(f"net{tag}")
        out.iloc[rows_i, col] = np.where(np.isnan(T), np.nan, net).astype(np.float32)
    out.iloc[rows_i, out.columns.get_loc("grad_amm")] = True
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    t0 = time.time()
    comp = companions()
    comp_keys = np.unique(comp.w.to_numpy() * MIX ^ comp.f.to_numpy())
    for d in days():
        path = f"{OUT}copies_{d.isoformat()}.parquet"
        if os.path.exists(path):
            continue
        cur, ix, names = prep(d)
        out = pass2(d, cur, ix, comp_keys)
        names[names.w.isin(out.w.unique())].to_parquet(f"{OUT}names_{d.isoformat()}.parquet")
        out.to_parquet(path)
        log(f"{d}: {len(out)} copy rows, kept {int(out.kept.sum())}, leaders {out.w.nunique()}")
        del cur, ix, out
    log(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
