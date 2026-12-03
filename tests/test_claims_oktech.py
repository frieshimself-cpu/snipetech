"""OKTech ClaimSniper settings for a claim plan (snipetech.claims.oktech_plan.claim_snipers): one sniper per layer,
nothing sent. OKTech takes one buy size a sniper and only a minimum claim, so a plan whose size grows with the claim is
several snipers that all buy on a big claim."""

import pytest

from snipetech.claims.exits import FillTakeProfit, Ladder, Timer
from snipetech.claims.landing import CLAIM_BLOCK, NEXT_BLOCK_FIRST
from snipetech.claims.oktech_plan import claim_snipers
from snipetech.claims.plan import Layer, Plan, layers_from_bands
from snipetech.oktech import PlannedSniper


def _plan(*layers):
    return Plan("test plan", NEXT_BLOCK_FIRST, tuple(layers))


def test_one_claim_sniper_per_layer_buying_the_layers_own_amount():
    plan = Plan("bands", NEXT_BLOCK_FIRST, layers_from_bands([(0.4, 10), (3, 20)], Timer(20)))
    snipers = claim_snipers(plan, tip=0.01, priority=0.001, max_buys=10)
    assert len(snipers) == 2 and all(isinstance(s, PlannedSniper) and s.kind == "claim" for s in snipers)
    first, second = (s.config for s in snipers)
    assert first["mode"] == second["mode"] == "claimsniper"
    assert (first["claimMinSol"], first["buyAmount"]) == (0.4, 10)
    assert (second["claimMinSol"], second["buyAmount"]) == (3, 10)
    assert first["tipAmount"] == 0.01 and first["priorityFee"] == 0.001
    assert first["totalSnipes"] == 10 and first["singleSnipe"] is True
    assert first["extraParams"]["seedAccount"] is False
    assert first["claimGithubUsers"] == first["claimMintAddresses"] == first["claimWalletClaims"] == []
    assert snipers[0].external_id != snipers[1].external_id


def test_the_switches_with_no_known_api_name_are_named_for_the_app():
    (sniper,) = claim_snipers(_plan(Layer(0.4, 0.1, Timer(20))))
    text = " ".join(sniper.notes)
    assert "First Claim Only" in text and "Snipe Everything" in text
    assert "20 % slippage" in text or "slippage" in text


def test_the_buy_tip_is_the_plans_own_unless_one_is_given():
    plan = Plan("p", CLAIM_BLOCK, (Layer(0.4, 10.0, Timer(20)),), tip_sol=0.05)
    (sniper,) = claim_snipers(plan)
    assert sniper.config["tipAmount"] == 0.05
    (sniper,) = claim_snipers(plan, tip=0.002)
    assert sniper.config["tipAmount"] == 0.002


def test_the_slippage_to_set_is_the_plans_own():
    (sniper,) = claim_snipers(Plan("p", CLAIM_BLOCK, (Layer(0.4, 10.0, Timer(20)),), slippage=0.35))
    assert any("slippage 35 %" in n for n in sniper.notes)
    (sniper,) = claim_snipers(_plan(Layer(0.4, 0.1, Timer(20))))  # none named: the plan's 20 % limit
    assert any("slippage 20 %" in n for n in sniper.notes)


def test_a_timer_goes_out_as_a_sell_all_timer():
    (sniper,) = claim_snipers(_plan(Layer(0.4, 0.1, Timer(20))))
    sell = sniper.config["autoSell"]
    assert sell["enabled"] is True and sell["sellAfterSeconds"] == 20 and sell["sellPercent"] == 100
    assert sell["stages"] == [{"gainPercent": None, "sellPercent": 100, "delaySellAllSeconds": 0, "sellAfterMs": 20000}]


def test_a_ladder_goes_out_as_timed_stages_the_last_selling_what_is_left():
    (sniper,) = claim_snipers(_plan(Layer(10, 5, Ladder(3, 2, 10))))
    sell = sniper.config["autoSell"]
    assert [s["sellAfterMs"] for s in sell["stages"]] == [3000 + 2000 * i for i in range(10)]
    assert [s["sellPercent"] for s in sell["stages"]] == [10.0] * 9 + [100]
    assert all(s["gainPercent"] is None for s in sell["stages"])
    assert sell["sellAfterSeconds"] == 21 and sell["sellPercent"] == 100
    assert any("never run" in n for n in sniper.notes)


