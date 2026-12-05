"""CT0 (5 Dec): the R9D checker's engine on the lead's four wallets, 9 Nov - 4 Dec (9-12 Nov were never used for them),
with the sale also priced last in its block (strict_last), the bound for the sale's place (study CT part 1: real
sales behind others cost 0.9 % of the sale on average). From engine_live.py, which ran the live wallets. Copied from R9D-check-negative/chk_curve.py; changes: wallets, start day, exits t8/t12,
size 3.5, landings L2/L4. Original header follows.

Independent re-check of R9D's record-wallet copies on the bonding curve (Cupseyy, Gake Side, Cooker, Schoen).

Rows: every pump.fun curve row (SOL-priced) of every coin these wallets traded, 13 Nov 00:00 - 4 Dec 14:59 UTC; the
coin's PumpSwap pool rows after its curve completed. Curve reserves are the curve AFTER each row; a block's rows are
put in chain order by the token reserve (before = after + coins bought, or - coins sold). PumpSwap rows carry the pool
BEFORE each row (pricing SOL includes the pool's virtual SOL; sales capped at real SOL), chained by the coin reserve.

Copies of every net buy (per transaction) of the leader, once while held per leader and coin:
  landing L1 / L3 / L5: that many transactions of the coin after the leader's run (its own and its companions'
          transactions right behind it), clipped to the block's end; NB: first in the next block.
  buy     B SOL with the curve fee (1.25 %) on top, constant product on the virtual reserves after the landing row.
  exits   t10 / t60: first in the block that many seconds after our buy's block; copy: behind the leader's sale (curve
          or PumpSwap) that brings its holding to half or less of what it held after the copied buy, at the same
          landing, not before 7 slots, at 300 s at the latest.
  value   std: on the curve later trades keep their coin amounts (our coins stay out of the curve: SOL out =
          k/(V-T) - S); strict: our coins sold into the recorded curve state (S*T/(V+T)); both less the 1.25 % fee and
          capped at the curve's real SOL; mayhem coins strict only. After completion: the PumpSwap pool as recorded
          (S*T/(V+T), capped at real SOL, less the pool's fee). OKTech 0.0075 SOL a round trip.
Usage: python -I chk_curve.py   writes out/curve_copies.parquet
"""
import datetime as dt
import glob
import math
import os
import time

import duckdb
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__)) + "/"
PFD = "SCRATCH/pfd/slim/"
WSOL = "So11111111111111111111111111111111111111112"
W = {"Cupseyy": "6DQAGJT7VZPVBsuG4kn3AvpyHCEi7B2RFFvMZdbqQqqP", "Gake Side": "4Hq9UkSXjEwDZDBMAo9Lnri7VnbQCoomRAdrT6NGMh1c",
     "Schoen": "5hAgYC8TJCcEZV7LTXAzkTrm7YL29YXyQQJPCNrG84zM", "Cooker": "8deJ9xeUvXSJwicYptA9mHsU2rN2pDx37KWzkDkEXhU6"}
CF = 0.0125
OKT = 0.0075
SLOT_S = 0.2145
WATCH = 7
BACK = int(math.ceil(300 / SLOT_S))
T0 = dt.datetime(2026, 11, 9, tzinfo=dt.timezone.utc).timestamp()
T1 = dt.datetime(2026, 12, 4, 14, 55, tzinfo=dt.timezone.utc).timestamp()
LANDS = ("L1", "L2", "L3", "L4", "L5", "NB", "X5", "X10")  # X: that many transactions behind the run, across blocks
EXITS = (("t8", 8), ("t10", 10), ("t12", 12), ("t60", 60), ("copy", 300))
SIZES = (0.2, 1.0)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def files(venue):
    out = []
    for f in sorted(glob.glob(f"{PFD}{venue}/{venue}_2026-1[12]-*.parquet")):
        d = f.rsplit("_", 2)[-2]
        if "2026-11-09" <= d <= "2026-12-04":
            out.append(f)
    return out


