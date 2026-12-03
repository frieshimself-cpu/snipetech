"""The pool arithmetic of the first-claim strategy (snipetech.claims.model): a constant-product pool whose k is set by the
venue (the bonding curve below the graduation price, PumpSwap above), our own SOL kept in the pool until we sell."""

import math

import pytest

from snipetech.claims.model import GRADUATION_SPOT, K_AMM, K_CURVE, pool_k, sale_proceeds, tokens_for


def test_pool_k_is_the_curve_below_graduation_and_pumpswap_above():
    assert pool_k(3e-8) == K_CURVE
    assert pool_k(GRADUATION_SPOT) == K_AMM
    assert pool_k(1e-6) == K_AMM


def test_tokens_for_follows_the_constant_product():
    spot, k = 3e-8, K_CURVE
    x0 = math.sqrt(spot * k)
    assert tokens_for(2.0, spot) == pytest.approx(k / x0 - k / (x0 + 2.0), rel=1e-12)
    assert tokens_for(0.0, spot) == 0.0


def test_two_buys_one_after_the_other_get_the_tokens_of_one_buy_of_both():
    spot = 3e-8
    first = tokens_for(10.0, spot)
    second = tokens_for(15.0, spot) - first
    assert first + second == pytest.approx(tokens_for(15.0, spot), rel=1e-12)
    assert second / 5.0 < first / 10.0  # the later buy pays a higher price per token


def test_selling_everything_at_the_entry_spot_gives_the_size_back():
    assert sale_proceeds(25.0, 3e-8, [(1.0, 3e-8)]) == pytest.approx(25.0, rel=1e-12)


def test_selling_in_two_halves_at_one_spot_equals_one_sale():
    one = sale_proceeds(10.0, 3e-8, [(1.0, 4e-8)])
    two = sale_proceeds(10.0, 3e-8, [(0.5, 4e-8), (0.5, 4e-8)])
    assert two == pytest.approx(one, rel=1e-12)


def test_selling_in_parts_after_the_stake_is_back_still_equals_one_sale():
    """The coin tripled: the first half alone brings back more than the 10 SOL stake. The research's value() held our
    SOL in the pool at zero from there, and paid the second half as if the stake were still in (3 Dec)."""
    first_half = sale_proceeds(10.0, 3e-8, [(0.5, 9e-8)])
    assert first_half > 10.0
    one = sale_proceeds(10.0, 3e-8, [(1.0, 9e-8)])
    parts = sale_proceeds(10.0, 3e-8, [(0.25, 9e-8), (0.25, 9e-8), (0.25, 9e-8), (0.25, 9e-8)])
    assert parts == pytest.approx(one, rel=1e-12)


def test_a_higher_exit_spot_returns_more_and_a_lower_one_less():
    assert sale_proceeds(10.0, 3e-8, [(1.0, 3.3e-8)]) > 10.0 > sale_proceeds(10.0, 3e-8, [(1.0, 2.7e-8)])


def test_a_graduated_coin_uses_the_pumpswap_pool():
    spot = 5e-7
    x0 = math.sqrt(spot * K_AMM)
    assert tokens_for(1.0, spot) == pytest.approx(K_AMM / x0 - K_AMM / (x0 + 1.0), rel=1e-12)


def test_a_named_venue_sets_the_pool_constant_whatever_the_price():
    # Research run of 3 Dec (T7, and T6's checker): 121 coins already on PumpSwap were priced under the graduation
    # price, so the price rule gave them the curve's constant (3.219e10) instead of their own (about 1.8e10).
    low, high = GRADUATION_SPOT / 4, GRADUATION_SPOT * 2
    assert pool_k(low, "amm") == K_AMM and pool_k(high, "curve") == K_CURVE
    assert pool_k(low) == K_CURVE and pool_k(high) == K_AMM  # no venue: the price rule, as before
    assert pool_k(low, "amm?") == K_AMM  # an uncertain call still names the venue
    assert tokens_for(1.0, low, "amm") < tokens_for(1.0, low)  # a thinner pool: fewer tokens for the same SOL
    assert sale_proceeds(1.0, low, [(1.0, low)], "amm") == pytest.approx(1.0)
    with pytest.raises(ValueError):
        pool_k(low, "raydium")
