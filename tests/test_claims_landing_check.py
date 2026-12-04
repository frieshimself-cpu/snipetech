"""The claim landing test's reader (3 Dec 2026): where each buy of the test sniper landed, in milliseconds after the first
claim it bought on, in track T1's classes, judged by T1's marks (docs/live-recipe.md, "The claim landing test at
0.1 SOL"): 6 or more of 10 within 25 ms is full value, within 60 ms is go, fewer fails. Read off the chain: the claim
authority co-signs every claim, a claim names the social fee address, and the address's earlier payouts name the coin."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from snipetech.claims import landing_check as LC
from snipetech.claims.events import FIRST_OR_NOTHING
from snipetech.solana.rpc import SolanaRpc

from .chain import Chain, claim, distribute, key, noise, sig, swap

ME = key("the test sniper's wallet")
COIN, COIN2 = key("a coin whose fees a user claimed"), key("another coin")
PDA, PDA2 = key("the user's social fee address"), key("another user's social fee address")
USER, USER2 = key("the claiming user"), key("another claiming user")
BOT = FIRST_OR_NOTHING[0]
S = 480_000_100
FAIL = {"InstructionError": [3, {"Custom": 6002}]}


def _run(coro):
    return asyncio.run(coro)


def _fill(chain: Chain, slot: int, n: int, start: int = 0) -> None:
    for i in range(n):
        chain.put(slot, noise(f"noise {slot} {start + i}", key(f"somebody {i}")))


def _our_buy(name: str = "ours", err: dict | None = None) -> dict:
    return swap(name, ME, COIN, tokens=3_000_000_000, sol=0.1, priority=0.001, tip=0.002, err=err)


def _claim_block(chain: Chain, *, ours: dict | None = None, bot: bool = True, n: int = 300) -> None:
    """The coin paid its creator fees to the user's social fee address 300 slots before; in block S: 100 others, the
    user's first claim (index 100), 30 others, our buy (index 131), the claim bot's 20 SOL buy, others up to `n`."""
    chain.put(S - 300, distribute("payout", COIN, PDA, sol=0.8))
    _fill(chain, S, 100)
    chain.put(S, claim("claim", USER, PDA, sol=0.8))
    _fill(chain, S, 30, start=100)
    chain.put(S, ours or _our_buy())
    if bot:
        chain.put(S, swap("bot", BOT, COIN, tokens=150_000_000_000, sol=20.0, priority=0.01))
    _fill(chain, S, n - len(chain.blocks[S]), start=1000)


def _check(chain: Chain) -> list[dict]:
    return _run(LC.check_wallet(chain, ME, chain.ts(S) - 60, slot_ms=215))


# -- milliseconds, classes, the verdict ---------------------------------------------------------------------------------


def test_milliseconds_in_the_claims_own_block():
    """T1: k = our index - the claim's index; k x 215 / the block's transactions."""
    assert LC.ms_after_claim(S, 100, 300, S, 135, 300, slot_ms=215) == pytest.approx(35 * 215 / 300)


def test_milliseconds_blocks_later_count_the_rest_of_the_claims_block_and_the_slots_between():
    ms = LC.ms_after_claim(S, 200, 300, S + 2, 30, 400, slot_ms=215)
    assert ms == pytest.approx(100 / 300 * 215 + 215 + 30 / 400 * 215)


def test_a_buy_that_runs_before_its_claim_is_no_reaction_to_it():
    with pytest.raises(ValueError):
        LC.ms_after_claim(S, 100, 300, S, 90, 300)
    with pytest.raises(ValueError):
        LC.ms_after_claim(S, 100, 300, S - 1, 5, 300)


@pytest.mark.parametrize(("our_slot", "ms", "cls"), [
    (S, 25.0, "A"), (S, 25.1, "B1"), (S, 60.0, "B1"), (S, 61.0, "B2"), (S + 1, 150.0, "C"), (S + 2, 400.0, "D"),
    (S + 4, 900.0, "D"), (S + 5, 1100.0, "E"), (S + 14, 3000.0, "E"), (S + 15, 3200.0, "F"), (None, None, "F"),
])  # fmt: skip
def test_the_landing_classes_of_track_t1(our_slot, ms, cls):
    assert LC.landing_class(S, our_slot, ms) == cls


def test_a_landing_is_valued_at_its_share_of_the_fronts_value():
    # The claim plan re-priced on complete trade lists (4 Dec; its checker's replay at fixed landings): the 10 SOL plan
    # on 5 Nov - 4 Dec, 6.30 SOL a day at the front; 10 ms keeps 5.99, 25 ms 6.22; between two measured landings, the
    # straight line.
    assert LC.value_share(0) == 1.0
    assert LC.value_share(10) == pytest.approx(5.99 / 6.30)
    assert LC.value_share(25) == pytest.approx(6.22 / 6.30)
    assert LC.value_share(12.5) == pytest.approx((5.99 + 6.29) / 2 / 6.30)
    assert LC.value_share(None) == LC.value_share(20_000) < 0  # no claim found: later than 1 s, a loss


def test_since_november_a_landing_after_100_ms_keeps_nothing():
    # On 5 Nov - 4 Dec the value falls off between 90 and 125 ms after the claim: 90 ms keeps 44 %, 100 ms 16 %, and
    # from 125 ms on the plan loses. The curve of 3 Dec (September - 2 December, partial lists) kept a third anywhere
    # in the claim's 215 ms block.
    assert LC.value_share(90) > 1 / 3 > LC.value_share(100) and LC.value_share(125) < 0


def test_the_test_is_judged_by_the_averaged_value_not_by_the_sixth_fastest_buy():
    # T1's checker: five at 5 ms and five at 100 ms keep about three fifths of the front (the 6-of-10 rule failed it);
    # six at 60 ms and four at 3 s keep under a third (the 6-of-10 rule called it go).
    g = LC.grade([5] * 5 + [100] * 5)
    assert g["value_share"] == pytest.approx((6.30 + 1.02) / 2 / 6.30) and g["verdict"] == "go"
    g = LC.grade([60] * 6 + [3000] * 4)
    assert g["value_share"] < 1 / 3 and g["verdict"] == "fail"


def test_three_quarters_of_the_fronts_value_is_full_value():
    g = LC.grade([5, 5, 5, 8, 10, 10, 12, 12, 15, 5])
    assert g["verdict"] == "full value" and g["value_share"] >= 0.75
    assert (g["within_15ms"], g["within_25ms"], g["within_60ms"]) == (10, 10, 10)
    assert not g["close_call"] and not g["find_out_why"]


def test_a_result_near_a_mark_asks_for_ten_more_claims():
    g = LC.grade([29] * 10)  # 77 % of the front: full value, but within 5 points of the three-quarter mark
    assert g["verdict"] == "full value" and g["close_call"] and "10 more claims" in g["words"]


def test_more_than_three_buys_at_3_s_or_later_say_find_out_why():
    g = LC.grade([10, 50, 90, 200, 3000, 3500, None, None, 80, 70])
    assert g["verdict"] == "fail" and g["late_3s"] == 4 and g["find_out_why"]


def test_fewer_than_ten_buys_is_a_count_so_far():
    g = LC.grade([10, 12])
    assert (
        g["verdict"] == "so far"
        and g["buys"] == 2
        and g["value_share"] == pytest.approx((LC.value_share(10) + LC.value_share(12)) / 2)
    )


def test_only_the_first_ten_buys_are_judged():
    g = LC.grade([300.0] * 10 + [1.0] * 6)
    assert g["verdict"] == "fail" and g["buys"] == 10


def test_sizing_up_needs_seven_of_ten_in_the_claims_block_ahead_of_the_bot_and_let_through():
    # Track T2's first condition for size (checked): 7 or more of the last 10 buys in the claim's own block, ahead of
    # the claim bot and of any buy that lifted the price 20 % (the 20 % limit refuses a buy behind such a rise).
    fast = {"ms": 10.0, "class": "A", "failed": False, "bots_before_us": []}
    late = {"ms": 150.0, "class": "C", "failed": False, "bots_before_us": []}
    g = LC.grade_rows([fast] * 7 + [late] * 3)
    assert g["ahead_in_claim_block"] == 7 and g["enough_ahead"] is True
    rows = [{**fast, "bots_before_us": ["8GRAFG"]}, {**fast, "failed": True}] + [fast] * 5 + [late] * 3
    g = LC.grade_rows(rows)
    assert g["ahead_in_claim_block"] == 5 and g["enough_ahead"] is False and "needs 7" in g["words"]
    assert LC.grade([10.0] * 10)["enough_ahead"] is None  # milliseconds alone say nothing about the bot


# -- a claim, read off its transaction ----------------------------------------------------------------------------------


def test_a_claim_is_read_off_its_instruction_in_both_versions():
    c = LC.read_claim({**claim("c1", USER, PDA, sol=0.8), "slot": S})
    assert (c["pda"], c["recipient"], c["kind"], c["slot"]) == (PDA, USER, "claim_social_fee_pda", S)
    assert c["claim_sol"] == pytest.approx(0.8) and c["sig"] == sig("c1")
    c2 = LC.read_claim(claim("c2", USER, PDA, sol=1.5, v2=True))
    assert c2["kind"] == "claim_social_fee_pda_v2" and c2["pda"] == PDA and c2["claim_sol"] == pytest.approx(1.5)


def test_a_failed_claim_or_another_transaction_is_no_claim():
    assert LC.read_claim(claim("c3", USER, PDA, sol=0.8, err={"InstructionError": [0, {"Custom": 1}]})) is None
    assert LC.read_claim(noise("n", USER)) is None
    assert LC.read_claim(swap("s", ME, COIN, tokens=10, sol=0.1)) is None


# -- each buy of the wallet, placed behind its claim ---------------------------------------------------------------------


def test_a_buy_is_placed_behind_the_first_claim_it_bought_on():
    chain = Chain()
    _claim_block(chain)
    chain.put(S + 93, swap("our sale", ME, COIN, tokens=-3_000_000_000, sol=0.11, held=3_000_000_000))
    rows = _check(chain)
    assert len(rows) == 1  # the sale 20 s later is no buy
    r = rows[0]
    assert r["sig"] == sig("ours") and r["mint"] == COIN and not r["failed"] and r["sol"] == pytest.approx(0.1)
    assert (r["slot"], r["index"], r["block_txs"]) == (S, 131, 300)
    c = r["claim"]
    assert c["sig"] == sig("claim") and (c["slot"], c["index"], c["block_txs"]) == (S, 100, 300)
    assert c["pda"] == PDA and c["claim_sol"] == pytest.approx(0.8) and c["linked"] and c["first"]
    assert r["ms"] == pytest.approx(31 * 215 / 300) and r["class"] == "A"
    assert r["bots_after_us"] == [BOT] and r["bots_before_us"] == [] and r["note"] is None


def test_a_buy_in_the_next_block_counts_the_rest_of_the_claims_block():
    chain = Chain()
    chain.put(S - 300, distribute("payout", COIN, PDA, sol=0.8))
    _fill(chain, S, 250)
    chain.put(S, claim("claim", USER, PDA, sol=0.8))
    _fill(chain, S, 49, start=250)
    _fill(chain, S + 1, 40)
    chain.put(S + 1, _our_buy())
    _fill(chain, S + 1, 159, start=40)
    r = _check(chain)[0]
    assert (r["claim"]["index"], r["claim"]["block_txs"], r["index"], r["block_txs"]) == (250, 300, 40, 200)
    assert r["ms"] == pytest.approx(50 / 300 * 215 + 40 / 200 * 215) and r["class"] == "C"


def test_of_two_claims_near_a_buy_the_one_tied_to_its_coin_is_taken():
    chain = Chain()
    chain.put(S - 300, distribute("payout", COIN, PDA, sol=0.8), distribute("payout 2", COIN2, PDA2, sol=2.0))
    _fill(chain, S, 100)
    chain.put(S, claim("claim", USER, PDA, sol=0.8))  # index 100: our coin's
    _fill(chain, S, 19, start=100)
    chain.put(S, claim("claim 2", USER2, PDA2, sol=2.0))  # index 120: nearer our buy, another coin's
    _fill(chain, S, 10, start=200)
    chain.put(S, _our_buy())  # index 131
    _fill(chain, S, 168, start=300)
    r = _check(chain)[0]
    assert r["claim"]["sig"] == sig("claim") and r["claim"]["linked"]
    assert r["ms"] == pytest.approx(31 * 215 / 300)


def test_a_buy_the_slippage_refused_still_has_a_place():
    chain = Chain()
    _claim_block(chain, ours=_our_buy(err=FAIL), bot=False)
    r = _check(chain)[0]
    assert r["failed"] and r["mint"] == COIN and r["index"] == 131 and r["class"] == "A"


def test_a_claim_the_user_made_before_is_no_first_claim():
    chain = Chain()
    chain.put(S - 200, claim("earlier claim", USER, PDA, sol=0.5))
    _claim_block(chain)
    r = _check(chain)[0]
    assert r["claim"]["sig"] == sig("claim") and r["claim"]["first"] is False
    assert "not the user's first claim" in r["note"]


def test_a_buy_with_no_claim_before_it_is_unplaced_and_counts_as_late():
    chain = Chain()
    _fill(chain, S, 5)
    chain.put(S, _our_buy())
    r = _check(chain)[0]
    assert r["claim"] is None and r["ms"] is None and r["class"] == "F" and "no claim" in r["note"]
    assert LC.grade([r["ms"]])["late_3s"] == 1


def test_a_claim_tied_to_no_coin_of_ours_is_said():
    """A claim near the buy whose address names another coin only: the buy is placed behind the nearest claim and the
    row says the tie is missing, so nobody reads it as proven."""
    chain = Chain()
    chain.put(S - 300, distribute("payout 2", COIN2, PDA2, sol=2.0))
    _fill(chain, S, 100)
    chain.put(S, claim("claim 2", USER2, PDA2, sol=2.0))
    _fill(chain, S, 30, start=100)
    chain.put(S, _our_buy())
    r = _check(chain)[0]
    assert r["claim"]["sig"] == sig("claim 2") and r["claim"]["linked"] is False and "not tied" in r["note"]


def test_a_node_without_transaction_indexes_is_read_off_the_blocks():
    chain = Chain(tx_index=False)
    _claim_block(chain)
    r = _check(chain)[0]
    assert (r["index"], r["claim"]["index"]) == (131, 100) and r["class"] == "A"


def test_the_claim_bot_buying_first_is_before_us():
    chain = Chain()
    chain.put(S - 300, distribute("payout", COIN, PDA, sol=0.8))
    _fill(chain, S, 100)
    chain.put(S, claim("claim", USER, PDA, sol=0.8))
    chain.put(S, swap("bot", BOT, COIN, tokens=150_000_000_000, sol=20.0, priority=0.01))  # index 101
    _fill(chain, S, 50, start=200)
    chain.put(S, _our_buy())  # index 152
    _fill(chain, S, 100, start=400)
    r = _check(chain)[0]
    assert r["bots_before_us"] == [BOT] and r["bots_after_us"] == []
    assert r["ms"] == pytest.approx(52 * 215 / 253) and r["class"] == "B1"


def test_the_rows_render_with_the_verdict():
    chain = Chain()
    _claim_block(chain)
    rows = _check(chain)
    text = LC.render(rows, LC.grade([r["ms"] for r in rows]))
    assert "22.2" in text and " A " in text and "1 of 10" in text and "so far" in text


# -- the bid each buy landed with, and a test of two tips ---------------------------------------------------------------
# Research run 7's checker (4 Dec): the check recorded no tip, relay, priority, compute units or leader and judged the
# first 10 buys as one batch, so it could not judge a test of two tips; and "ahead of the claim bot" also counted claims
# no bot bought on.


def _buy(name: str = "ours", **bid) -> dict:
    return swap(name, ME, COIN, tokens=3_000_000_000, sol=0.1, **{"priority": 0.001, **bid})


def test_each_buy_records_the_bid_it_landed_with():
    chain = Chain()
    _claim_block(chain, ours=_buy(tip=0.05))
    r = _check(chain)[0]
    b = r["bid"]
    assert b["priority_sol"] == pytest.approx(0.001) and b["tip_sol"] == pytest.approx(0.05) and b["tip_to"] == "nozomi"
    assert (b["cu_limit"], b["cu_price"], b["cu_used"]) == (100_000, 10_000_000, 60_000)
    assert b["unlisted_sol"] == 0 and b["nonce"] is False and r["note"] is None


def test_the_bid_of_a_version_1_transaction_is_read_from_its_message():
    # a third of the claim blocks' non-vote transactions since September are version 1, with the limit and the priority
    # fee as message fields; a claim bot's real buy on a first claim (slot 449,772,879), priority fee only
    path = next((Path(__file__).parent / "fixtures" / "tx").glob("p47F46m6*.json"))
    b = LC.read_bid(json.loads(path.read_text()))
    assert (b["cu_limit"], b["cu_price"], b["cu_used"]) == (88_114, 3_631_658_987, 74_514)
    assert b["priority_sol"] == pytest.approx(0.32) and b["tip_sol"] == 0 and b["nonce"] is True


def test_a_buy_that_landed_without_its_tip_says_none():
    # OKTech sends each buy in several versions on one durable nonce; the version without the tip sometimes lands.
    chain = Chain()
    _claim_block(chain, ours=_buy())
    b = _check(chain)[0]["bid"]
    assert b["tip_sol"] == 0 and b["tip_to"] is None


def test_sol_sent_to_an_account_no_relay_list_names_is_flagged():
    chain = Chain()
    _claim_block(chain, ours=_buy(other=0.05))
    r = _check(chain)[0]
    assert r["bid"]["tip_sol"] == 0 and r["bid"]["unlisted_sol"] == pytest.approx(0.05)
    assert "no relay list names" in r["note"]


def test_each_buy_records_the_validator_that_led_its_slot():
    chain = Chain()
    _claim_block(chain)
    assert _check(chain)[0]["leader"] == chain.leader(S)
    chain = Chain(leaders=False)  # a node that no longer holds that epoch's leader schedule
    _claim_block(chain)
    assert _check(chain)[0]["leader"] is None


def test_the_claim_bots_bid_is_recorded_beside_ours():
    chain = Chain()
    _claim_block(chain)  # the claim bot's buy behind ours: 0.01 SOL priority, no tip
    bid = _check(chain)[0]["bot_bids"][BOT]
    assert bid["priority_sol"] == pytest.approx(0.01) and bid["tip_sol"] == 0


def _row(ms: float | None, ts: int, *, cls: str = "A", tip: float = 0.05, before: tuple = (), after: tuple = (),
         failed: bool = False) -> dict:  # fmt: skip
    return {"ms": ms, "ts": ts, "class": cls, "failed": failed, "bots_before_us": list(before),
            "bots_after_us": list(after), "bid": {"tip_sol": tip}}  # fmt: skip


def test_the_verdict_counts_the_claims_a_bot_bought_on_apart():
    alone = _row(10.0, 1)
    rows = [alone] * 6 + [_row(10.0, 1, after=(BOT,))] + [_row(10.0, 1, before=(BOT,))] * 3
    g = LC.grade_rows(rows)
    assert g["ahead_in_claim_block"] == 7 and g["bot_bought"] == 4 and g["ahead_of_bot"] == 1
    assert "a claim bot bought on 4 of the 10; ours was ahead of it on 1" in g["words"]
    assert LC.grade([10.0] * 10)["bot_bought"] is None  # milliseconds alone say nothing about the bot


def test_buys_are_split_into_arms_by_the_schedule():
    rows = [_row(10.0, t) for t in (100, 200, 350, 400, 500)]
    got = LC.assign_arms(rows, [(150, "low"), (350, "high"), (450, "low")])
    assert [r["arm"] for r in got] == [None, "low", "high", "high", "low"]  # a buy at a switch is the new arm's
    assert "arm" not in rows[0]  # the rows given are left as they were


def test_each_arm_is_graded_on_its_own_and_set_against_the_first():
    low = [_row(150.0, 100 + i, cls="B2", tip=0.002) for i in range(10)]
    high = [_row(10.0, 1000 + i) for i in range(7)] + [_row(10.0, 1007 + i, tip=0.0) for i in range(3)]
    arms = LC.grade_arms(LC.assign_arms(low + high, [(100, "tip 0.002"), (1000, "tip 0.05")]))
    assert list(arms) == ["tip 0.002", "tip 0.05"]
    assert arms["tip 0.002"]["verdict"] == "fail" and arms["tip 0.05"]["verdict"] == "full value"
    assert arms["tip 0.05"]["tipped"] == 7 and arms["tip 0.002"]["median_ms"] == 150.0  # 3 landed without the tip
    assert arms["tip 0.002"]["against_first"] is None
    vs = arms["tip 0.05"]["against_first"]
    assert vs["earlier"] is True and vs["sol_a_day"] == pytest.approx(5.99 + 0.16)  # 10 ms against 150 ms
    assert vs["paid_more_a_claim"] == pytest.approx(0.7 * 0.05 - 0.002)  # a tip is paid only by the version that lands


def test_a_failed_buy_paid_its_priority_fee_but_not_its_tip():
    ok, failed = _row(10.0, 1, tip=0.05), _row(10.0, 2, tip=0.05, failed=True)
    ok["bid"]["priority_sol"] = failed["bid"]["priority_sol"] = 0.001
    vs = LC.against([_row(10.0, 0, tip=0.0)], [ok, failed])
    assert vs["paid_more_a_claim"] == pytest.approx((0.051 + 0.001) / 2)


def test_two_arms_that_land_alike_are_no_evidence_for_either():
    ms = [10, 30, 150, 20, 300, 25, 60, 15, 100, 40]
    rows = [_row(m, 100 + i, tip=0.002) for i, m in enumerate(ms)] + [_row(m, 1000 + i) for i, m in enumerate(ms[::-1])]
    vs = LC.grade_arms(LC.assign_arms(rows, [(100, "low"), (1000, "high")]))["high"]["against_first"]
    assert vs["earlier"] is False and vs["sol_a_day"] == pytest.approx(0)


def test_an_arm_that_landed_measurably_later_than_the_first_says_so():
    # The test runs its 0.05 tip first (the plan's own), then OKTech's minimum: the minimum's arm landing measurably
    # later is the evidence that the tip moves OKTech's place.
    rows = ([_row((10.0, 20.0)[i % 2], 100 + i) for i in range(10)]
            + [_row((100.0, 150.0)[i % 2], 1000 + i, cls="B2", tip=0.002) for i in range(10)])  # fmt: skip
    arms = LC.grade_arms(LC.assign_arms(rows, [(100, "tip 0.05"), (1000, "tip 0.002")]))
    vs = arms["tip 0.002"]["against_first"]
    assert vs["later"] is True and vs["earlier"] is False and vs["sol_a_day"] == pytest.approx(-5.715)
    assert "measurably later (z -29.6)" in LC.render_arms(arms)
    assert LC.grade_arms(LC.assign_arms(rows[:14], [(100, "a"), (1000, "b")]))["b"]["against_first"]["later"] is None


def test_an_arm_under_ten_buys_is_set_against_nothing_yet():
    rows = [_row(150.0, 100 + i, tip=0.002) for i in range(10)] + [_row(10.0, 1000 + i) for i in range(4)]
    vs = LC.grade_arms(LC.assign_arms(rows, [(100, "low"), (1000, "high")]))["high"]["against_first"]
    assert vs["earlier"] is None and vs["buys"] == (10, 4)


def test_the_arms_render_one_line_each():
    rows = LC.assign_arms([_row((100.0, 150.0)[i % 2], 100 + i, cls="B2", tip=0.002) for i in range(10)]
                          + [_row((10.0, 20.0)[i % 2], 1000 + i, after=(BOT,)) for i in range(10)],
                          [(100, "tip 0.002"), (1000, "tip 0.05")])  # fmt: skip
    text = LC.render_arms(LC.grade_arms(rows))
    low, high = text.splitlines()
    assert low.startswith("tip 0.002: 10 buys, 10 landed with a tip, median 125 ms") and ": fail" in low
    assert "against" not in low  # the first arm is what the others are set against
    assert high.startswith("tip 0.05: 10 buys, 10 landed with a tip, median 15 ms") and ": full value" in high
    assert "ours was ahead of it on 10" in high and "+5.71 SOL a day against tip 0.002" in high
    assert "measurably earlier (z 29.6)" in high and "not measurably" not in high


# -- the node call it needs ----------------------------------------------------------------------------------------------


def test_the_rpc_asks_a_block_for_its_signatures_only():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        if body["params"][0] == 5:
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"],
                                             "error": {"code": -32007, "message": "Slot 5 was skipped"}})  # fmt: skip
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"],
                                         "result": {"signatures": ["a", "b"], "blockTime": 1}})  # fmt: skip

    async def go():
        rpc = SolanaRpc("http://rpc.test")
        rpc.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        try:
            return await rpc.get_block_signatures(7), await rpc.get_block_signatures(5)
        finally:
            await rpc.close()

    got, skipped = asyncio.run(go())
    assert got == ["a", "b"] and skipped is None
    opts = seen[0]["params"][1]
    assert seen[0]["method"] == "getBlock" and opts["transactionDetails"] == "signatures" and opts["rewards"] is False