def load():
    """Rows with coins, pools and wallets as integer ids (memory). Returns curve rows, PumpSwap rows, mint names,
    the record wallets' ids."""
    c = duckdb.connect()
    c.execute(f"SET memory_limit='900MB'; SET threads=2; SET temp_directory='{HERE}duck_tmp'; SET preserve_insertion_order=false;")
    cf, af = files("pump_fun"), files("pump_amm")
    wl = list(W.values())
    c.execute(f"""CREATE TEMP TABLE coins AS SELECT DISTINCT token_mint m FROM read_parquet({cf!r})
        WHERE user_wallet IN {tuple(wl)!r} AND lamports_mint='{WSOL}' AND event_type='swap'""")
    c.execute("CREATE TEMP TABLE cdict AS SELECT m, (row_number() OVER (ORDER BY m) - 1)::INT ci FROM coins")
    log("coins", c.execute("SELECT count(*) FROM coins").fetchone())
    c.execute(f"""CREATE TEMP TABLE cr AS SELECT d.ci, slot_number s, timestamp ts,
        CASE event_type WHEN 'create' THEN 0 WHEN 'swap' THEN 1 ELSE 2 END et, coalesce(action='buy', false) isb,
        coalesce(token_amount,0)::DOUBLE tok, coalesce(lamports_amount,0)::DOUBLE sol, coalesce(fee_lamports,0)::DOUBLE fee,
        coalesce(virtual_token_reserve,0)::DOUBLE vt, coalesce(virtual_lamports_reserve,0)::DOUBLE vs,
        coalesce(real_token_reserve,0)::DOUBLE rt, coalesce(real_lamports_reserve,0)::DOUBLE rs, user_wallet w,
        coalesce(sig8,0) sig8, coalesce(is_mayhem_mode,false) may, row
        FROM read_parquet({cf!r}) r JOIN cdict d ON r.token_mint = d.m
        WHERE lamports_mint='{WSOL}' AND event_type IN ('create','swap','bonding_complete')""")
    c.execute("CREATE TEMP TABLE compl AS SELECT ci, min(s) cs FROM cr WHERE et = 2 GROUP BY 1")
    c.execute(f"""CREATE TEMP TABLE ar AS SELECT d.ci, pool_address p, slot_number s, timestamp ts,
        CASE event_type WHEN 'create' THEN 0 WHEN 'swap' THEN 1 ELSE 2 END et,
        CASE action WHEN 'buy' THEN 1 WHEN 'sell' THEN 2 WHEN 'deposit' THEN 3 WHEN 'withdraw' THEN 4 ELSE 0 END act,
        coalesce(token_amount,0)::DOUBLE tok, coalesce(lamports_amount,0)::DOUBLE sol, coalesce(fee_lamports,0)::DOUBLE fee,
        coalesce(virtual_token_reserve,0)::DOUBLE vt, coalesce(virtual_lamports_reserve,0)::DOUBLE vs,
        coalesce(real_lamports_reserve,0)::DOUBLE rs, user_wallet w, coalesce(sig8,0) sig8, row
        FROM read_parquet({af!r}) r JOIN cdict d ON r.token_mint = d.m JOIN compl ON d.ci = compl.ci
        WHERE lamports_mint='{WSOL}' AND event_type IN ('create','swap','liquidity')
          AND slot_number >= compl.cs AND slot_number <= compl.cs + 6000""")
    c.execute("""CREATE TEMP TABLE wd AS SELECT w, (row_number() OVER (ORDER BY w) - 1)::INT wid
        FROM (SELECT w FROM cr UNION SELECT w FROM ar)""")
    c.execute("CREATE TEMP TABLE pdict AS SELECT p, (row_number() OVER (ORDER BY p) - 1)::INT pi FROM (SELECT DISTINCT p FROM ar)")
    cur = c.execute("""SELECT cr.ci m, s, ts, et, isb, tok, sol, fee, vt, vs, rt, rs, coalesce(wd.wid, -1) w, sig8, may, row
        FROM cr LEFT JOIN wd ON cr.w = wd.w ORDER BY m, s, row""").df()
    log("curve rows by kind", cur.groupby("et").size().to_dict())
    log("curve rows", len(cur))
    amm = c.execute("""SELECT ar.ci m, pdict.pi p, s, ts, et, act, tok, sol, fee, vt, vs, rs, coalesce(wd.wid, -1) w, sig8, row
        FROM ar LEFT JOIN wd ON ar.w = wd.w JOIN pdict ON ar.p = pdict.p ORDER BY p, s, row""").df()
    log("amm rows", len(amm))
    names = dict(c.execute("SELECT ci, m FROM cdict").fetchall())
    wid = dict(c.execute(f"SELECT w, wid FROM wd WHERE w IN {tuple(wl)!r}").fetchall())
    c.close()
    return cur, amm, names, wid


