"""Pool arithmetic for claim trades, as the research measured it (scratchpad szlib.value, fc_features.land).

The pool is a constant product x * y = k in SOL and tokens; k is set by the venue: a pump.fun bonding curve or a
PumpSwap pool, as the claims file names it, else by the price (a bonding curve below the graduation price; research of
3 Dec, T7: that rule put 121 coins already on PumpSwap on the curve). Spots are SOL per token (raw token units, 6 decimals). Our buy moves the
pool and our own SOL stays in it until we sell, so a sale at a recorded spot (one the tape saw without us) is worked out
from that spot plus the SOL of ours still in the pool."""

from __future__ import annotations

import math
from collections.abc import Sequence

K_CURVE = 3.219e10  # a pump.fun bonding curve's virtual reserves, x * y in SOL x raw tokens
K_AMM = 1.76e10  # a typical PumpSwap pool of a graduated coin
GRADUATION_SPOT = 4.1e-7  # SOL per raw token: at and above it the coin trades on PumpSwap
ROUND_TRIP = 0.03  # a buy and its sale: pump.fun's fees both ways and our bids, as a share of the size
SALE_FEE_SOL = 0.002  # each sale transaction after a layer's first: its tip and priority fee


VENUES = {"curve": K_CURVE, "amm": K_AMM}


def pool_k(spot: float, venue: str | None = None) -> float:
    """The constant product of the pool a coin trades in: its venue's when named ("curve" or "amm"; a trailing "?" marks
    an uncertain call and is taken as named), else by the spot (a file without venues)."""
    if venue is not None:
        if venue.rstrip("?") not in VENUES:
            raise ValueError(f"no pool constant for the venue {venue!r}: the venues are {', '.join(VENUES)}")
        return VENUES[venue.rstrip("?")]
    return K_CURVE if spot < GRADUATION_SPOT else K_AMM


def tokens_for(sol: float, spot: float, venue: str | None = None) -> float:
    """Raw tokens a buy of `sol` gets in a pool at `spot` (before fees)."""
    k = pool_k(spot, venue)
    x0 = math.sqrt(spot * k)
    return k / x0 - k / (x0 + sol)


def sale_proceeds(size: float, entry_spot: float, sales: Sequence[tuple[float, float]],
                  venue: str | None = None) -> float:  # fmt: skip
    """SOL back from selling, in order, the given shares of the tokens a buy of `size` got at `entry_spot`, each at a
    recorded spot (the pool without us). The pool holds the recorded SOL plus our net SOL: what we put in less what our
    sales took out, which goes below zero once the sales have taken more than the stake (a profit). Selling in parts
    at one pool state therefore gets what one sale gets.

    3 Dec: the research's own value() (scratchpad szlib.py) held our SOL at zero instead of letting it go below, so each
    part sold after the stake was back was paid as if the stake were still in the pool. A one-sale exit (a timer) is
    untouched; a ladder or a staged take-profit on a coin that ran was scored too high. Before fees."""
    k = pool_k(entry_spot, venue)
    tokens = tokens_for(size, entry_spot, venue)
    got, ours = 0.0, size
    for share, spot in sales:
        x = max(math.sqrt(spot * k) + ours, 1e-12)
        g = x - k / (k / x + tokens * share)
        got += g
        ours -= g
    return got
