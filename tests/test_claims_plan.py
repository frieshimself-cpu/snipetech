"""A claim plan (snipetech.claims.plan): layers of OKTech claim snipers, each buying its own amount on every first claim
of at least its minimum and selling by its own exit, scored at one landing in one world. The repo's scorer must give the
research code's numbers on three real claims (tests/fixtures/claims/claims_3_research.json)."""

import json
from pathlib import Path

import pytest

from snipetech.claims.events import load_claims
from snipetech.claims.exits import FillTakeProfit, Ladder, Timer
from snipetech.claims.landing import CLAIM_BLOCK, NEXT_BLOCK_FIRST
from snipetech.claims.plan import Layer, Plan, daily_summary, layers_from_bands, score

FIXTURES = Path(__file__).parent / "fixtures" / "claims"
CLAIMS = {c.key[:12]: c for c in load_claims(FIXTURES / "claims_3.json")}
RESEARCH = json.loads((FIXTURES / "claims_3_research.json").read_text())["results"]
EXITS = {
    "timer 20": Timer(20),
    "ladder 3+2x10": Ladder(3, 2, 10),
    "tp10": FillTakeProfit(((0.10, 1.0),), hold=10),
    "tp5half-20half": FillTakeProfit(((0.05, 0.5), (0.20, 0.5)), hold=10),
}
LANDINGS = {"claim block": CLAIM_BLOCK, "next block first": NEXT_BLOCK_FIRST}


@pytest.mark.parametrize("case", sorted(RESEARCH))
def test_real_claims_score_what_the_research_code_scored(case):
    key, landing, world, size, exit_name = case.split("|")
    plan = Plan("case", LANDINGS[landing], (Layer(0.0, float(size), EXITS[exit_name]),), max_rise=None, world=world)
    assert score(plan, CLAIMS[key]) == pytest.approx(RESEARCH[case], abs=1e-9)


def test_a_claim_whose_price_ran_past_the_cap_is_not_bought():
    plan = Plan("p", NEXT_BLOCK_FIRST, (Layer(0.4, 1.0, Timer(20)),), max_rise=0.2)
    assert score(plan, CLAIMS["29LzdSByberA"]) is None  # the claim bot lifted it 270 % inside the claim's block
    assert score(plan, CLAIMS["GRefb6jDuth9"]) is not None


def test_a_claim_below_the_smallest_layer_is_not_bought():
    plan = Plan("p", CLAIM_BLOCK, (Layer(200.0, 1.0, Timer(20)),))
    assert score(plan, CLAIMS["29LzdSByberA"]) is None  # a 138.6 SOL claim


def test_layers_with_one_exit_score_like_one_buy_of_their_sum():
    claim = CLAIMS["GRefb6jDuth9"]  # 49.9 SOL claimed
    layered = Plan("l", CLAIM_BLOCK, (Layer(0.4, 10.0, Timer(20)), Layer(3.0, 5.0, Timer(20))))
    single = Plan("s", CLAIM_BLOCK, (Layer(0.4, 15.0, Timer(20)),))
    assert score(layered, claim) == pytest.approx(score(single, claim), rel=1e-12)


def test_a_claim_takes_only_the_layers_it_reaches():
    claim = CLAIMS["6eRwZA7oy59f"]  # 33.5 SOL claimed
    layered = Plan("l", NEXT_BLOCK_FIRST, (Layer(0.4, 10.0, Timer(20)), Layer(50.0, 5.0, Timer(20))))
    single = Plan("s", NEXT_BLOCK_FIRST, (Layer(0.4, 10.0, Timer(20)),))
    assert score(layered, claim) == pytest.approx(score(single, claim), rel=1e-12)


def test_each_extra_sale_of_a_layer_pays_the_sale_fee():
    claim = CLAIMS["GRefb6jDuth9"]
    cheap = Plan("c", CLAIM_BLOCK, (Layer(0.4, 10.0, Ladder(3, 2, 10)),), sale_fee_sol=0.0)
    dear = Plan("d", CLAIM_BLOCK, (Layer(0.4, 10.0, Ladder(3, 2, 10)),), sale_fee_sol=0.01)
    assert score(cheap, claim) - score(dear, claim) == pytest.approx(9 * 0.01, abs=1e-12)


def test_layers_from_bands_buys_the_difference_at_each_step():
    layers = layers_from_bands([(0.4, 10), (1, 15), (3, 20), (10, 25)], Timer(20))
    assert [(x.min_claim, x.buy_sol) for x in layers] == [(0.4, 10), (1, 5), (3, 5), (10, 5)]
    assert all(x.exit == Timer(20) for x in layers)


def test_layers_from_bands_refuses_a_smaller_size_for_a_bigger_claim():
    with pytest.raises(ValueError):
        layers_from_bands([(0.4, 10), (3, 5)], Timer(20))


def test_daily_summary_counts_days_without_a_trade_as_zero():
    points = [("2026-11-02T10:00:00Z", 2.0), ("2026-11-02T11:00:00Z", -0.5), ("2026-11-04T00:00:00Z", -1.0),
              ("2026-11-09T00:00:00Z", 3.0), ("2026-12-01T00:00:00Z", 9.0)]  # fmt: skip
    s = daily_summary(points, "2026-11-02", "2026-11-09")
    assert (s["days"], s["traded"], s["up"], s["down"]) == (8, 3, 2, 1)
    assert s["total"] == pytest.approx(3.5) and s["mean"] == pytest.approx(3.5 / 8)
    assert s["worst"] == -1.0 and s["best"] == 3.0
    assert (s["weeks"], s["weeks_up"]) == (2, 2)


def test_a_claim_on_pumpswap_scores_in_its_own_pool():
    from dataclasses import replace

    from snipetech.claims.model import GRADUATION_SPOT

    claim = next(c for c in CLAIMS.values() if c.p0 < GRADUATION_SPOT)
    plan = Plan("one", CLAIM_BLOCK, (Layer(0.0, 10.0, Timer(20)),), max_rise=None, world="A")
    assert score(plan, claim) is not None
    assert score(plan, replace(claim, venue="amm")) != pytest.approx(score(plan, claim), rel=1e-9)
