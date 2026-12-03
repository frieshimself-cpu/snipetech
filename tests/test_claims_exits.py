"""When each layer of a claim position sells (snipetech.claims.exits.layer_sales): a sell-all timer, a ladder of equal
pieces on a clock (the claim bot's own way out), and OKTech's take-profit measured from our own average buy price, which
sells at the end of the block after the one that crossed the level and counts all our SOL in the pool."""

import math

import pytest

from snipetech.claims.events import Trade
from snipetech.claims.exits import FillTakeProfit, Ladder, Sale, Timer, layer_sales
from snipetech.claims.model import pool_k, tokens_for

P = 3e-8
K = pool_k(P)


def _trades(spots: list[float], secs: list[float] | None = None) -> list[Trade]:
    """One trade a block from block 1, at the given seconds after the claim (default: the block number)."""
    secs = secs or list(range(1, len(spots) + 1))
    return [Trade(block=i + 1, ix=0, side=1, sol=0.1, tokens=0.0, wallet="w", sec=s, spot=p)
            for i, (p, s) in enumerate(zip(spots, secs))]  # fmt: skip


def _one(exit_, rest, size=1.0, t_in=0.2):
    return layer_sales([exit_], [size], [tokens_for(size, P)], rest, t_in, P)


def test_timer_sells_at_the_last_spot_up_to_its_deadline():
    rest = _trades([3.1e-8, 3.2e-8, 3.3e-8], secs=[1, 5, 21])
    assert _one(Timer(20), rest) == [Sale(sec=20.2, layer=0, share=1.0, spot=3.2e-8)]


def test_a_timer_before_any_trade_sells_at_the_entry_spot():
    rest = _trades([3.3e-8], secs=[25])
    assert _one(Timer(20), rest) == [Sale(sec=20.2, layer=0, share=1.0, spot=P)]


def test_ladder_sells_equal_pieces_on_its_clock():
    spots = [P * (1 + 0.01 * i) for i in range(1, 31)]
    sales = _one(Ladder(start=3, step=2, pieces=10), _trades(spots), t_in=0.0)
    assert [s.sec for s in sales] == [3, 5, 7, 9, 11, 13, 15, 17, 19, 21]
    assert all(s.share == pytest.approx(0.1) for s in sales)
    assert [s.spot for s in sales] == [spots[int(t) - 1] for t in (3, 5, 7, 9, 11, 13, 15, 17, 19, 21)]


def _level(size: float, gain: float, ours: float) -> float:
    """The recorded spot at which our position's mark (our own SOL in the pool) reaches our average price + gain."""
    avg = size / tokens_for(size, P)
    return (math.sqrt(avg * (1 + gain) * K) - ours) ** 2 / K


def test_take_profit_sells_the_block_after_the_level_at_that_blocks_end():
    level = _level(10.0, 0.10, ours=10.0)
    spots = [level * 0.99, level * 1.001, level * 1.05, level * 1.2]
    sales = _one(FillTakeProfit(((0.10, 1.0),), hold=10), _trades(spots), size=10.0)
    assert sales == [Sale(sec=2, layer=0, share=1.0, spot=spots[2])]


def test_take_profit_stages_left_unreached_sell_at_the_hold():
    level = _level(10.0, 0.05, ours=10.0)
    spots = [level * 1.001, level * 1.01, level * 1.02]
    sales = _one(FillTakeProfit(((0.05, 0.5), (0.50, 0.5)), hold=10), _trades(spots), size=10.0)
    assert [(s.share, s.spot) for s in sales] == [(0.5, spots[1]), (0.5, spots[2])]
    assert sales[1].sec == pytest.approx(10.2)


def test_a_take_profit_counts_all_our_sol_in_the_pool():
    """Layer 0 (1 SOL, +10 %) shares the pool with layer 1 (20 SOL, sold at 30 s): layer 1's SOL lifts the mark, so
    layer 0 takes its profit at a recorded spot where, alone, it would not."""
    alone = _level(1.0, 0.10, ours=1.0)
    spots = [alone * 0.97, alone * 0.98, alone * 0.99]
    rest = _trades(spots)
    tp = FillTakeProfit(((0.10, 1.0),), hold=10)
    assert [s.sec for s in _one(tp, rest)] == [pytest.approx(10.2)]  # alone: the level is never reached
    sizes = [1.0, 20.0]
    toks = [tokens_for(1.0, P), tokens_for(21.0, P) - tokens_for(1.0, P)]
    together = layer_sales([tp, Timer(30)], sizes, toks, rest, 0.2, P)
    first = [s for s in together if s.layer == 0]
    assert first[0].sec == 1  # the first trade already crosses the level