def chain_blocks(key_blk, X, Xa, first_in_group):
    """Generic in-block chain re-ordering. key_blk: block id per row (sorted); X: chain value before the row; Xa: after.
    Returns a permutation."""
    n = len(X)
    perm = np.arange(n)
    newb = np.r_[True, key_blk[1:] != key_blk[:-1]]
    bst = np.flatnonzero(newb)
    ben = np.r_[bst[1:], n]
    bad = np.zeros(n, bool)
    bad[1:] = ~first_in_group[1:] & (np.abs(X[1:] - Xa[:-1]) > 0.5)
    bid = np.cumsum(newb) - 1
    sus = np.zeros(len(bst), bool)
    sus[bid[bad]] = True
    sus &= (ben - bst) > 1
    tail = {}
    nfix = 0
    for g in np.flatnonzero(sus).tolist():
        st, en = int(bst[g]), int(ben[g])
        rem = list(range(st, en))
        cur = None if first_in_group[st] else tail.get(g - 1, Xa[st - 1])
        seq = []
        while rem:
            pick = None
            if cur is not None:
                for i in rem:
                    if abs(X[i] - cur) <= 0.5:
                        pick = i
                        break
            if pick is None:
                outs = {Xa[i] for i in rem}
                heads = [i for i in rem if X[i] not in outs]
                pick = heads[0] if heads else rem[0]
            seq.append(pick)
            rem.remove(pick)
            cur = Xa[pick]
        tail[g] = cur
        if seq != list(range(st, en)):
            perm[st:en] = seq
            nfix += 1
    return perm, int(sus.sum()), nfix


def prep_curve(cur):
    cur = cur.reset_index(drop=True)
    cid = pd.factorize(cur.m)[0]
    cur["cid"] = cid
    # creates first, completes last inside a block; chain the swaps by the token reserve
    cur["ord"] = np.where(cur.et == 0, 0, np.where(cur.et == 1, 1, 2))
    cur = cur.sort_values(["cid", "s", "ord", "row"], kind="stable").reset_index(drop=True)
    sw = (cur.et == 1).to_numpy()
    vt, tok, isb = cur.vt.to_numpy(), cur.tok.to_numpy(), cur.isb.to_numpy()
    X = np.where(sw, np.where(isb, vt + tok, vt - tok), vt)  # reserve before (creates/completes: as recorded)
    Xa = vt
    blk = (cur.cid.to_numpy().astype(np.int64) << 33) | cur.s.to_numpy() | (cur.ord.to_numpy().astype(np.int64) << 60)
    first = np.r_[True, cur.cid.to_numpy()[1:] != cur.cid.to_numpy()[:-1]]
    # only swaps are re-ordered (creates and completes are alone in their 'ord' sub-block)
    perm, sus, nfix = chain_blocks(blk, X, Xa, first)
    cur = cur.iloc[perm].reset_index(drop=True)
    log(f"curve chain: suspect blocks {sus}, re-ordered {nfix}")
    return cur


