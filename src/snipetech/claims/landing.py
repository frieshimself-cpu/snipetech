"""Where our buy lands after a claim, and at what price (the research's fc_features.ahead_of / land).

A landing in the claim's own block (`block` 0) is `gap` transactions after the claim's own index: every trade of that
block with a lower index is ahead of us. A landing `block` blocks later is before that block's trades (`at_start`) or
after them. The claim bot itself sits a median 88 transactions behind the claim in its block (research note, 3 Dec)."""

from __future__ import annotations

from dataclasses import dataclass

from .events import Claim

# Seconds per slot by month, measured on the tape (fc_features.SLOT_M); a landing `block` slots after the claim comes
# block x this many seconds after it. A month past the table takes the last known value.
SLOT_SECONDS = {
    "2026-04": 0.394, "2026-05": 0.396, "2026-06": 0.395, "2026-07": 0.422, "2026-08": 0.370,
    "2026-09": 0.294, "2026-10": 0.218, "2026-11": 0.215, "2026-12": 0.214,
}  # fmt: skip


def slot_seconds(month: str) -> float:
    if month in SLOT_SECONDS:
        return SLOT_SECONDS[month]
    known = sorted(SLOT_SECONDS)
    earlier = [m for m in known if m <= month]
    return SLOT_SECONDS[earlier[-1] if earlier else known[0]]


@dataclass(frozen=True)
class Landing:
    name: str
    block: int  # 0: the claim's own block
    gap: int = 0  # block 0: transactions after the claim's index
    at_start: bool = False  # a later block: before its trades (True) or after them


CLAIM_BLOCK = Landing("claim block", 0, gap=50)
NEXT_BLOCK_FIRST = Landing("next block first", 1, at_start=True)
LANDINGS = {"claim-block": CLAIM_BLOCK, "next-block-first": NEXT_BLOCK_FIRST}


@dataclass(frozen=True)
class Entry:
    n_ahead: int  # trades that land before our buy
    spot: float  # the recorded spot our buy fills at (the claim price when nothing is ahead)
    rise: float  # that spot over the claim price, less 1
    t_in: float  # seconds after the claim our buy lands


def entry(claim: Claim, landing: Landing) -> Entry:
    trades = claim.trades
    if landing.block == 0:
        limit = claim.claim_ix + landing.gap
        n = sum(1 for t in trades if t.block == 0 and t.ix < limit)
    elif landing.at_start:
        n = sum(1 for t in trades if t.block < landing.block)
    else:
        n = sum(1 for t in trades if t.block <= landing.block)
    spot = trades[n - 1].spot if n else claim.p0
    return Entry(n_ahead=n, spot=spot, rise=spot / claim.p0 - 1, t_in=landing.block * slot_seconds(claim.month))
