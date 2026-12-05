"""Sizes copy of ct5_place_mixed.py (5 Dec 07:55): 0.2, 0.5, 1 and 2 SOL, landings C1 and A1 only (what the
block estimate reads), written to out/ct5e/. Mixed-reading copy of ct5_place.py (5 Dec 07:40): net1/net02 strict, net1s/net02s with our SOL left in the curve
(later trades keep their SOL), net1m/net02m mixed (later buys keep their SOL, later sales their coins). Writes out/ct5d/.
CT part 5c, step 4: the whole market's copies at fairer places (ct5_market.py's engine, more landings).

ct5_market.py's L3 is clipped to the end of the leader's block: when fewer than 3 coin transactions follow his run in
his block, L3 is the state at the block's end (0, 1 or 2 trades between, not 3). The strict list's copies sit there
often (median 2 transactions after the run). These landings count the trades between across the block's end:
    C<k>  behind the first k coin transactions after the run, counted in his block and the next one (behind all of
          them when there are fewer); our slot is the slot of the last one counted (his own when none)
    A<k>  behind the first k coin transactions after the end of his block, counted in the next two blocks (a launch
          copy lands a slot after the create at best: CLAUDE.md rule 2); A0 is ct5_market.py's NB
    L1, L3, NB as in ct5_market.py, for the check that this file reproduces it
n_next: coin transactions in the block after his. Same costs, sale, companions and once-while-held rule as
ct5_market.py; coins that completed the curve before the sale are sold on PumpSwap (ct5_market.amm_reprice).

Usage: python -I ct5_place.py             writes out/ct5b/copies_<day>.parquet
"""
import math
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__)) + "/"
sys.path.insert(0, HERE)
import ct5_market as M  # noqa: E402

OUT = HERE + "out/ct5e/"
SALE_S = float(os.environ.get("CT5_SALE_S", "10"))  # the sale this many seconds after our buy (10: as the study)
if SALE_S != 10:
    M.SALE = int(math.ceil(SALE_S / M.SLOT_S))
    OUT = HERE + f"out/ct5e_{SALE_S:g}s/"
M.SIZES = (1.0, 0.2, 0.5, 2.0)
TAGS = [M.size_tag(B) for B in M.SIZES]
LANDS = (("C1", "x", 1), ("A1", "a", 1))


def mixed_vs(vs, vt, j, x, s_in):
    """Virtual SOL in the curve at the sale under the mixed reading: our buy of s_in SOL at row j, then each later row
    of the coin up to row x as it was recorded, a buy adding its own SOL, a sale adding its own coins (constant product
    from the state at j). Rows with a zero reserve are skipped."""
    k = vs[j] * vt[j]
    L = (x - j).astype(np.int64)
    order = np.argsort(-L, kind="stable")
    Lo, jo, ko = L[order], j[order], k[order]
    V = (vs[j] + s_in)[order].copy()
    neg = -Lo
    for i in range(int(Lo[0]) if len(Lo) else 0):
        n = int(np.searchsorted(neg, -i, side="left"))
        r = jo[:n] + 1 + i
        dS = vs[r] - vs[r - 1]
        dT = vt[r] - vt[r - 1]
        good = (vs[r] > 0) & (vs[r - 1] > 0) & (vt[r] > 0) & (vt[r - 1] > 0)
        Vn, kn = V[:n], ko[:n]
        new = np.where(dS > 0, Vn + dS, np.where(dT > 0, kn / (kn / Vn + dT), Vn))
        V[:n] = np.where(good, new, Vn)
    out = np.empty_like(V)
    out[order] = V
    return out