def prep_amm(amm):
    amm = amm.reset_index(drop=True)
    pid = pd.factorize(amm.p)[0]
    amm["pid"] = pid
    et, act = amm.et.to_numpy(), amm.act.to_numpy()
    vt, tok = amm.vt.to_numpy(), amm.tok.to_numpy()
    isb = act == 1
    iswd = act == 4
    amm["isb"] = isb
    X = vt
    Xa = np.where(et == 1, np.where(isb, vt - tok, vt + tok), np.where(et == 2, np.where(iswd, vt - tok, vt + tok), vt))
    blk = (pid.astype(np.int64) << 33) | amm.s.to_numpy()
    first = np.r_[True, pid[1:] != pid[:-1]]
    perm, sus, nfix = chain_blocks(blk, X, Xa, first)
    amm = amm.iloc[perm].reset_index(drop=True)
    log(f"amm chain: suspect blocks {sus}, re-ordered {nfix}")
    # after-state: next row's before (same pool); last row from its own amounts
    pid = amm.pid.to_numpy()
    vt, vs, rs, tok, sol = (amm[k].to_numpy() for k in ("vt", "vs", "rs", "tok", "sol"))
    et, isb = amm.et.to_numpy(), amm.isb.to_numpy()
    iswd = amm.act.to_numpy() == 4
    nxt = np.r_[pid[1:] == pid[:-1], False]
    vtA, vsA, rsA = vt.copy(), vs.copy(), rs.copy()
    i = np.flatnonzero(nxt)
    vtA[i], vsA[i], rsA[i] = vt[i + 1], vs[i + 1], rs[i + 1]
    last = np.flatnonzero(~nxt)
    for r in last.tolist():
        if et[r] == 1:
            if isb[r]:
                vtA[r] = vt[r] - tok[r]
            else:
                vtA[r] = vt[r] + tok[r]
            vsA[r] = vs[r] * vt[r] / max(vtA[r], 1)
            rsA[r] = max(rs[r] + (vsA[r] - vs[r]), 0)
        elif et[r] == 2:
            sg = -1 if iswd[r] else 1
            vtA[r], vsA[r], rsA[r] = vt[r] + sg * tok[r], vs[r] + sg * sol[r], max(rs[r] + sg * sol[r], 0)
    amm["vtA"], amm["vsA"], amm["rsA"] = vtA, vsA / 1e9, rsA / 1e9
    # the pool's fee rate from its swaps (fee over gross SOL), carried forward
    fr = np.where(et == 1, amm.fee.to_numpy() / np.maximum(np.where(isb, sol, sol + amm.fee.to_numpy()), 1), np.nan)
    fr = np.where((fr > 0.001) & (fr < 0.03), fr, np.nan)
    amm["fr"] = pd.Series(fr).groupby(pid).ffill().groupby(pid).bfill().fillna(CF).to_numpy()
    return amm


def tx_index(df, gcol):
    g, s, sig = df[gcol].to_numpy(), df.s.to_numpy(), df.sig8.to_numpy()
    n = len(g)
    newb = np.r_[True, (g[1:] != g[:-1]) | (s[1:] != s[:-1])]
    newt = newb | np.r_[True, sig[1:] != sig[:-1]]
    tx = np.cumsum(newt) - 1
    tf = np.flatnonzero(newt)
    tl = np.r_[tf[1:] - 1, n - 1]
    blk = (np.cumsum(newb) - 1)[tf]
    lb = np.zeros(blk[-1] + 1, np.int64)
    lb[blk] = np.arange(len(tf))
    return {"tx": tx, "tf": tf, "tl": tl, "blast": lb[blk], "key": (g.astype(np.int64) << 33) | s, "tg": g[tf]}


def companions(df, ix, wallet, gcol):
    """The wallet's habitual companions inside one coin (repo habit rule)."""
    w = df.w.to_numpy()
    sol = df.sol.to_numpy()
    isb = df.isb.to_numpy()
    et = df.et.to_numpy()
    g = df[gcol].to_numpy()
    rows = np.flatnonzero((w == wallet) & isb & (et == 1) & (sol >= 0.1e9))
    if not len(rows):
        return set()
    _, f = np.unique(g[rows], return_index=True)
    mom = rows[f]
    cnt = {}
    for r in mom.tolist():
        t = ix["tx"][r]
        seen = set()
        for o in range(1, 6):
            tt = t + o
            if tt > ix["blast"][t]:
                break
            for q in range(ix["tf"][tt], ix["tl"][tt] + 1):
                if isb[q] and et[q] == 1 and sol[q] >= 0.1e9 and w[q] != wallet:
                    seen.add(w[q])
        for x in seen:
            cnt[x] = cnt.get(x, 0) + 1
    need = max(5, 0.5 * len(mom))
    return {x for x, k in cnt.items() if k >= need}


