"""A first claim and the trades after it, read from the compact research file (format `snipetech-claims-1`), and the
research's world C.

The file: {"format": "snipetech-claims-1", "claims": [{"key": "<fee pda>:<mint>", "time": ISO UTC, "month": "YYYY-MM",
"split": "train" | "test" | ..., "claim_sol": SOL claimed, "p0": the spot before the claim, "claim_ix": the claim
transaction's index in its block, "trades": [[block, ix, side, sol, tokens, wallet, sec, spot], ...]}]}, where block
counts from the claim's block (0), side is 1 for a buy and -1 for a sale, sec is whole seconds after the claim and spot
the pool's price after the trade. Plain JSON or gzipped (.gz)."""

from __future__ import annotations

import gzip
import json
import math
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from .model import pool_k

# Snipers that only ever buy a claim first (the claim bot 8GRAFGxf bought first in 113 of the 115 claims it bought since
# August, after someone else twice; docs/research/2026-12-02-first-social-fee-claims.md, "The buy amount and the sale").
# In world C each of them stays out of a claim where we land ahead of its first buy.
FIRST_OR_NOTHING = (
    "8GRAFGxfEWsqFpwe6yWDVeZ5hZWgPnZ4w4ew9DVD7Hf4",
    "Aq3hx2wxPVNKdfvcGmvieYDHkAMt8ng84MFThSFNwxd8",
    "3nG9zBc6fTne3j9kkS1CB5quyt25CS29GEjvMGNKmDSz",
)
FORMAT = "snipetech-claims-1"


@dataclass(frozen=True)
class Trade:
    block: int  # blocks after the claim's block
    ix: int  # the transaction's index in its block
    side: int  # 1 buy, -1 sale
    sol: float
    tokens: float
    wallet: str
    sec: float  # seconds after the claim (block time, whole seconds)
    spot: float  # the pool's spot after this trade


@dataclass(frozen=True)
class Claim:
    key: str  # "<fee pda>:<mint>"
    time: str
    month: str
    split: str
    claim_sol: float
    p0: float
    claim_ix: int
    trades: tuple[Trade, ...]
    venue: str | None = None  # "curve" or "amm" when the file names it; else the price decides (model.pool_k)


def load_claims(path: str | Path) -> list[Claim]:
    p = Path(path)
    raw = gzip.decompress(p.read_bytes()) if p.suffix == ".gz" else p.read_bytes()
    data = json.loads(raw)
    if data.get("format") != FORMAT:
        raise ValueError(f"{p}: not a {FORMAT} file")
    out = []
    for c in data["claims"]:
        trades = tuple(
            Trade(int(b), int(ix), int(s), float(q), float(t), str(w), float(sec), float(spot))
            for b, ix, s, q, t, w, sec, spot in c["trades"]
        )
        out.append(Claim(key=c["key"], time=c["time"], month=c["month"], split=c.get("split", ""),
                         claim_sol=float(c["claim_sol"]), p0=float(c["p0"]), claim_ix=int(c["claim_ix"]),
                         trades=trades, venue=c.get("venue")))  # fmt: skip
    return out


def without_late_first_buyers(claim: Claim, n_ahead: int, wallets: Iterable[str] = FIRST_OR_NOTHING) -> Claim | None:
    """World C: each sniper of `wallets` whose first buy comes after our landing (behind the first `n_ahead` trades)
    and not before it is taken out from there on, its sales with it; the spots after it are rebuilt by taking the SOL
    it put in out of the pool. None when there is no such sniper (the claim is the same in both worlds)."""
    ahead, after = claim.trades[:n_ahead], claim.trades[n_ahead:]
    gone = {
        w
        for w in set(wallets)
        if any(t.wallet == w and t.side == 1 for t in after) and not any(t.wallet == w and t.side == 1 for t in ahead)
    }
    if not gone:
        return None
    kept, net = list(ahead), 0.0
    for t in after:
        if t.wallet in gone:
            net += t.sol if t.side == 1 else -t.sol
            continue
        k = pool_k(t.spot, claim.venue)
        x = max(math.sqrt(t.spot * k) - net, 1.0)
        kept.append(replace(t, spot=x * x / k))
    return replace(claim, trades=tuple(kept))