def pass2x(d, cur, ix, comp_keys):
    cid, s, ts, et = cur.cid.to_numpy(), cur.s.to_numpy(), cur.ts.to_numpy(), cur.et.to_numpy()
    isb, tok, sol, fee = cur.isb.to_numpy(), cur.tok.to_numpy(), cur.sol.to_numpy(), cur.fee.to_numpy()
    vt, vs, rt, rs = cur.vt.to_numpy(), cur.vs.to_numpy() / 1e9, cur.rt.to_numpy(), cur.rs.to_numpy() / 1e9
    w = cur.w.to_numpy()
    tx, tf, tl, blast, key = ix["tx"], ix["tf"], ix["tl"], ix["blast"], ix["key"]
    ktf = key[tf]
    assert (np.diff(ktf) >= 0).all()
    ncoin = int(cid.max()) + 1
    may = np.zeros(ncoin, bool)
    may[cid[cur.may.to_numpy() & (et == 0)]] = True
    may[cid[(et == 1) & (np.abs((cur.vs - cur.rs).to_numpy() - 30e9) > 1e6)]] = True
    comp_row = np.full(ncoin, np.iinfo(np.int64).max)
    ce = np.flatnonzero(et == 2)
    np.minimum.at(comp_row, cid[ce], ce)
    wtx = w[tf]
    sw = np.flatnonzero((et == 1) & (w == wtx[tx]))
    ev = pd.DataFrame({"t": tx[sw], "nt": np.where(isb[sw], tok[sw], -tok[sw]),
                       "cost": np.where(isb[sw], sol[sw] + fee[sw], 0.0)})
    ev = ev.groupby("t", sort=True).agg(nt=("nt", "sum"), cost=("cost", "sum")).reset_index()
    t_all = ev.t.to_numpy()
    lead_w, lead_c = wtx[t_all], cid[tf[t_all]]
    isbuy = (ev.nt.to_numpy() > 0).astype(np.int64)
    nb = pd.DataFrame({"w": lead_w, "c": lead_c, "b": isbuy}).groupby(["w", "c"]).b.cumsum().to_numpy() - isbuy
    day0 = M.dt.datetime(d.year, d.month, d.day, tzinfo=M.dt.timezone.utc).timestamp()
    tsl = ts[tf[t_all]]
    sel = (ev.nt.to_numpy() > 0) & (ev.cost.to_numpy() >= 0.95e9) & (tsl >= max(day0, M.T0)) & (tsl < min(day0 + 86400, M.T1))
    t = t_all[sel]
    lw, lc, lsol, nbuy = lead_w[sel], lead_c[sel], ev.cost.to_numpy()[sel] / 1e9, nb[sel]
    rend = t.copy()
    active = np.ones(len(t), bool)
    for _ in range(12):
        nt_ = rend + 1
        ok = active & (nt_ <= blast[t])
        idx = np.flatnonzero(ok)
        wn = wtx[nt_[idx]]
        inrun = (wn == lw[idx]) | np.isin(lw[idx] * M.MIX ^ wn, comp_keys)
        upd = idx[inrun]
        rend[upd] = nt_[upd]
        active[:] = False
        active[upd] = True
        if not len(upd):
            break
    slot_l = s[tf[t]]
    c64 = lc.astype(np.int64) << 33
    lim1 = np.searchsorted(ktf, c64 | (slot_l + 1), "right") - 1  # last coin transaction in his block or the next
    lim2 = np.searchsorted(ktf, c64 | (slot_l + 2), "right") - 1  # ... or the one after
    n_after = blast[t] - rend
    n_next = lim1 - blast[t]
    rows = []
    for lname, kind, k in LANDS:
        if kind == "in":
            t2 = np.minimum(rend + k, blast[t])
            our = slot_l.copy()
        elif kind == "x":
            t2 = np.minimum(rend + k, lim1)
            our = s[tf[t2]]
        else:
            t2 = np.minimum(blast[t] + k, lim2)
            our = np.maximum(s[tf[t2]], slot_l + 1)
        j = tl[t2]
        ok = (j < comp_row[lc]) & (vs[j] > 0) & (vt[j] > 0) & (et[j] != 2)
        sale_slot = our + M.SALE
        x = np.searchsorted(key, (lc.astype(np.int64) << 33) | (sale_slot - 1), "right") - 1
        x = np.maximum(x, j)
        grad = x >= comp_row[lc]
        x = np.where(grad, comp_row[lc] - 1, x)
        x = np.maximum(x, j)
        res = {"t": t, "w": lw, "c": lc, "slot": slot_l, "ts": tsl[sel], "landing": lname, "lead_sol": lsol,
               "nbuy": nbuy, "n_after": n_after, "n_next": n_next, "between": t2 - np.where(kind == "a", blast[t], rend),
               "our": our, "grad": grad, "may": may[lc]}
        for B in M.SIZES:
            s_in = B / (1 + M.CF)
            T = vt[j] * s_in / (vs[j] + s_in)
            okB = ok & (T < rt[j])
            sold = np.minimum(vs[x] * T / (vt[x] + T), rs[x]) * (1 - M.CF)
            profit = sold - B - M.OKT
            net = profit - 0.0097 * (B + profit)
            tag = M.size_tag(B)
            res[f"net{tag}"] = np.where(okB, net, np.nan).astype(np.float32)
            # the SOL reading: later trades keep their SOL amounts, so our SOL stays in the curve at the sale
            k = vs[x] * vt[x]
            vs2 = vs[x] + s_in
            sold_s = np.minimum(vs2 - k / (k / vs2 + T), rs[x] + s_in) * (1 - M.CF)
            profit_s = sold_s - B - M.OKT
            net_s = profit_s - 0.0097 * (B + profit_s)
            res[f"net{tag}s"] = np.where(okB, net_s, np.nan).astype(np.float32)
            # the mixed reading: later buys keep their SOL, later sales keep their coins (how the curve's own
            # instructions are written), every later row of the coin up to the sale replayed behind our buy
            VSm = mixed_vs(vs, vt, j, x, s_in)
            km = vs[j] * vt[j]
            sold_m = np.minimum(VSm - km / (km / VSm + T), rs[x] + (VSm - vs[x])) * (1 - M.CF)
            profit_m = sold_m - B - M.OKT
            net_m = profit_m - 0.0097 * (B + profit_m)
            res[f"net{tag}m"] = np.where(okB, net_m, np.nan).astype(np.float32)
            res[f"T{tag}"] = np.where(okB, T, np.nan)
        rows.append(pd.DataFrame(res)[ok])
    out = pd.concat(rows, ignore_index=True)
    mints = pd.unique(cur.m)
    out["mint"] = mints[out.c.to_numpy()]
    out["cs"] = s[np.minimum(comp_row[out.c.to_numpy()], len(s) - 1)]
    out = M.amm_reprice(d, out)
    # coins that left the curve before the sale, and mayhem coins: strict only (as the R9D engine)
    strict_only = out.grad.to_numpy() | out["may"].to_numpy()
    for tag in TAGS:
        for r_ in ("s", "m"):
            out[f"net{tag}{r_}"] = np.where(strict_only, out[f"net{tag}"], out[f"net{tag}{r_}"]).astype(np.float32)
    out = out.sort_values(["w", "c", "landing", "our", "t"], kind="stable").reset_index(drop=True)
    keep = np.zeros(len(out), bool)
    g = (out.w.to_numpy(), out.c.to_numpy(), out.landing.to_numpy())
    our = out.our.to_numpy()
    prev, until = None, -1
    for i in range(len(out)):
        cur_g = (g[0][i], g[1][i], g[2][i])
        if cur_g != prev:
            prev, until = cur_g, -1
        if our[i] > until:
            keep[i] = True
            until = our[i] + M.SALE
    out["kept"] = keep
    return out.drop(columns=["c", "t", "cs"] + [f"T{tag}" for tag in TAGS])


def main():
    os.makedirs(OUT, exist_ok=True)
    t0 = time.time()
    comp = M.companions()
    comp_keys = np.unique(comp.w.to_numpy() * M.MIX ^ comp.f.to_numpy())
    only = sys.argv[1] if len(sys.argv) > 1 else None
    for d in M.days():
        if only and d.isoformat() != only:
            continue
        path = f"{OUT}copies_{d.isoformat()}.parquet"
        if os.path.exists(path):
            continue
        cur, ix, _ = M.prep(d)
        out = pass2x(d, cur, ix, comp_keys)
        out[out.kept].drop(columns="kept").to_parquet(path)
        M.log(f"{d}: {int(out.kept.sum())} kept copy rows, leaders {out.w.nunique()}")
        del cur, ix, out
    M.log(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
