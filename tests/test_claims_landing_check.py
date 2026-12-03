"""The claim landing test's reader (3 Dec 2026): where each buy of the test sniper landed, in milliseconds after the first
claim it bought on, in track T1's classes, judged by T1's marks (docs/live-recipe.md, "The claim landing test at
0.1 SOL"): 6 or more of 10 within 25 ms is full value, within 60 ms is go, fewer fails. Read off the chain: the claim
authority co-signs every claim, a claim names the social fee address, and the address's earlier payouts name the coin."""

import asyncio
import json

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
    # The corrected model (research run 2, 3 Dec; T1's landings rebuilt): the 10 SOL plan on the test period, 7.06 SOL
    # a day at the front; 10 ms keeps 6.35, 25 ms 3.87; between two measured landings, the straight line.
    assert LC.value_share(0) == 1.0
    assert LC.value_share(10) == pytest.approx(6.35 / 7.06)
    assert LC.value_share(25) == pytest.approx(3.87 / 7.06)
    assert LC.value_share(12.5) == pytest.approx((6.35 + 5.17) / 2 / 7.06)
    assert LC.value_share(None) == LC.value_share(20_000) < 0  # no claim found: later than 8 s, a loss


def test_a_landing_anywhere_in_the_claims_block_keeps_about_a_third():
    # The first curve (bot sizes, the sale formula's error, winners x 0.7) put the third at about 120 ms; corrected, a
    # buy anywhere in the claim's 215 ms block keeps a third, the next blocks less.
    assert LC.value_share(150) > 1 / 3 and LC.value_share(215) > 1 / 3 > LC.value_share(300)


def test_the_test_is_judged_by_the_averaged_value_not_by_the_sixth_fastest_buy():
    # T1's checker: five at 5 ms and five at 100 ms keep about two thirds of the front (the 6-of-10 rule failed it);
    # six at 60 ms and four at 3 s keep under a third (the 6-of-10 rule called it go).
    g = LC.grade([5] * 5 + [100] * 5)
    assert g["value_share"] == pytest.approx((7.06 + 2.91) / 2 / 7.06) and g["verdict"] == "go"
    g = LC.grade([60] * 6 + [3000] * 4)
    assert g["value_share"] < 1 / 3 and g["verdict"] == "fail"


def test_three_quarters_of_the_fronts_value_is_full_value():
    g = LC.grade([5, 5, 5, 8, 10, 10, 12, 12, 15, 5])
    assert g["verdict"] == "full value" and g["value_share"] >= 0.75
    assert (g["within_15ms"], g["within_25ms"], g["within_60ms"]) == (10, 10, 10)
    assert not g["close_call"] and not g["find_out_why"]


def test_a_result_near_a_mark_asks_for_ten_more_claims():
    g = LC.grade([14] * 10)  # 77 % of the front: full value, but within 5 points of the three-quarter mark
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