def test_a_ladder_of_more_than_ten_pieces_is_refused():
    with pytest.raises(ValueError):
        claim_snipers(_plan(Layer(0.4, 1, Ladder(1, 1, 11))))


def test_a_take_profit_goes_out_as_gain_stages_with_the_hold_as_timer():
    (sniper,) = claim_snipers(_plan(Layer(0.4, 1, FillTakeProfit(((0.10, 1.0),), hold=10))))
    sell = sniper.config["autoSell"]
    assert sell["stages"][0]["gainPercent"] == 10.0 and sell["stages"][0]["sellPercent"] == 100.0
    assert sell["sellAfterSeconds"] == 10 and sell["sellPercent"] == 100


def test_bids_below_oktechs_minimums_go_out_at_the_minimums():
    (sniper,) = claim_snipers(_plan(Layer(0.4, 0.1, Timer(20))), tip=0.0005, priority=0.0)
    assert sniper.config["tipAmount"] == 0.002 and sniper.config["priorityFee"] == 0.001


def test_the_summary_names_the_claim_minimum_the_size_and_the_most_a_claim_buys():
    plan = Plan("bands", NEXT_BLOCK_FIRST, layers_from_bands([(0.4, 10), (3, 20)], Timer(20)))
    snipers = claim_snipers(plan)
    text = " ".join(snipers[1].summary)
    assert "3" in text and "10 SOL" in text and "20 SOL" in text


def test_compute_units_go_out_at_100k_by_default():
    # Our 86 buys of 20 Nov used 50,908-79,304 units; the leader ranks by fee per unit, and OKTech's default is
    # 150,000, so the same priority ranks 1.5 times higher at 100,000 (research run of 3 Dec, T6 and its check).
    (sniper,) = claim_snipers(_plan(Layer(0.4, 0.1, Timer(20))))
    assert sniper.config["extraParams"]["computeUnits"] == 100_000
    (other,) = claim_snipers(_plan(Layer(0.4, 0.1, Timer(20))), compute_units=150_000)
    assert other.config["extraParams"]["computeUnits"] == 150_000


def test_a_sale_goes_out_at_the_buys_priority_never_below_it():
    # OKTech sends a sale at the buy's priority when the sale's is set lower: 46 of 47 sends since 8 Nov
    # (docs/oktech-playbook.md), so a lower number only prints a cost that is never paid.
    (sniper,) = claim_snipers(_plan(Layer(0.4, 0.1, Timer(20))))
    assert sniper.config["autoSell"]["sellPriorityFeeSol"] == 0.001
    (low,) = claim_snipers(_plan(Layer(0.4, 0.1, Timer(20))), sell_priority=0.0001)
    assert low.config["autoSell"]["sellPriorityFeeSol"] == 0.001
    assert any("sale" in n and "buy's priority" in n for n in low.notes)
    (high,) = claim_snipers(_plan(Layer(0.4, 0.1, Timer(20))), priority=0.001, sell_priority=0.003)
    assert high.config["autoSell"]["sellPriorityFeeSol"] == 0.003


def test_the_buy_cap_is_20_by_default_and_the_summary_says_to_stop_by_hand():
    # The buy that uses up OKTech's cap has been left unsold (2 of 4 on 5-6 Nov, about 5 of 21 on 23 Nov), and refused
    # sends spend shots too: the cap sits above the buys wanted, and the sniper is stopped by hand while it holds nothing.
    (sniper,) = claim_snipers(_plan(Layer(0.4, 0.1, Timer(20))))
    assert sniper.config["totalSnipes"] == 20
    assert "by hand" in " ".join(sniper.summary)


def test_the_summary_prints_what_a_round_trip_really_costs_in_fees():
    # buy: tip + priority; each sale: its tip, plus the sale's priority on the landed send and on 1.47 failed
    # duplicates (docs/oktech-playbook.md): 0.002 + 0.001 + 0.002 + 2.47 x 0.001 = 0.00747 SOL at the minimum bid.
    (sniper,) = claim_snipers(_plan(Layer(0.4, 0.1, Timer(20))))
    text = " ".join(sniper.summary)
    assert "0.0075 SOL" in text and "7.5 %" in text
