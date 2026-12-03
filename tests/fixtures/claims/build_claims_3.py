"""Build tests/fixtures/claims/claims_3.json (three real first claims, trades of the first 30 s) and print the research
code's numbers for them (szlib fill_tp / ladder / hold, fc_features.ahead_of), which the repo's tests pin.

The sale's value is szlib.value with its one error fixed (3 Dec): value() held our SOL in the pool at zero once the sales
had taken out more than the stake (`ours = max(ours - g, 0.0)`), which paid each later part of a ladder or a staged
take-profit too much. `value_fixed` lets it go below zero (`ours -= g`); the research's own numbers are printed under
"with_clamp" for the record."""
import json, sys, os
sys.path.insert(0, "/tmp/claude-0/-home-user/e4403109-fa5e-5b10-9649-38580af733e4/scratchpad/dune")
os.chdir("/tmp/claude-0/-home-user/e4403109-fa5e-5b10-9649-38580af733e4/scratchpad/dune")
import fc_features as F
from szlib import value, fill_tp, ladder, hold, without_first_buyers, L
from fc_features import pool_k, COST


def value_fixed(size, P_in, tranches, tx_sol=None):
    k = pool_k(P_in); x0 = (P_in * k) ** 0.5; tok = k / x0 - k / (x0 + size); got, ours = 0.0, size
    for frac, P_out in tranches:
        xe = max((P_out * k) ** 0.5 + ours, 1e-12); g = xe - k / (k / xe + tok * frac); got += g; ours -= g
    n_extra = max(len(tranches) - 1, 0)
    return got / size - 1 - COST - (0.002 * n_extra if tx_sol is None else tx_sol * n_extra / size)
PICK = ("29LzdSByberA", "6eRwZA7oy59f", "GRefb6jDuth9")
evs = [e for e in F.EV if e["k"][:12] in PICK]
evs.sort(key=lambda e: PICK.index(e["k"][:12]))
out = {"format": "snipetech-claims-1", "source": "Dune, first social fee claims April-December 2026 (docs/research/2026-12-02-first-social-fee-claims.md); trades of the first 30 s after the claim",
       "claims": []}
for e in evs:
    out["claims"].append({"key": e["k"], "time": e["t"], "month": e["month"], "split": e["split"], "claim_sol": round(e["claim_sol"], 9),
                          "p0": e["p0"], "claim_ix": F.CI[e["k"].split(":")[0]]["ix"],
                          "trades": [[t[0], t[1], t[2], t[3], t[4], t[5], t[6], t[8]] for t in e["after"] if t[6] <= 30]})
dst = sys.argv[1] if len(sys.argv) > 1 else "claims_3.json"
json.dump(out, open(dst, "w"), separators=(",", ":"))
EX = {"timer 20": lambda size, P, rest, t_in: hold(20)(rest, t_in, P),
      "ladder 3+2x10": lambda size, P, rest, t_in: ladder(3, 2, 10)(rest, t_in, P),
      "tp10": lambda size, P, rest, t_in: fill_tp(size, P, rest, t_in, [(0.10, 1.0)]),
      "tp5half-20half": lambda size, P, rest, t_in: fill_tp(size, P, rest, t_in, [(0.05, 0.5), (0.20, 0.5)])}
res = {}
for e in evs:
    for lab, (d, g, w) in L.items():
        ahead = F.ahead_of(e, d, g, w); n = len(ahead); P_in = ahead[-1][8] if ahead else e["p0"]; t_in = d * F.SLOT_M[e["month"]]
        e3 = without_first_buyers(e, n)
        worlds = {"A": e["after"][n:], "C": (e3 or e)["after"][n:]}
        for wd, rest in worlds.items():
            for size in (1.0, 25.0):
                for name, fn in EX.items():
                    tr = fn(size, P_in, rest, t_in)
                    res[f"{e['k'][:12]}|{lab}|{wd}|{size:g}|{name}"] = value_fixed(size, P_in, tr, tx_sol=0.002) * size
                    res[f"with_clamp|{e['k'][:12]}|{lab}|{wd}|{size:g}|{name}"] = value(size, P_in, tr, tx_sol=0.002) * size
        res[f"{e['k'][:12]}|{lab}|n_ahead"] = n; res[f"{e['k'][:12]}|{lab}|rise"] = P_in / e["p0"] - 1
        res[f"{e['k'][:12]}|{lab}|t_in"] = t_in; res[f"{e['k'][:12]}|{lab}|C differs"] = e3 is not None
print(json.dumps(res, indent=0))
