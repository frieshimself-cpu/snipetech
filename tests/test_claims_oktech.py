"""OKTech ClaimSniper settings for a claim plan (snipetech.claims.oktech_plan.claim_snipers): one sniper per layer,
nothing sent. OKTech takes one buy size a sniper and only a minimum claim, so a plan whose size grows with the claim is
several snipers that all buy on a big claim."""

import pytest

from snipetech.claims.exits import FillTakeProfit, Ladder, Timer
from snipetech.claims.landing import NEXT_BLOCK_FIRST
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