def run_end(df, ix, t, wallet, comp):
    w = df.w.to_numpy()
    end = t
    for _ in range(12):
        tt = end + 1
        if tt > ix["blast"][t]:
            break
        ws = set(w[ix["tf"][tt]:ix["tl"][tt] + 1].tolist())
        if wallet in ws or (ws & comp):
            end = tt
        else:
            break
    return end


def land(df, ix, rend, L):
    last = ix["blast"][rend]
    slot = int(df.s.iat[ix["tf"][rend]])
    if L == "NB":
        return int(ix["tl"][last]), slot + 1
    if L[0] == "X":
        t = min(rend + int(L[1:]), len(ix["tf"]) - 1)
        while t > rend and ix["tg"][t] != ix["tg"][rend]:
            t -= 1
        return int(ix["tl"][t]), int(df.s.iat[ix["tf"][t]])
    return int(ix["tl"][min(rend + int(L[1:]), last)]), slot


def state_le(ix, g, slot, floor):
    x = int(np.searchsorted(ix["key"], (np.int64(g) << 33) | np.int64(slot), "right")) - 1
    return max(x, floor)


def main():
    t0 = time.time()
    cur, amm, names, wid = load()
    cur = prep_curve(cur)
    amm = prep_amm(amm)
    cix = tx_index(cur, "cid")
    aix = tx_index(amm, "pid") if len(amm) else None
    # curve arrays
    cid, s, ts, et = cur.cid.to_numpy(), cur.s.to_numpy(), cur.ts.to_numpy(), cur.et.to_numpy()
    isb, tok, sol, fee = cur.isb.to_numpy(), cur.tok.to_numpy(), cur.sol.to_numpy(), cur.fee.to_numpy()
    vt, vs, rt, rs = cur.vt.to_numpy(), cur.vs.to_numpy() / 1e9, cur.rt.to_numpy(), cur.rs.to_numpy() / 1e9
    w = cur.w.to_numpy()
    mints = pd.unique(cur.m)
    ncoin = cid.max() + 1
    may = np.zeros(ncoin, bool)
    may[cid[cur.may.to_numpy() & (et == 0)]] = True
    may[cid[(et == 1) & (np.abs((cur.vs - cur.rs).to_numpy() - 30e9) > 1e6)]] = True
    comp_row = np.full(ncoin, np.iinfo(np.int64).max)
    ce = np.flatnonzero(et == 2)
    np.minimum.at(comp_row, cid[ce], ce)
    comp_slot = np.where(comp_row < len(s), s[np.minimum(comp_row, len(s) - 1)], np.iinfo(np.int64).max)
    first_row = np.zeros(ncoin, np.int64)
    nc = np.r_[True, cid[1:] != cid[:-1]]
    first_row[cid[nc]] = np.flatnonzero(nc)
    # pool of each graduated coin: the pool with most rows
    pool_of = {}
    if len(amm):
        pc = amm.groupby(["m", "pid"]).size().reset_index(name="n").sort_values("n", ascending=False)
        for m, p in zip(pc.m, pc.pid):
            pool_of.setdefault(m, p)
        apid, a_s, aw = amm.pid.to_numpy(), amm.s.to_numpy(), amm.w.to_numpy()
        a_isb, a_tok, a_et = amm.isb.to_numpy(), amm.tok.to_numpy(), amm.et.to_numpy()
        avt, avs, ars, afr = amm.vtA.to_numpy(), amm.vsA.to_numpy(), amm.rsA.to_numpy(), amm.fr.to_numpy()
        a_first = {}
        npf = np.r_[True, apid[1:] != apid[:-1]]
        for r in np.flatnonzero(npf).tolist():
            a_first[apid[r]] = r
    out = []
    for name, wstr in W.items():
        wallet = wid.get(wstr, -1)
        comp = companions(cur, cix, wallet, "cid")
        acomp = companions(amm, aix, wallet, "pid") if len(amm) else set()
        # leader's net transactions on the curve and on PumpSwap, per coin, in time order
        r_c = np.flatnonzero((w == wallet) & (et == 1))
        ev = pd.DataFrame({"tx": cix["tx"][r_c], "cid": cid[r_c], "s": s[r_c], "ts": ts[r_c],
                           "nt": np.where(isb[r_c], tok[r_c], -tok[r_c]),
                           "cost": np.where(isb[r_c], sol[r_c] + fee[r_c], 0.0)})
        ev = ev.groupby("tx", sort=True).agg(cid=("cid", "first"), s=("s", "first"), ts=("ts", "first"),
                                             nt=("nt", "sum"), cost=("cost", "sum")).reset_index()
        ev["venue"] = 0
        if len(amm):
            r_a = np.flatnonzero((aw == wallet) & (a_et == 1))
            if len(r_a):
                mm = amm.m.to_numpy()[r_a]
                cmap = {m: i for i, m in enumerate(mints)}
                ea = pd.DataFrame({"tx": aix["tx"][r_a], "cid": [cmap.get(m, -1) for m in mm], "s": a_s[r_a],
                                   "ts": amm.ts.to_numpy()[r_a], "nt": np.where(a_isb[r_a], a_tok[r_a], -a_tok[r_a]),
                                   "cost": 0.0, "pid": apid[r_a]})
                ea = ea[ea.cid >= 0]
                ea = ea[[pool_of.get(mints[c_]) == p_ for c_, p_ in zip(ea.cid, ea.pid)]]
                ea = ea.groupby("tx", sort=True).agg(cid=("cid", "first"), s=("s", "first"), ts=("ts", "first"),
                                                     nt=("nt", "sum"), cost=("cost", "sum")).reset_index()
                ea["venue"] = 1
                ev = pd.concat([ev, ea], ignore_index=True)
        ev = ev.sort_values(["cid", "s", "venue", "tx"], kind="stable").reset_index(drop=True)
        log(f"{name}: companions curve {len(comp)} amm {len(acomp)}, net txs {len(ev)}")
        for c_, g in ev.groupby("cid", sort=False):
            g = g.reset_index(drop=True)
            hold = []
            cur_h = 0.0
            for v in g.nt.tolist():
                cur_h = max(0.0, cur_h + v)
                hold.append(cur_h)
            mi = mints[c_]
            p2 = pool_of.get(mi)
            isbuy = (g.nt.to_numpy() > 0).astype(np.int64)
            nbuy = np.cumsum(isbuy) - isbuy  # the leader's earlier net buys of this coin in the files
            for q in range(len(g)):
                if g.venue[q] != 0 or g.nt[q] <= 0 or not (T0 <= g.ts[q] < T1):
                    continue
                t = int(g.tx[q])
                H = max(hold[q], g.nt[q])
                trig = None
                for r in range(q + 1, len(g)):
                    if hold[r] <= 0.5 * H:
                        trig = r
                        break
                rend = run_end(cur, cix, t, wallet, comp)
                lead_px = g.cost[q] / g.nt[q]
                n_after = int(cix["blast"][t] - rend)
                for L in LANDS:
                    j, our = land(cur, cix, rend, L)
                    if j >= comp_row[c_] or vs[j] <= 0 or vt[j] <= 0 or et[j] == 2:
                        continue
                    for B in SIZES:
                        s_in = B / (1 + CF)
                        T = vt[j] * s_in / (vs[j] + s_in)
                        if T >= rt[j]:
                            continue
                        prem = (B / T) / (lead_px / 1e9) - 1 if lead_px > 0 else np.nan
                        for ename, secs in EXITS:
                            # the sale slot and where it is
                            venue_sale, xs = 0, None
                            if ename == "copy":
                                sale_slot = our + BACK
                                if trig is not None:
                                    gs = int(g.s[trig])
                                    if g.venue[trig] == 0:
                                        tr_end = run_end(cur, cix, int(g.tx[trig]), wallet, comp)
                                        xc, sc = land(cur, cix, tr_end, L)
                                    else:
                                        tr_end = run_end(amm, aix, int(g.tx[trig]), wallet, acomp)
                                        xc, sc = land(amm, aix, tr_end, L)
                                    if sc < our + WATCH:
                                        sale_slot = our + WATCH
                                    elif sc <= our + BACK:
                                        sale_slot = sc
                                        xs = (int(g.venue[trig]), xc)
                            else:
                                sale_slot = our + int(math.ceil(secs / SLOT_S))
                            if xs is None:
                                if sale_slot - 1 < comp_slot[c_]:
                                    xs = (0, state_le(cix, c_, sale_slot - 1, j))
                                elif p2 is not None:
                                    xs = (1, state_le(aix, p2, sale_slot - 1, a_first[p2]))
                                else:
                                    xs = (1, -1)
                            v, x = xs
                            if v == 0 and x >= comp_row[c_]:
                                # a curve state at or past completion: use the pool if the sale is after the migration
                                if p2 is not None:
                                    v, x = 1, state_le(aix, p2, max(sale_slot - 1, int(a_s[a_first[p2]])), a_first[p2])
                                else:
                                    x = comp_row[c_] - 1
                            if v == 0:
                                x = max(x, j)
                                Vx, Sx, Rx = vt[x], vs[x], rs[x]
                                k = Vx * Sx
                                std = (k / max(Vx - T, 1.0) - Sx) if Vx - T > 0 else 0.0
                                std = std * (1 - CF)
                                strict = min(Sx * T / (Vx + T), Rx) * (1 - CF)
                                if may[c_]:
                                    std = strict
                                grad = False
                                strict_last = strict
                                if ename != "copy":
                                    x2 = max(state_le(cix, c_, sale_slot, j), x)
                                    if x2 < comp_row[c_]:
                                        strict_last = min(vs[x2] * T / (vt[x2] + T), rs[x2]) * (1 - CF)
                            elif x >= 0:
                                Vx, Sx, Rx, f2 = avt[x], avs[x], ars[x], afr[x]
                                strict = min(Sx * T / (Vx + T), max(Rx, 0)) * (1 - f2)
                                std = strict
                                grad = True
                                strict_last = strict
                            else:
                                continue
                            out.append((name, names.get(int(mi), str(mi)), int(g.s[q]), float(g.ts[q]), L, ename, B, std - B - OKT,
                                        strict - B - OKT, grad, prem, n_after, bool(may[c_]), int(sale_slot - our), int(our), int(nbuy[q]),
                                        strict_last - B - OKT, float(g.cost[q]) / 1e9))
        log(f"{name}: {len(out)} rows so far")
    df = pd.DataFrame(out, columns=["name", "mint", "slot", "ts", "landing", "exit", "size", "std", "strict", "grad",
                                    "prem", "n_after", "may", "held_slots", "our", "nbuy_before", "strict_last", "lead_sol"])
    # once while held per leader and coin, per landing / exit / size (in time order)
    keep = np.zeros(len(df), bool)
    df["sale_slot"] = df.our + df.held_slots
    df["our_slot"] = df.our
    for _, g in df.groupby(["name", "mint", "landing", "exit", "size"], sort=False):
        until = -1
        for i, o_, sl in zip(g.index, g.our_slot, g.sale_slot):
            if o_ > until:
                keep[i] = True
                until = sl
    df["kept"] = keep
    df.to_parquet(f"{HERE}out/lead_copies.parquet")
    log(f"done in {time.time()-t0:.0f}s, rows {len(df)}, kept {keep.sum()}")


if __name__ == "__main__":
    main()
