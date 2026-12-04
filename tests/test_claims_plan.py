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
    # the research code charged 3 % of the size and 0.002 SOL a sale after a layer's first, and no bids
    plan = Plan("case", LANDINGS[landing], (Layer(0.0, float(size), EXITS[exit_name]),), max_rise=None, world=world,
                bids_sol=0.0, sale_fee_sol=0.002)  # fmt: skip
    assert score(plan, CLAIMS[key]) == pytest.approx(RESEARCH[case], abs=1e-9)


def test_each_sniper_that_buys_pays_its_bids_once_a_claim():
    # Research run 2 (T4's checker, 3 Dec): no figure charged the buy's own transaction. OKTech's bids for a buy and its
    # sale are about 0.0075 SOL at its minimums, 7.5 % of a 0.1 SOL buy; each layer is a sniper of its own.
    claim = CLAIMS["GRefb6jDuth9"]  # 49.9 SOL claimed: every layer below buys
    for layers in ((Layer(0.4, 10.0, Timer(20)),), (Layer(0.4, 10.0, Timer(20)), Layer(3.0, 5.0, Timer(20)))):
        free = Plan("f", CLAIM_BLOCK, layers, bids_sol=0.0)
        paid = Plan("p", CLAIM_BLOCK, layers, bids_sol=0.01)
        assert score(free, claim) - score(paid, claim) == pytest.approx(0.01 * len(layers), abs=1e-12)


def test_a_plans_bids_are_its_tip_and_oktechs_minimum_priority_on_the_buy_and_on_its_sale():
    # a sale pays its tip (0.002) and its priority on the landed send and on about 1.47 failed duplicates (playbook 1d)
    sale = 0.002 + 2.47 * 0.001
    one = (Layer(0.4, 10.0, Timer(20)),)
    assert Plan("p", CLAIM_BLOCK, one).bids() == pytest.approx(0.002 + 0.001 + sale)
    assert Plan("p", CLAIM_BLOCK, one, tip_sol=0.05).bids() == pytest.approx(0.0555, abs=1e-4)
    assert Plan("p", CLAIM_BLOCK, one, bids_sol=0.0).bids() == 0.0
    assert Plan("p", CLAIM_BLOCK, one).sale_fee_sol == pytest.approx(sale)  # each sale after a layer's first


def test_the_size_steps_are_one_sniper_each_at_2_5_and_10_sol_sold_at_20_s():
    # Research run 2 (T5 and its checker, 3 Dec): one sniper, no layers (their gain hangs on how sellers answer our
    # size, not yet measured); 10 SOL is the most that stays positive in every sellers' case. Slippage 20 %, not run 2's
    # 35 % (the plan re-priced on complete trade lists, 4 Dec, both checkers): the buys 35 % lets through after a 20-35 %
    # rise lose; since 5 Nov, without the best 5 claims, +0.16 SOL a day against +0.94 at the level landing.
    from snipetech.claims.plans import PLANS

    for n in (2, 5, 10):
        p = PLANS[f"claims-{n}"]
        assert p.landing == CLAIM_BLOCK and p.layers == (Layer(0.4, float(n), Timer(20)),)
        assert p.slippage == 0.2 and p.tip_sol == 0.05


def test_no_named_plan_buys_more_than_20_sol_or_sells_on_anything_but_one_timer():
    # T4 and T5, checked: a take-profit at these sizes sells at OKTech's first look, the ladders won only through the
    # sale formula's error, and no buy above 30 SOL is in the data: 20 SOL is the ceiling until sellers are measured.
    from snipetech.claims.plans import PLANS

    assert all(p.biggest_buy() <= 20 for p in PLANS.values())
    assert all(isinstance(x.exit, Timer) for p in PLANS.values() for x in p.layers)


def test_a_claim_whose_price_ran_past_the_cap_is_not_bought():
    plan = Plan("p", NEXT_BLOCK_FIRST, (Layer(0.4, 1.0, Timer(20)),), max_rise=0.2)
    assert score(plan, CLAIMS["29LzdSByberA"]) is None  # the claim bot lifted it 270 % inside the claim's block
    assert score(plan, CLAIMS["GRefb6jDuth9"]) is not None


def test_a_claim_below_the_smallest_layer_is_not_bought():
    plan = Plan("p", CLAIM_BLOCK, (Layer(200.0, 1.0, Timer(20)),))
    assert score(plan, CLAIMS["29LzdSByberA"]) is None  # a 138.6 SOL claim


def test_layers_with_one_exit_score_like_one_buy_of_their_sum_less_the_second_snipers_bids():
    claim = CLAIMS["GRefb6jDuth9"]  # 49.9 SOL claimed
    layered = Plan("l", CLAIM_BLOCK, (Layer(0.4, 10.0, Timer(20)), Layer(3.0, 5.0, Timer(20))))
    single = Plan("s", CLAIM_BLOCK, (Layer(0.4, 15.0, Timer(20)),))
    assert score(layered, claim) == pytest.approx(score(single, claim) - single.bids(), rel=1e-12)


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
