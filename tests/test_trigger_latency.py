"""The speed test's logger (own fast bot, step 1; docs/own-buyer.md, "The speed test"): for every trigger, when it
reached this machine against its own slot, and whether a bot here could still have landed inside that block behind it.

The scalper study (docs/research/2026-12-04-run-8-what-else-pays.md) found their edge is the place right behind the
trigger inside the trigger's own block. Before any server time or SOL goes into a bot of our own, one day of this log
says whether the triggers even reach us while their block is still being made: stop if most arrive after it."""

import asyncio
import json
import threading
import time
from collections import Counter
from itertools import pairwise
from pathlib import Path

import pytest

from snipetech.solana import laserstream as LS
from snipetech.solana import trigger_latency as TL
from snipetech.solana.base58 import b58decode, b58encode
from snipetech.solana.programs import PUMP_FEES_PROGRAM, PUMP_PROGRAM

from .chain import claim, key

FX = Path(__file__).parent / "fixtures"

pytestmark = pytest.mark.skipif(not LS.available(), reason="grpc/protobuf not installed")

FIRST_SHRED, BANK, COMPLETED, PROCESSED, CONFIRMED, DEAD = 3, 5, 4, 0, 1, 6
COIN, OTHER_COIN = key("a coin a leader bought"), key("another coin")
LEADER, FOLLOWER, STRANGER = key("a listed leader"), key("a follower"), key("someone else")


def _pb(name):
    from snipetech.solana.ys import geyser_pb2

    u = geyser_pb2.SubscribeUpdate()
    u.ParseFromString((FX / "laserstream" / name).read_bytes())
    return u


def _tx(slot: int, index: int, keys: list[str]):
    from snipetech.solana.ys import geyser_pb2

    u = geyser_pb2.SubscribeUpdate()
    u.transaction.slot = slot
    u.transaction.transaction.index = index
    u.transaction.transaction.signature = bytes([slot % 251, index % 251]) * 32
    u.transaction.transaction.transaction.message.account_keys.extend(b58decode(k) for k in keys)
    return u


def _slot(slot: int, status: int):
    from snipetech.solana.ys import geyser_pb2

    return geyser_pb2.SubscribeUpdate(slot=geyser_pb2.SubscribeUpdateSlot(slot=slot, status=status))


def _meta(slot: int, executed: int):
    from snipetech.solana.ys import geyser_pb2

    return geyser_pb2.SubscribeUpdate(
        block_meta=geyser_pb2.SubscribeUpdateBlockMeta(slot=slot, executed_transaction_count=executed)
    )


_CONFIG = {"priorityFee": "priority_fee", "computeUnitLimit": "compute_unit_limit",
           "loadedAccountsDataSizeLimit": "loaded_accounts_data_size_limit", "heapSize": "heap_size"}  # fmt: skip


def _pb_from_json(tx: dict, slot: int, index: int):
    """A getTransaction answer (json encoding) in the shape LaserStream sends the same transaction in."""
    from snipetech.solana.ys import geyser_pb2

    u = geyser_pb2.SubscribeUpdate()
    u.transaction.slot = slot
    info, msg, meta = u.transaction.transaction, tx["transaction"]["message"], tx["meta"]
    info.index = index
    info.signature = b58decode(tx["transaction"]["signatures"][0])
    info.transaction.signatures.append(info.signature)
    info.transaction.message.versioned = tx.get("version", "legacy") != "legacy"
    for name, value in (msg.get("transactionConfig") or {}).items():  # version 1: the fee settings are the message's
        if value is not None:
            setattr(info.transaction.message.config, _CONFIG[name], value)
    if "fee" in meta:
        info.meta.fee = meta["fee"]
    info.transaction.message.account_keys.extend(b58decode(k) for k in msg["accountKeys"])
    for ix in msg["instructions"]:
        info.transaction.message.instructions.add(program_id_index=ix["programIdIndex"], accounts=bytes(ix["accounts"]),
                                                  data=b58decode(ix["data"]))  # fmt: skip
    for group in meta.get("innerInstructions") or []:
        g = info.meta.inner_instructions.add(index=group["index"])
        for ix in group["instructions"]:
            g.instructions.add(program_id_index=ix["programIdIndex"], accounts=bytes(ix["accounts"]),
                               data=b58decode(ix["data"]))  # fmt: skip
    loaded = meta.get("loadedAddresses") or {}
    info.meta.loaded_writable_addresses.extend(b58decode(k) for k in loaded.get("writable") or [])
    info.meta.loaded_readonly_addresses.extend(b58decode(k) for k in loaded.get("readonly") or [])
    info.meta.pre_balances.extend(meta["preBalances"])
    info.meta.post_balances.extend(meta["postBalances"])
    for name, field in (("preTokenBalances", info.meta.pre_token_balances),
                        ("postTokenBalances", info.meta.post_token_balances)):  # fmt: skip
        for b in meta.get(name) or []:
            amount = b["uiTokenAmount"]
            field.add(account_index=b["accountIndex"], mint=b["mint"], owner=b.get("owner") or "",
                      ui_token_amount={"amount": amount["amount"], "decimals": amount["decimals"]})  # fmt: skip
    return u


def _decoder(triggers: dict[tuple[int, int], list[dict]]):
    """A stand-in for the real decoder: the triggers a transaction holds, by (slot, index in block)."""

    def decode(info, slot):
        return triggers.get((int(slot), int(info.index)), [])

    return decode


def _buy(user: str, mint: str, sol: float) -> dict:
    return {"kind": "buy", "user": user, "mint": mint, "sol": sol}


def test_the_request_reads_the_curve_and_the_claims_at_processed_with_every_step_of_every_slot_and_no_failed_sends():
    """Processed, so a transaction comes while its block is still being made; the steps inside a slot (first shred,
    completed) to time it against; each block's summary for its size; landed transactions only (a failed buy is no
    trigger, and the places behind a trigger are the landed ones). pump.fun's curve program for the buys, and the
    claim authority, which co-signs every social fee claim, for the claims: the fee program would bring every PumpSwap
    trade too (it names it), a load that stamps the rest late and holds no trigger."""
    req = TL.trigger_latency_request()
    f = req.transactions["speed"]
    assert sorted(f.account_include) == sorted([PUMP_PROGRAM, TL.CLAIM_AUTHORITY])
    assert PUMP_FEES_PROGRAM not in f.account_include
    assert f.vote is False and f.failed is False and req.commitment == 0
    assert req.slots["speed"].filter_by_commitment is False and req.slots["speed"].interslot_updates is True
    assert "speed" in req.blocks_meta and not req.HasField("from_slot")


def test_only_a_transaction_that_moves_enough_sol_or_carries_a_claim_is_decoded():
    """Decoding costs about a millisecond and the stream is stamped as it is read: decoding every pump.fun transaction
    would stamp the later ones of a burst late, an artifact of our own. A cheap look at the balances (a buy of 1 SOL
    takes at least that from the buyer and puts nearly all of it in the curve) and at the claim authority's
    signature picks what is worth decoding."""
    sell = _pb("p2.bin").transaction.transaction  # a curve sale of 0.066 SOL (mainnet)
    tiny = _pb("a1.bin").transaction.transaction  # a PumpSwap buy of 0.0002 SOL
    assert TL.worth_decoding(sell, min_lamports=50_000_000) is True
    assert TL.worth_decoding(sell, min_lamports=1_000_000_000) is False
    assert TL.worth_decoding(tiny, min_lamports=1_000_000_000) is False
    signed_by_the_claim_authority = _tx(5, 1, [STRANGER, TL.CLAIM_AUTHORITY, PUMP_FEES_PROGRAM]).transaction.transaction
    assert TL.worth_decoding(signed_by_the_claim_authority, min_lamports=1_000_000_000) is True


def _json(name: str) -> dict:
    tx = json.loads((FX / "tx" / name).read_text())
    return tx.get("result", tx)


def test_the_decoder_finds_curve_buys_of_the_size_asked_and_social_fee_claims_in_real_transactions():
    big = _json("p47F46m6QWEXaYaxxio7qi9hUTJu5bzfZfNKq1EtPJm4W7BfjqmCnFfvza8stqoKuMfx9WvHeB9gCJ7Gw14R57r.json")
    (t,) = TL.decode_triggers(big, min_sol=1.0)
    assert t["kind"] == "buy" and t["sol"] == pytest.approx(10.0, abs=1e-6) and t["mint"].startswith("5oVZ7o")
    assert t["user"] and t["sig"] == big["transaction"]["signatures"][0]
    assert TL.decode_triggers(big, min_sol=20.0) == []
    launch = _json("2kHVrerhDjPoLqyUBDyZyq1mTzsAMPjRP1VEYrkxVppVKTr4ee45jV2mam67aZr82nhS6riVRFEP8BkcBDfR7XjZ.json")
    sizes = sorted(round(t["sol"], 4) for t in TL.decode_triggers(launch, min_sol=1.0))
    assert sizes == [1.3158, 1.7156]  # a create with two bundled buys of 1 SOL or more
    sale = _json("1R1aCFeCLedh6W6bUHK5yVJe2oU1UCiNgFLPeCyUvhUtnKK9kXxXiLwNHHjVNwHQpE3JdwjGN4NNU2RJzp2imAr.json")
    assert TL.decode_triggers(sale, min_sol=0.0001) == []  # a sale is no trigger
    pda, user = key("a social fee address"), key("the claiming account")
    (c,) = TL.decode_triggers({**claim("c1", user, pda, sol=0.8), "slot": 9}, min_sol=1.0)
    assert c["kind"] == "claim" and c["user"] == user and c["pda"] == pda and c["sol"] == pytest.approx(0.8)


def test_the_logger_reads_a_real_buy_and_a_claim_in_the_form_the_stream_sends_them():
    """The default decoder end to end: the cheap look, then pump.fun's own event for the buy and the balances for the
    claim's SOL (the stream's form of a transaction reaches the RPC's shape without its balances unless the logger
    adds them). A buy under the size asked is no trigger."""
    rows = []
    probe = TL.TriggerProbe(min_sol=5.0, emit=rows.append)
    big = _pb_from_json(_json("p47F46m6QWEXaYaxxio7qi9hUTJu5bzfZfNKq1EtPJm4W7BfjqmCnFfvza8stqoKuMfx9WvHeB9gCJ7Gw14R57r.json"),
                        700, 4)  # fmt: skip
    # a buy of 0.26 SOL
    small = _pb_from_json(_json("22T8QzXSMm3BkVtoWqjYGGo4fkGUnEVgUJH7Ejg1HBqZRaPj7TboB9WHrUe4xgP3b1KKXyJaodGNs6mz4EduVrZ4.json"),
                          700, 6)  # fmt: skip
    pda, user = key("another social fee address"), key("another claiming account")
    paid = _pb_from_json(claim("c2", user, pda, sol=0.8), 700, 9)
    for update, at in [(_slot(700, FIRST_SHRED), 0.0), (big, 0.05), (small, 0.06), (paid, 0.07),
                       (_slot(701, FIRST_SHRED), 0.2), (_slot(700, CONFIRMED), 0.5)]:  # fmt: skip
        probe.feed(update, at)
    buy, got = rows
    assert buy["kind"] == "buy" and buy["sol"] == pytest.approx(10.0) and buy["user"].startswith("8GRAF")
    assert buy["index"] == 4 and buy["mint"].startswith("5oVZ7o") and buy["ms_left"] == pytest.approx(150.0)
    # the buy's own bid, from a version-1 message's fee fields: 0.32 SOL of priority fee over 88,114 units
    assert buy["bid"]["priority"] == 320_000_000 and buy["bid"]["cu_limit"] == 88_114
    assert got["kind"] == "claim" and got["sol"] == pytest.approx(0.8) and got["pda"] == pda and got["user"] == user
    assert got["behind"] is None  # a claim names no coin: what stood behind it is not this logger's to say


def test_each_trigger_is_timed_against_its_own_slot_and_the_places_behind_it_in_that_block_are_counted():
    """Slot 100: its first shred reaches us at 0.00 s; the leader's 2 SOL buy at 0.15 s (index 10); a follower's
    buy of the same coin behind it at 0.21 s (index 12), a trade of another coin (index 11) and the leader's own next
    transaction (index 13: no follower); slot 101's first shred at 0.40 s (the leader has moved on: 250 ms were left);
    slot 100 complete at 0.42 s. Slot 101: a buy at 0.85 s, after slot 102's first shred at 0.80 s: too late for its
    own block. Rows are written once their slot is confirmed."""
    rows = []
    probe = TL.TriggerProbe(decode=_decoder({(100, 10): [_buy(LEADER, COIN, 2.0)],
                                             (101, 3): [_buy(STRANGER, OTHER_COIN, 1.5)]}),
                            wallets={LEADER}, emit=rows.append)  # fmt: skip
    trigger = _tx(100, 10, [LEADER, COIN, PUMP_PROGRAM])
    trigger.created_at.FromMicroseconds(1_800_000_000_146_000)  # the stream's own stamp, 4 ms before ours
    for update, at in [(_slot(100, FIRST_SHRED), 0.0), (trigger, 0.15),
                       (_tx(100, 11, [STRANGER, OTHER_COIN, PUMP_PROGRAM]), 0.18),
                       (_tx(100, 12, [FOLLOWER, COIN, PUMP_PROGRAM]), 0.21), (_tx(100, 13, [LEADER, COIN]), 0.22),
                       (_slot(101, FIRST_SHRED), 0.40), (_slot(100, COMPLETED), 0.42), (_meta(100, 1500), 0.50),
                       (_slot(102, FIRST_SHRED), 0.80), (_tx(101, 3, [STRANGER, OTHER_COIN, PUMP_PROGRAM]), 0.85),
                       (_slot(101, COMPLETED), 0.86), (_slot(100, CONFIRMED), 1.20),
                       (_slot(101, CONFIRMED), 1.60)]:  # fmt: skip
        probe.feed(update, at, wall=1_800_000_000.0 + at)
    first, second = rows
    assert first["slot"] == 100 and first["index"] == 10 and first["user"] == LEADER and first["listed"] is True
    assert first["ms_after_first_shred"] == pytest.approx(150.0)
    # the earlier of the next slot's first shred (250 ms) and its own slot's completion (270 ms)
    assert first["ms_left"] == pytest.approx(250.0) and first["ms_to_next_shred"] == pytest.approx(250.0)
    assert first["ms_before_completed"] == pytest.approx(270.0) and first["next_shred_slot"] == 101
    assert first["behind"] == 1 and first["behind_signers"] == 1 and first["block_txs"] == 1500
    assert first["dead"] is False and first["wall"] == pytest.approx(1_800_000_000.15)
    assert first["sent_at"] == pytest.approx(1_800_000_000.146)
    assert first["sig"] == b58encode(bytes([100, 10]) * 32)  # the fake decoder named none: the transaction's own
    assert second["slot"] == 101 and second["listed"] is False and second["ms_left"] == pytest.approx(-50.0)
    assert second["behind"] == 0
    out = probe.summary(margin_ms=50.0)
    assert out["buys"]["n"] == 2 and out["listed_buys"]["n"] == 1
    assert out["buys"]["left_over_ms"]["0"] == 0.5 and out["buys"]["left_over_ms"]["200"] == 0.5
    assert out["listed_buys"]["left_over_ms"]["50"] == 1.0
    v = out["verdict"]
    assert v["basis"] == "listed_buys" and v["margin_ms"] == 50.0 and v["n"] == 1 and v["share_in_time"] == 1.0
    assert v["go"] is None and v["share_high"] == 1.0 and v["share_low"] < 0.5  # one buy decides nothing


COMPUTE_BUDGET, SYSTEM = "ComputeBudget111111111111111111111111111111", "11111111111111111111111111111111"
JITO_TIP, ASTRALANE_TIP = "96gYZGLnJYVFmbjzopPSU6QiEV5fGqZNyN9nmNhvrZU5", "astra4uejePWneqNaJKuFFA8oonqCE1sqF6b45kDMZm"
THIRD, FOURTH = key("a third wallet"), key("a fourth wallet")
ROUTER, NONCE_ACCOUNT = key("a trading bot's router program"), key("a durable nonce account")
RECENT_BLOCKHASHES = "SysvarRecentB1ockHashes11111111111111111111"
VANITY_TIP, PLATFORM = key("a tip account no listed service owns"), key("a trading platform's fee account")
# a real Axiom-routed buy of 2.97 SOL (tests/fixtures/tips/, test_tx_pays.py): the platform's 1 % and a tip to an
# account the list of services does not know
ATIFZK_FEE, ATIFZK_TIP = "3Tu1Y9aNveLFN4WTAwnAwXL6tbUp5MMe3RxyybG4jTAS", "8d5jPhXwjEa9cPkQG2aFHw5cwE6KjytnPFJbmH1RgN1M"


def _bid_tx(slot: int, index: int, keys: list[str], fee: int = 5000, cu_price: int | None = None,
            cu_limit: int | None = None, tips: tuple = (), spent: int = 0, paid: tuple = (), inner_tips: tuple = (),
            nonce: bool = False):  # fmt: skip
    """A landed transaction with what it paid for its place: its fee, its compute budget instructions, its transfers
    to tip accounts (`tips`), to accounts no listed service owns (`paid`), and to tip accounts from inside a router's
    instruction (`inner_tips`); `nonce`: its first instruction advances a durable nonce account. Its fee payer
    (keys[0]) spends `spent` lamports besides all of those and the fee (a buy's SOL; below zero, SOL it took in)."""
    extra = [COMPUTE_BUDGET, SYSTEM] + [a for a, _ in (*tips, *paid, *inner_tips)]
    extra += ([ROUTER] if inner_tips else []) + ([NONCE_ACCOUNT, RECENT_BLOCKHASHES] if nonce else [])
    keys = list(dict.fromkeys(keys + extra))
    u = _tx(slot, index, keys)
    info = u.transaction.transaction
    info.transaction.signatures.append(info.signature)
    msg, cb, system = info.transaction.message, keys.index(COMPUTE_BUDGET), keys.index(SYSTEM)

    def transfer(to: str, lamports: int) -> dict:
        return {"program_id_index": system, "accounts": bytes([0, keys.index(to)]),
                "data": (2).to_bytes(4, "little") + lamports.to_bytes(8, "little")}  # fmt: skip

    if nonce:  # AdvanceNonceAccount (System instruction 4): the nonce account, the sysvar, its authority
        msg.instructions.add(program_id_index=system, data=(4).to_bytes(4, "little"),
                             accounts=bytes([keys.index(NONCE_ACCOUNT), keys.index(RECENT_BLOCKHASHES), 0]))  # fmt: skip
    if cu_limit is not None:
        msg.instructions.add(program_id_index=cb, data=b"\x02" + cu_limit.to_bytes(4, "little"))
    if cu_price is not None:
        msg.instructions.add(program_id_index=cb, data=b"\x03" + cu_price.to_bytes(8, "little"))
    for account, lamports in (*tips, *paid):
        msg.instructions.add(**transfer(account, lamports))
    if inner_tips:  # the router's own instruction, and the transfers it makes inside it
        msg.instructions.add(program_id_index=keys.index(ROUTER), accounts=bytes([0]))
        group = info.meta.inner_instructions.add(index=len(msg.instructions) - 1)
        for account, lamports in inner_tips:
            group.instructions.add(**transfer(account, lamports))
    info.meta.fee = fee
    start, out = 10 * TL.LAMPORTS, sum(t for _, t in (*tips, *paid, *inner_tips))
    info.meta.pre_balances.extend([start] + [0] * (len(keys) - 1))
    info.meta.post_balances.extend([start - fee - out - spent] + [0] * (len(keys) - 1))
    return u


def test_the_bid_of_a_real_transaction_is_its_fee_above_the_base_fee_its_tips_and_its_compute_budget():
    """What a transaction paid for its place, read from the stream's form at no cost worth counting: its priority fee
    (the fee above 5,000 lamports a signature), what it sent to a known landing service's tip account (and which),
    its compute price and limit when it sets them (a version-1 message states them as fields of its own, with no
    compute budget instruction: review of 4 Dec), its payments to accounts no listed service owns, and what its fee
    payer spent besides all that (a buy's SOL)."""
    sale = TL.bid(_pb("p2.bin").transaction.transaction)  # 400,000 units at 100,000 micro-lamports, no tip
    assert sale["priority"] == 40_000 and sale["cu_limit"] == 400_000 and sale["cu_price"] == 100_000
    assert sale["tip"] == 0 and sale["tip_to"] == [] and sale["paid_other"] == [] and sale["nonce"] is False
    sender = TL.bid(_pb("p3.bin").transaction.transaction)  # a Helius Sender tip, version 1
    assert sender["tip"] == 10_000 and sender["tip_to"] == ["helius-sender"] and sender["priority"] == 2_565
    assert sender["cu_limit"] == 256_468 and sender["cu_price"] == 10_001  # its 2,565 lamports over 256,468 units
    assert sender["paid_other"] == [["KfHbT5Jrr5SV3CDkQVCLiSNWyVv5DmuVaCzbAHrzMFQ", 46_874]]
    assert sender["sol"] == pytest.approx(0.010369792)  # 10,434,231 lamports out, less the fee, the tip and that
    amm = TL.bid(_pb("a2.bin").transaction.transaction)
    assert amm["cu_price"] == 5_000 and amm["cu_limit"] == 322_153 and amm["priority"] == 1_611


def _tip_json(name: str) -> dict:
    tx = json.loads((FX / "tips" / f"{name}.json").read_text())
    return tx.get("result", tx)


def test_a_payment_to_an_account_no_listed_service_owns_is_kept_with_its_address_never_read_as_no_tip():
    """Study FB3 and the review of 4 Dec: the winners of the place pay tip accounts the list of services does not know
    (a vanity account, an Axiom route's rotating ones), and a tip read as 0 priced the place too low. Such a payment (a
    signer's transfer to an account outside the trade's own instructions: the tape's reading, `tx.TxEvents.pays`) is
    kept with its address and amount, apart from the listed tips, so that the day's rows can be priced again once the
    account is known; what the fee payer spent leaves it out. A real Axiom-routed buy of 2.97 SOL, version 1."""
    b = TL.bid(_pb_from_json(_tip_json("AtifzK_4gW26W2jtV"), 900, 3).transaction.transaction)
    assert b["tip"] == 0 and b["tip_to"] == []
    assert b["paid_other"] == [[ATIFZK_FEE, 30_000_000], [ATIFZK_TIP, 796_456]]  # the platform's 1 %, then the tip
    assert b["priority"] == 3_544 and b["cu_limit"] == 131_256 and b["cu_price"] == 27_000
    assert b["sol"] == pytest.approx(2.97151384)  # the buy's 2.97 SOL and the rent of its token account


def test_a_tip_a_router_pays_from_inside_its_own_instruction_counts():
    """Review of 4 Dec: a trading bot's router can pay the landing service from inside its own instruction; read from
    the transaction's top-level instructions alone, that tip was 0."""
    b = TL.bid(_bid_tx(100, 11, [FOLLOWER, COIN, PUMP_PROGRAM], fee=105_000, inner_tips=((JITO_TIP, 300_000),),
                       spent=200_000_000).transaction.transaction)  # fmt: skip
    assert b["tip"] == 300_000 and b["tip_to"] == ["jito"] and b["paid_other"] == []
    assert b["sol"] == pytest.approx(0.2)


def test_a_bid_sent_on_a_durable_nonce_says_so():
    """Study FB3: 24 of 40 winners of the place sent their buy on a durable nonce, which lets one signed buy go down
    several services at once, each copy with that service's tip, while only one copy can land. A transaction whose
    first instruction advances a nonce account is marked."""
    on_nonce = TL.bid(_bid_tx(100, 11, [FOLLOWER, COIN, PUMP_PROGRAM], nonce=True).transaction.transaction)
    plain = TL.bid(_bid_tx(100, 12, [FOLLOWER, COIN, PUMP_PROGRAM]).transaction.transaction)
    assert on_nonce["nonce"] is True and plain["nonce"] is False


def test_a_bid_whose_other_payments_cannot_be_read_keeps_its_fee_and_tips(monkeypatch):
    """The bids are read outside the decoder's guard, and one transaction the tape's reader fails on must never end a
    day's run: its other payments are then not known (None), nor what its fee payer spent; its fee and tips stand."""

    def unreadable(*_args, **_kwargs):
        raise ValueError("an instruction the reader cannot read")

    monkeypatch.setattr(TL, "extract_from_transaction", unreadable)
    b = TL.bid(_bid_tx(100, 11, [FOLLOWER, COIN, PUMP_PROGRAM], fee=25_000,
                       tips=((JITO_TIP, 5_000),)).transaction.transaction)  # fmt: skip
    assert b["paid_other"] is None and b["sol"] is None and b["priority"] == 20_000 and b["tip"] == 5_000


def test_each_buy_names_the_first_wallets_behind_it_in_its_block_with_what_they_paid_for_the_place():
    """The place right behind a big buy is the one that paid the scalpers; what it costs to win is what the wallets
    that took it paid. For each buy: the first landed transactions of the same coin after it in its block, from fee
    payers other than its own, each with its distance (transactions of any kind between them), its fee payer, its bid
    and whether that bid has the buy's own fee setup (`same_setup`); and the buy's own bid. A trade of another coin and
    the buyer's own next transaction are no followers."""
    rows = []
    probe = TL.TriggerProbe(decode=_decoder({(100, 10): [_buy(LEADER, COIN, 2.0)]}), emit=rows.append)
    trigger = _bid_tx(100, 10, [LEADER, COIN, PUMP_PROGRAM], fee=1_005_000, spent=2_000_000_000)
    fast = _bid_tx(100, 11, [FOLLOWER, COIN, PUMP_PROGRAM], fee=200_000, cu_price=1_500_000, cu_limit=130_000,
                   tips=((ASTRALANE_TIP, 1_000_000), (JITO_TIP, 17_501)), spent=500_000_000)  # fmt: skip
    seller = _bid_tx(100, 15, [STRANGER, COIN, PUMP_PROGRAM], fee=15_000, spent=-300_000_000)
    third = _bid_tx(100, 20, [THIRD, COIN, PUMP_PROGRAM], fee=55_000, cu_price=250_000, cu_limit=200_000,
                    tips=((JITO_TIP, 100_000),), spent=1_000_000_000)  # fmt: skip
    for update, at in [(_slot(100, FIRST_SHRED), 0.0), (trigger, 0.10), (fast, 0.11),
                       (_bid_tx(100, 12, [STRANGER, OTHER_COIN, PUMP_PROGRAM]), 0.12),
                       (_bid_tx(100, 13, [LEADER, COIN, PUMP_PROGRAM]), 0.13), (seller, 0.14), (third, 0.15),
                       (_bid_tx(100, 22, [FOURTH, COIN, PUMP_PROGRAM]), 0.16), (_slot(101, FIRST_SHRED), 0.40),
                       (_slot(100, CONFIRMED), 0.50)]:  # fmt: skip
        probe.feed(update, at)
    (row,) = rows
    assert row["behind"] == 4 and row["behind_signers"] == 4
    assert row["bid"]["priority"] == 1_000_000 and row["bid"]["tip"] == 0 and row["bid"]["sol"] == pytest.approx(2.0)
    first, second, third_row, fourth = row["first_behind"]
    assert first == {"index": 11, "gap": 0, "payer": FOLLOWER, "priority": 195_000, "tip": 1_017_501,
                     "tip_to": ["astralane", "jito"], "cu_price": 1_500_000, "cu_limit": 130_000, "paid_other": [],
                     "nonce": False, "sol": pytest.approx(0.5), "same_setup": False}  # fmt: skip
    assert second["index"] == 15 and second["gap"] == 4 and second["payer"] == STRANGER
    assert second["priority"] == 10_000 and second["tip"] == 0 and second["cu_price"] is None
    assert second["sol"] == pytest.approx(-0.3)  # it took SOL in: a sale into the buy
    assert third_row["index"] == 20 and third_row["gap"] == 9 and third_row["tip_to"] == ["jito"]
    assert fourth["index"] == 22 and fourth["payer"] == FOURTH
    assert not any(k.startswith("_") for k in row)


def test_a_buy_names_its_first_ten_followers_and_counts_the_rest():
    """Review of 4 Dec: a leader's own run (a launch bundle, companion wallets) can fill the first places behind its
    buy, and the first outside follower behind it is the one that prices the place. Each buy names its first ten
    followers with their bids (FB3 cut the run with companions learned from the two days before; the rows let that be
    done again afterwards); an eleventh is counted in `behind` but not named."""
    rows = []
    probe = TL.TriggerProbe(decode=_decoder({(100, 0): [_buy(LEADER, COIN, 2.0)]}), emit=rows.append)
    updates = [(_slot(100, FIRST_SHRED), 0.0), (_tx(100, 0, [LEADER, COIN, PUMP_PROGRAM]), 0.1)]
    updates += [(_bid_tx(100, 1 + i, [key(f"follower {i}"), COIN, PUMP_PROGRAM]), 0.11 + i / 1000) for i in range(11)]
    for update, at in updates + [(_slot(101, FIRST_SHRED), 0.4), (_slot(100, CONFIRMED), 0.5)]:
        probe.feed(update, at)
    (row,) = rows
    assert TL.FIRST_BEHIND == 10 and row["behind"] == 11 and len(row["first_behind"]) == 10
    assert all(f["priority"] == 0 for f in row["first_behind"])  # every named one's bid was read


def test_a_follower_with_the_buys_own_fee_setup_is_flagged_and_the_place_is_priced_at_the_first_one_outside():
    """Review of 4 Dec: the summary priced the first follower of any kind, so a leader's second wallet, landing right
    behind its buy with its own fee setup, stood for the place a bot of ours would race for (FB3 found 6 of 40
    winners of the place with the big buy's exact setup, even after its run was cut out). A follower is flagged
    `same_setup` when it has the buy's tip services and a priority fee and compute price within 2 % of the buy's
    (FB3's test); the summary's `front` is priced from the first follower not flagged, `front_any` from the first of
    any kind (what `front` was until then)."""
    rows = []
    probe = TL.TriggerProbe(decode=_decoder({(100, 10): [_buy(LEADER, COIN, 2.0)]}), emit=rows.append)
    setup = {"fee": 105_000, "cu_price": 500_000, "cu_limit": 200_000}
    trigger = _bid_tx(100, 10, [LEADER, COIN, PUMP_PROGRAM], tips=((JITO_TIP, 1_000_000),), spent=2 * TL.LAMPORTS,
                      **setup)  # fmt: skip
    second_wallet = _bid_tx(100, 11, [FOLLOWER, COIN, PUMP_PROGRAM], tips=((JITO_TIP, 400_000),), spent=TL.LAMPORTS,
                            **setup)  # fmt: skip
    outsider = _bid_tx(100, 30, [STRANGER, COIN, PUMP_PROGRAM], fee=25_000, cu_price=2_000_000, cu_limit=10_000,
                       tips=((ASTRALANE_TIP, 1_000_000),), spent=500_000_000)  # fmt: skip
    for update, at in [(_slot(100, FIRST_SHRED), 0.0), (trigger, 0.10), (second_wallet, 0.11), (outsider, 0.12),
                       (_slot(101, FIRST_SHRED), 0.40), (_slot(100, CONFIRMED), 0.50)]:  # fmt: skip
        probe.feed(update, at)
    (row,) = rows
    assert row["bid"]["priority"] == 100_000 and row["bid"]["tip_to"] == ["jito"] and row["bid"]["cu_price"] == 500_000
    assert [f["same_setup"] for f in row["first_behind"]] == [True, False]
    buys = probe.summary()["buys"]
    front, any_follower = buys["front"], buys["front_any"]
    assert front["first_payers"] == [[STRANGER, 1]] and front["first_gap_le"] == {"0": 0.0, "2": 0.0, "10": 0.0}
    assert front["first_tip_to"] == {"astralane": 1} and front["first_priority"]["p50"] == 20_000.0
    assert any_follower["first_payers"] == [[FOLLOWER, 1]] and any_follower["first_gap_le"]["0"] == 1.0


def test_two_bids_have_the_same_setup_only_when_the_buy_paid_something_to_be_known_by():
    """FB3's test of one operator: the same tip services, a priority fee within 2 %, a compute price within 2 % (or
    neither sets one). A buy that paid nothing for its place (no priority fee, no tip) names nobody by its setup, and
    a bid that was not read is not known either way."""
    buy = {"priority": 100_000, "tip": 1_000_000, "tip_to": ["jito"], "cu_price": 500_000}
    assert TL.same_setup({**buy, "priority": 101_900, "tip": 5}, buy) is True  # the tip's amount is no part of it
    assert TL.same_setup({**buy, "priority": 102_500}, buy) is False
    assert TL.same_setup({**buy, "cu_price": 511_000}, buy) is False and TL.same_setup({**buy, "cu_price": None}, buy) is False
    assert TL.same_setup({**buy, "tip_to": ["jito", "nozomi"]}, buy) is False
    nothing = {"priority": 0, "tip": 0, "tip_to": [], "cu_price": None}
    assert TL.same_setup(dict(nothing), nothing) is None and TL.same_setup(TL.NO_BID, buy) is None


def test_a_follower_that_reached_us_before_its_trigger_is_named_without_its_bid():
    """The stream sends a block's transactions about in their order, not surely so. A follower that came before the
    buy it follows is named in its place, its bid not known (None), never left out (the first named would then be a
    later one) and never guessed."""
    rows = []
    probe = TL.TriggerProbe(decode=_decoder({(200, 5): [_buy(LEADER, COIN, 3.0)]}), emit=rows.append)
    for update, at in [(_slot(200, FIRST_SHRED), 0.0), (_bid_tx(200, 6, [FOLLOWER, COIN, PUMP_PROGRAM]), 0.05),
                       (_tx(200, 5, [LEADER, COIN, PUMP_PROGRAM]), 0.06),
                       (_bid_tx(200, 9, [STRANGER, COIN, PUMP_PROGRAM], fee=25_000), 0.07),
                       (_slot(201, FIRST_SHRED), 0.40), (_slot(200, CONFIRMED), 0.50)]:  # fmt: skip
        probe.feed(update, at)
    (row,) = rows
    early, later = row["first_behind"]
    assert early["index"] == 6 and early["gap"] == 0 and early["payer"] == FOLLOWER
    assert early["priority"] is None and early["tip"] is None and early["sol"] is None
    assert early["paid_other"] is None and early["nonce"] is None and early["same_setup"] is None
    assert later["index"] == 9 and later["priority"] == 20_000


def test_the_summary_gives_the_price_of_the_place_right_behind_the_triggers():
    """Over the buys the verdict is about: how often someone landed right behind (no transaction between), within 2
    and within 10, what the first one paid (priority fee and tip, spread), through which services, and the wallets
    that took that place most often: the price and the holders of the place a bot of our own would race for."""
    rows = []
    found = {(300 + 2 * i, 0): [_buy(LEADER, COIN, 1.0)] for i in range(4)}
    probe = TL.TriggerProbe(decode=_decoder(found), emit=rows.append)
    followers = {0: (1, FOLLOWER, 105_000, ((JITO_TIP, 50_000),)), 1: (1, FOLLOWER, 205_000, ((ASTRALANE_TIP, 1_000_000),)),
                 2: (4, STRANGER, 5_000, ())}  # block 3: nobody behind  # fmt: skip
    for i in range(4):
        s, t = 300 + 2 * i, float(i)
        updates = [(_slot(s, FIRST_SHRED), t), (_tx(s, 0, [LEADER, COIN, PUMP_PROGRAM]), t + 0.1)]
        if i in followers:
            index, payer, fee, tips = followers[i]
            updates.append((_bid_tx(s, index, [payer, COIN, PUMP_PROGRAM], fee=fee, tips=tips), t + 0.12))
        updates += [(_slot(s + 1, FIRST_SHRED), t + 0.4), (_slot(s, CONFIRMED), t + 0.5)]
        for update, at in updates:
            probe.feed(update, at)
    front = probe.summary()["buys"]["front"]
    assert front["n"] == 4 and front["with_follower"] == 0.75
    assert front["first_gap_le"] == {"0": 0.5, "2": 0.5, "10": 0.75}
    assert front["first_priority"] == {"n": 3, "p10": 0.0, "p50": 100_000.0, "p90": 200_000.0, "max": 200_000.0}
    # the tip's spread is over the two that paid a listed service, and the share says how many that was
    assert front["first_tip"]["n"] == 2 and front["first_tip_found"] == pytest.approx(2 / 3)
    assert front["first_tip"]["p50"] == 50_000.0 and front["first_tip"]["max"] == 1_000_000.0
    assert front["first_tip_to"] == {"jito": 1, "astralane": 1}
    assert front["first_payers"] == [[FOLLOWER, 2], [STRANGER, 1]]
    assert probe.summary()["buys"]["front_any"] == front  # no follower had a buy's own setup
    assert probe.summary()["claims"]["front"] is None  # a claim names no coin


def test_the_summary_counts_the_payments_to_unlisted_accounts_and_the_durable_nonces_apart_from_the_tips():
    """Review of 4 Dec: a tip the list of services does not know read as 0 and pulled the price of the place down. The
    first follower's payments to accounts no listed service owns stand apart from its tips: the share that made one,
    the spread of their sums and the accounts paid most often (an unlisted tip or a platform's share: the addresses say
    which); and the share that sent on a durable nonce."""
    found = {(400 + 2 * i, 0): [_buy(LEADER, COIN, 1.0)] for i in range(4)}
    probe = TL.TriggerProbe(decode=_decoder(found))
    followers = [{"tips": ((JITO_TIP, 50_000),)}, {"paid": ((VANITY_TIP, 400_000),), "nonce": True},
                 {"paid": ((VANITY_TIP, 200_000), (PLATFORM, 30_000))}, {}]  # fmt: skip
    for i, kw in enumerate(followers):
        s, t = 400 + 2 * i, float(i)
        for update, at in [(_slot(s, FIRST_SHRED), t), (_tx(s, 0, [LEADER, COIN, PUMP_PROGRAM]), t + 0.1),
                           (_bid_tx(s, 1, [FOLLOWER, COIN, PUMP_PROGRAM], **kw), t + 0.12),
                           (_slot(s + 1, FIRST_SHRED), t + 0.4), (_slot(s, CONFIRMED), t + 0.5)]:  # fmt: skip
            probe.feed(update, at)
    front = probe.summary()["buys"]["front"]
    assert front["first_tip"]["n"] == 1 and front["first_tip_found"] == 0.25
    assert front["first_paid_other"] == 0.5
    assert front["first_paid_other_lamports"] == {"n": 2, "p10": 230_000.0, "p50": 230_000.0, "p90": 400_000.0,
                                                  "max": 400_000.0}  # fmt: skip
    assert front["first_paid_other_to"] == [[VANITY_TIP, 2], [PLATFORM, 1]]
    assert front["first_nonce"] == 0.25


def test_a_trigger_on_a_dead_fork_is_written_but_never_counted_and_a_skipped_slot_does_not_stretch_its_time():
    """A processed transaction can sit on a fork that dies: it never landed, so it is no trigger anyone could follow.
    A slot with no block (skipped) sends no first shred, and a dropped stream misses some: the next first shred seen
    then comes a slot or more late, and the time left would look longer than it was. So the time left is the earlier
    of the next first shred and the trigger's own slot completing; with no first shred of the very next slot and no
    completion of its own, it is not known."""
    rows = []
    probe = TL.TriggerProbe(decode=_decoder({(200, 1): [_buy(STRANGER, COIN, 1.0)],
                                             (203, 7): [_buy(STRANGER, COIN, 1.0)],
                                             (206, 2): [_buy(STRANGER, COIN, 1.0)]}), emit=rows.append)  # fmt: skip
    for update, at in [(_slot(200, FIRST_SHRED), 0.0), (_tx(200, 1, [STRANGER, COIN]), 0.10), (_slot(200, DEAD), 0.5),
                       (_slot(203, FIRST_SHRED), 1.0), (_tx(203, 7, [STRANGER, COIN]), 1.30),
                       (_slot(203, COMPLETED), 1.45), (_slot(205, FIRST_SHRED), 1.80), (_slot(203, CONFIRMED), 2.4),
                       (_slot(206, FIRST_SHRED), 2.5), (_tx(206, 2, [STRANGER, COIN]), 2.6),
                       (_slot(208, FIRST_SHRED), 3.3), (_slot(206, CONFIRMED), 3.5)]:  # fmt: skip
        probe.feed(update, at)
    dead, late, unknown = rows
    assert dead["dead"] is True and late["dead"] is False and unknown["dead"] is False
    # slot 204 was skipped: slot 203's own completion bounds the time left, not slot 205's first shred
    assert late["ms_left"] == pytest.approx(150.0) and late["ms_to_next_shred"] == pytest.approx(500.0)
    assert late["next_shred_slot"] == 205 and late["ms_before_completed"] == pytest.approx(150.0)
    # slot 207 sent no first shred and slot 206 no completion: how long slot 206 stayed open is not known
    assert unknown["ms_left"] is None and unknown["next_shred_slot"] == 208
    out = probe.summary(margin_ms=50.0)
    assert out["buys"]["n"] == 2 and out["dead_triggers"] == 1 and out["verdict"]["n"] == 1
    assert out["verdict"]["basis"] == "buys" and out["verdict"]["share_in_time"] == 1.0  # no wallet list: every buy


def test_a_transaction_delivered_twice_or_after_its_slot_was_written_is_counted_once():
    """A stream can deliver a transaction twice (a reconnect, a switch between its nodes): it is one trigger and one
    place behind another, and a copy that comes after its slot was written changes nothing."""
    rows = []
    probe = TL.TriggerProbe(decode=_decoder({(800, 5): [_buy(LEADER, COIN, 2.0)]}), emit=rows.append)
    for update, at in [(_slot(800, FIRST_SHRED), 0.0), (_tx(800, 5, [LEADER, COIN]), 0.10),
                       (_tx(800, 5, [LEADER, COIN]), 0.11), (_tx(800, 6, [FOLLOWER, COIN]), 0.12),
                       (_tx(800, 6, [FOLLOWER, COIN]), 0.13), (_slot(801, FIRST_SHRED), 0.40),
                       (_slot(800, CONFIRMED), 1.0), (_tx(800, 5, [LEADER, COIN]), 1.2),
                       (_slot(800, CONFIRMED), 1.3)]:  # fmt: skip
        probe.feed(update, at)
    probe.flush()
    (row,) = rows
    assert row["behind"] == 1 and row["behind_signers"] == 1 and row["ms_left"] == pytest.approx(300.0)
    out = probe.summary()
    assert out["buys"]["n"] == 1 and out["txs"] == 2


def test_the_summary_says_how_late_the_steps_inside_a_slot_reached_us_against_the_streams_own_stamp():
    """Every update is stamped as it is read, so a machine or a link that falls behind stamps the next slot's first
    shred (or a slot's completion) late, and the time left looks longer than it was. The summary gives the spread of
    those steps' delay against LaserStream's own stamp, in whole ms: a wide spread says by how much the times cannot
    be trusted. A step without the stream's stamp, or read without a wall clock, is left out."""
    probe = TL.TriggerProbe(decode=_decoder({}))
    for i, (status, lag_ms) in enumerate([(FIRST_SHRED, 2), (COMPLETED, 3), (FIRST_SHRED, 2), (FIRST_SHRED, 40)]):
        u = _slot(900 + i, status)
        u.created_at.FromMicroseconds((1_800_000_000 + i) * 1_000_000)
        probe.feed(u, float(i), wall=1_800_000_000 + i + lag_ms / 1000)
    probe.feed(_slot(990, FIRST_SHRED), 9.0, wall=1_800_000_009.0)  # no stamp of the stream's
    stamped = _slot(991, FIRST_SHRED)
    stamped.created_at.FromMicroseconds(1_800_000_010 * 1_000_000)
    probe.feed(stamped, 10.0)  # no wall clock
    assert probe.summary()["feed_lag_ms"] == {"n": 4, "p10": 2.0, "p50": 2.0, "p90": 40.0, "max": 40.0}


def test_a_trigger_waits_for_the_next_first_shred_and_one_that_never_settles_is_written_unresolved():
    """A slot can be confirmed before the next slot's first shred reaches us: its trigger waits for it. A slot never
    confirmed nor dead while the logger listens is written unresolved once it falls out of the slots the logger keeps
    (and its data dropped: a day's run must not grow), and at the end of a run a confirmed slot still waiting is
    written as landed without its time left. A transaction the decoder fails on is counted, never fatal."""
    rows = []
    far = 601 + TL.KEEP_SLOTS + TL.PRUNE_EVERY
    found = {(600, 1): [_buy(STRANGER, COIN, 1.0)], (601, 1): [_buy(STRANGER, COIN, 1.0)],
             (far + 1, 1): [_buy(STRANGER, COIN, 1.0)]}  # fmt: skip

    def decode(info, slot):
        if slot == 602:
            raise ValueError("an instruction the decoder cannot read")
        return found.get((slot, int(info.index)), [])

    probe = TL.TriggerProbe(decode=decode, emit=rows.append)
    for update, at in [(_slot(600, FIRST_SHRED), 0.0), (_tx(600, 1, [STRANGER, COIN]), 0.05),
                       (_slot(600, CONFIRMED), 0.1)]:  # fmt: skip
        probe.feed(update, at)
    assert rows == []  # confirmed, but the time left is not known yet
    for update, at in [(_slot(601, FIRST_SHRED), 0.2), (_tx(601, 1, [STRANGER, COIN]), 0.25),
                       (_tx(602, 0, [STRANGER, COIN]), 0.4), (_slot(far, FIRST_SHRED), 100.0),
                       (_tx(far + 1, 1, [STRANGER, COIN]), 100.3), (_slot(far + 1, CONFIRMED), 100.5)]:  # fmt: skip
        probe.feed(update, at)
    probe.flush()
    landed, lost, last = rows
    assert landed["slot"] == 600 and landed["dead"] is False and landed["ms_left"] == pytest.approx(150.0)
    assert lost["slot"] == 601 and lost["dead"] is None
    assert last["slot"] == far + 1 and last["dead"] is False and last["ms_left"] is None
    assert 600 not in probe.txs and 600 not in probe.sigs and 601 not in probe.first_shred
    out = probe.summary()
    assert out["unresolved"] == 1 and out["decode_errors"] == 1 and out["buys"]["n"] == 2
    assert out["verdict"]["n"] == 1  # the trigger without its time left counts as landed, not as timed


def test_a_confirmed_trigger_still_waiting_when_its_slot_is_dropped_is_written_landed_without_its_time_left():
    """A confirmed slot landed, whether or not the next first shred came before the logger dropped it: it is written
    as landed with its time left unknown, never as unresolved (that is for a slot that never settled)."""
    rows = []
    far = 700 + TL.KEEP_SLOTS + TL.PRUNE_EVERY
    probe = TL.TriggerProbe(decode=_decoder({(700, 1): [_buy(STRANGER, COIN, 1.0)]}), emit=rows.append)
    for update, at in [(_slot(700, FIRST_SHRED), 0.0), (_tx(700, 1, [STRANGER, COIN]), 0.05),
                       (_slot(700, CONFIRMED), 0.1), (_slot(far, CONFIRMED), 200.0)]:  # fmt: skip
        probe.feed(update, at)
    (row,) = rows
    assert row["slot"] == 700 and row["dead"] is False and row["ms_left"] is None
    assert probe.summary()["unresolved"] == 0 and 700 not in probe.waiting


def test_a_slot_the_cluster_confirmed_is_never_written_dead_by_a_dead_status_that_comes_after():
    """A leader can make two versions of one slot, and the logger knows a slot by its number. Once the slot is
    confirmed, a dead status for it is the other version's: the confirmed slot's triggers landed."""
    rows = []
    probe = TL.TriggerProbe(decode=_decoder({(500, 3): [_buy(STRANGER, COIN, 1.0)]}), emit=rows.append)
    for update, at in [(_slot(500, FIRST_SHRED), 0.0), (_tx(500, 3, [STRANGER, COIN]), 0.10),
                       (_slot(500, CONFIRMED), 0.30), (_slot(500, DEAD), 0.35),
                       (_slot(501, FIRST_SHRED), 0.40)]:  # fmt: skip
        probe.feed(update, at)
    (row,) = rows
    assert row["dead"] is False and row["ms_left"] == pytest.approx(300.0)
    assert probe.summary()["dead_triggers"] == 0


def _verdict(lefts: list[float]) -> dict:
    """The verdict on one buy per slot, each with this many ms left before the next slot's first shred."""
    rows = []
    found = {(1000 + 2 * i, 0): [_buy(LEADER, COIN, 1.0)] for i in range(len(lefts))}
    probe = TL.TriggerProbe(decode=_decoder(found), emit=rows.append)
    for i, left in enumerate(lefts):
        s, t = 1000 + 2 * i, float(i)
        for update, at in [(_slot(s, FIRST_SHRED), t), (_tx(s, 0, [LEADER, COIN]), t + 0.4 - left / 1000),
                           (_slot(s + 1, FIRST_SHRED), t + 0.4), (_slot(s, CONFIRMED), t + 0.5)]:  # fmt: skip
            probe.feed(update, at)
    assert [round(r["ms_left"]) for r in rows] == [round(x) for x in lefts]
    return probe.summary(margin_ms=50.0)["verdict"]


def test_the_verdict_says_go_or_stop_only_when_there_are_enough_triggers_to_be_sure():
    """The speed test's stop rule: go when at least half the triggers came with more than the margin left, stop when
    fewer did, and each only when there are enough of them to be sure of it (95 %): a handful decides nothing, and
    neither does a share too close to half."""
    few = _verdict([100, 30, 10])
    assert few["share_in_time"] == pytest.approx(1 / 3) and few["go"] is None and few["share_high"] > 0.5
    slow = _verdict([100] * 10 + [30] * 30)
    assert slow["share_in_time"] == 0.25 and slow["share_high"] == pytest.approx(0.402, abs=1e-3)
    assert slow["go"] is False
    fast = _verdict([100] * 30 + [30] * 10)
    assert fast["share_in_time"] == 0.75 and fast["share_low"] == pytest.approx(0.598, abs=1e-3)
    assert fast["go"] is True
    half = _verdict([100] * 50 + [30] * 50)
    assert half["share_in_time"] == 0.5 and half["go"] is None  # 40 % to 60 %: not sure either way


def test_the_verdict_needs_timed_triggers_from_at_least_thirty_blocks():
    """Review of 4 Dec: four buys in time gave go (the 95 % range of 4 in 4 starts at 0.51), and four buys in one block
    share that block's end, so they are about one look, not four. Go or stop needs timed triggers from at least
    `MIN_SLOTS` different blocks; the verdict says how many it had."""
    assert TL.MIN_SLOTS == 30
    four = _verdict([100] * 4)
    assert four["share_low"] > 0.5 and four["slots"] == 4 and four["go"] is None
    rows = []
    probe = TL.TriggerProbe(decode=_decoder({(3000, i): [_buy(LEADER, COIN, 1.0)] for i in range(4)}), emit=rows.append)
    for update, at in [(_slot(3000, FIRST_SHRED), 0.0), (_tx(3000, 0, [LEADER, COIN]), 0.10),
                       (_tx(3000, 1, [LEADER, COIN]), 0.11), (_tx(3000, 2, [LEADER, COIN]), 0.12),
                       (_tx(3000, 3, [LEADER, COIN]), 0.13), (_slot(3001, FIRST_SHRED), 0.40),
                       (_slot(3000, CONFIRMED), 0.50)]:  # fmt: skip
        probe.feed(update, at)
    one_block = probe.summary(margin_ms=50.0)["verdict"]  # an operator's wallets on one coin, or one launch bundle
    assert one_block["n"] == 4 and one_block["slots"] == 1 and one_block["share_low"] > 0.5 and one_block["go"] is None
    late = _verdict([30] * 29)
    assert late["share_high"] < 0.5 and late["slots"] == 29 and late["go"] is None
    enough = _verdict([100] * 30)
    assert enough["slots"] == 30 and enough["go"] is True


def test_the_time_left_is_the_earlier_end_of_the_block_and_a_step_delivered_twice_keeps_its_first_stamp():
    """Review of 4 Dec: no test had a block whose completion reached us before the next slot's first shred (the last
    slot of a leader whose successor is far away), so a logger that took the first shred whenever it was known passed
    every test. A step delivered twice (a reconnect, a switch between the stream's nodes) keeps its first stamp: a later
    copy would stamp the end of the block late and stretch the time left."""
    rows = []
    probe = TL.TriggerProbe(decode=_decoder({(1500, 2): [_buy(STRANGER, COIN, 1.0)]}), emit=rows.append)
    for update, at in [(_slot(1500, FIRST_SHRED), 0.0), (_tx(1500, 2, [STRANGER, COIN]), 0.10),
                       (_slot(1500, COMPLETED), 0.12), (_slot(1501, FIRST_SHRED), 0.27),
                       (_slot(1500, COMPLETED), 0.30), (_slot(1501, FIRST_SHRED), 0.45),
                       (_slot(1500, CONFIRMED), 0.60)]:  # fmt: skip
        probe.feed(update, at)
    (row,) = rows
    assert row["ms_left"] == pytest.approx(20.0) and row["ms_before_completed"] == pytest.approx(20.0)
    assert row["ms_to_next_shred"] == pytest.approx(170.0) and row["next_shred_slot"] == 1501
    assert probe.summary(margin_ms=50.0)["buys"]["left_over_ms"]["50"] == 0.0


def test_a_buy_counts_as_listed_by_its_buyer_or_its_fee_payer_and_a_claim_is_never_in_the_verdict():
    """Review of 4 Dec: in every test the buyer was its own fee payer, and no test had a claim next to the buys the
    verdict reads. A listed leader's buy sent by another fee payer, and a buy a listed wallet sends for another buyer,
    are both the leader's; a claim is timed and written, never part of the go or stop."""
    rows = []
    found = {(1600, 1): [_buy(FOLLOWER, COIN, 1.0)], (1600, 2): [_buy(LEADER, COIN, 1.0)],
             (1600, 3): [{"kind": "claim", "user": LEADER, "pda": FOLLOWER, "sol": 0.5}],
             (1600, 4): [_buy(STRANGER, COIN, 1.0)]}  # fmt: skip
    probe = TL.TriggerProbe(decode=_decoder(found), wallets={LEADER}, emit=rows.append)
    for update, at in [(_slot(1600, FIRST_SHRED), 0.0), (_tx(1600, 1, [LEADER, COIN]), 0.10),
                       (_tx(1600, 2, [STRANGER, COIN]), 0.11), (_tx(1600, 3, [LEADER, FOLLOWER]), 0.12),
                       (_tx(1600, 4, [STRANGER, COIN]), 0.13), (_slot(1601, FIRST_SHRED), 0.40),
                       (_slot(1600, CONFIRMED), 0.50)]:  # fmt: skip
        probe.feed(update, at)
    assert [(r["kind"], r["listed"]) for r in rows] == [("buy", True), ("buy", True), ("claim", True), ("buy", False)]
    out = probe.summary(margin_ms=50.0)
    assert out["claims"]["n"] == 1 and out["verdict"]["basis"] == "listed_buys" and out["verdict"]["n"] == 2


def test_the_run_reconnects_after_a_drop_writes_every_row_and_ends_on_time(tmp_path):
    """A day-long run outlives single streams: a drop is counted and the stream is opened again; every finished
    trigger is a line in the rows file, and the summary is rewritten at every drop, as the run goes and once at its
    end, which alone says it is done (a run cut short by its job limit leaves a summary that says it is not)."""
    opened, at_drop = [], []
    rows_path = tmp_path / "speed.jsonl"

    def subscribe(request):
        opened.append(request)
        n = len(opened)
        if n == 2:  # what a reader finds while the stream is down
            at_drop.append(json.loads(Path(str(rows_path) + ".summary.json").read_text()))

        async def updates():
            if n == 1:
                yield _slot(400, FIRST_SHRED), 0.0
                yield _tx(400, 2, [LEADER, COIN]), 0.1
                yield _slot(401, FIRST_SHRED), 0.4
                yield _slot(400, CONFIRMED), 1.0
                raise RuntimeError("stream reset by peer")
            yield _slot(500, FIRST_SHRED), 2.0
            yield _tx(500, 4, [LEADER, COIN]), 2.1
            yield _slot(501, FIRST_SHRED), 2.4
            yield _slot(500, CONFIRMED), 3.0
            yield _slot(502, FIRST_SHRED), 9.0  # past the run's end

        return updates()

    # the stamps above are on the run's clock: it reads 0.0 when the run starts
    out = asyncio.run(TL.run(secs=5.0, rows_path=rows_path, min_sol=1.0, wallets=None, margin_ms=50.0,
                             subscribe=subscribe, decode=_decoder({(400, 2): [_buy(LEADER, COIN, 1.0)],
                                                                   (500, 4): [_buy(LEADER, COIN, 1.0)]}),
                             retry_secs=0.0, clock=lambda: 0.0))  # fmt: skip
    assert len(opened) == 2 and out["reconnects"] == 1 and "stream reset by peer" in out["errors"][0]
    lines = [json.loads(x) for x in rows_path.read_text().splitlines()]
    assert [r["slot"] for r in lines] == [400, 500]
    assert json.loads(Path(str(rows_path) + ".summary.json").read_text())["buys"]["n"] == 2
    assert out["buys"]["n"] == 2 and out["verdict"]["n"] == 2
    assert out["first_shreds"] == 5  # slots 400, 401, 500, 501 and 502
    assert out["done"] is True and out["secs_asked"] == 5.0
    assert out["secs_down"] == pytest.approx(1.0)  # from the drop after 1.0 s to the new stream's first update at 2.0
    (down,) = at_drop
    assert down["done"] is False and down["buys"]["n"] == 1 and "stream reset by peer" in down["errors"][0]


def test_a_run_stops_after_five_minutes_when_the_feed_sends_no_first_shreds(tmp_path):
    """The time left is measured to the next slot's first shred, which comes only if the feed sends the steps inside a
    slot (interslot updates). A feed that does not would leave every trigger untimed for a whole day: the run stops
    after five minutes with an error that says so."""
    opened = []

    def subscribe(request):
        opened.append(request)
        n = len(opened)

        async def updates():
            if n == 1:
                for s in range(400):  # a slot's status each second, never a first shred
                    yield _slot(1000 + s, CONFIRMED), float(s)
                return
            yield _slot(5000, CONFIRMED), 86_400.0  # a run without the guard ends here: it fails, it does not hang

        return updates()

    out = asyncio.run(TL.run(secs=86_400.0, rows_path=tmp_path / "speed.jsonl", subscribe=subscribe,
                             decode=_decoder({}), retry_secs=0.0, clock=lambda: 0.0))  # fmt: skip
    assert out["first_shreds"] == 0 and out["secs"] == pytest.approx(TL.NO_FIRST_SHRED_SECS)
    assert "first shred" in out["errors"][-1] and len(opened) == 1 and out["done"] is False


def test_a_run_the_feed_gives_nothing_stops_after_five_minutes_and_keeps_the_feeds_error(tmp_path):
    """A stream refused at every try (a wrong key, say) sends no update at all: the run stops after five minutes too,
    with the stream's own error kept, instead of retrying all day without a summary."""
    ticks = iter(range(0, 10**6, 100))  # the run's clock: 100 s further at each look

    def subscribe(request):
        async def updates():
            raise RuntimeError("unauthenticated: the key was refused")
            yield  # an async generator, like the real stream

        return updates()

    out = asyncio.run(TL.run(secs=86_400.0, rows_path=tmp_path / "speed.jsonl", subscribe=subscribe, retry_secs=0.0,
                             clock=lambda: float(next(ticks))))  # fmt: skip
    assert out["reconnects"] == 2 and out["secs"] == pytest.approx(300.0) and out["secs_down"] == pytest.approx(300.0)
    assert "unauthenticated" in out["errors"][0] and "first shred" in out["errors"][-1]


def test_the_summary_says_how_long_the_stream_was_down(tmp_path):
    """Review of 4 Dec: the time the stream was down counted as listening, so a day refused after its first minutes
    ended with `secs` equal to `secs_asked` and read as a whole day's verdict. `secs_down` is the time from the start
    and from each drop to the next update a stream delivered (or to the run's end), and `reconnects` counts the tries
    to open it again. `done` still says only that the run reached its end."""
    ticks = iter([0.0, 10.0, 40.0, 70.0, 100.0])  # the run's clock: at its start, then at each look after a drop
    opened = []

    def subscribe(request):
        opened.append(request)
        n = len(opened)

        async def updates():
            if n == 1:
                for s in range(11):
                    yield _slot(2000 + s, FIRST_SHRED), float(s)
                raise RuntimeError("PERMISSION_DENIED: project is suspended")
            raise RuntimeError("PERMISSION_DENIED: project is suspended")
            yield  # an async generator, like the real stream

        return updates()

    out = asyncio.run(TL.run(secs=100.0, rows_path=tmp_path / "speed.jsonl", subscribe=subscribe,
                             decode=_decoder({}), retry_secs=0.0, clock=lambda: next(ticks)))  # fmt: skip
    assert out["done"] is True and out["secs"] == pytest.approx(100.0) and out["secs_asked"] == 100.0
    assert out["secs_down"] == pytest.approx(90.0) and out["reconnects"] == 3 and len(opened) == 4


def test_a_snapshot_keeps_the_summary_of_its_moment_while_the_probe_goes_on():
    """What a summary built on another thread reads (`run`): its own copy of the finished triggers and of the feed's
    lag, which the triggers and stamps that come meanwhile leave as they were."""
    found = {(1700, 2): [_buy(STRANGER, COIN, 1.0)], (1702, 2): [_buy(STRANGER, COIN, 1.0)]}
    probe = TL.TriggerProbe(decode=_decoder(found))
    for update, at in [(_slot(1700, FIRST_SHRED), 0.0), (_tx(1700, 2, [STRANGER, COIN]), 0.1),
                       (_slot(1701, FIRST_SHRED), 0.4), (_slot(1700, CONFIRMED), 0.5)]:  # fmt: skip
        probe.feed(update, at)
    snap = probe.snapshot()
    stamped = _slot(1702, FIRST_SHRED)
    stamped.created_at.FromMicroseconds(1_800_000_000 * 1_000_000)
    probe.feed(stamped, 0.8, 1_800_000_000.005)
    for update, at in [(_tx(1702, 2, [STRANGER, COIN]), 0.9), (_slot(1703, FIRST_SHRED), 1.2),
                       (_slot(1702, CONFIRMED), 1.3)]:  # fmt: skip
        probe.feed(update, at)
    later, then = probe.summary(), snap.summary()
    assert later["triggers"] == 2 and later["feed_lag_ms"]["n"] == 1
    assert then["triggers"] == 1 and then["feed_lag_ms"] == TL._spread_counts(Counter())


def test_a_minutes_summary_is_built_off_the_loop_so_the_stream_is_read_on_and_the_last_summary_wins(tmp_path,
                                                                                                    monkeypatch):
    """Review of 4 Dec: the summary is rebuilt from every trigger once a minute, about 0.6 s at 100,000 triggers (a day
    at 1 SOL). Built on the loop, it held the stream that long, and the updates read meanwhile were stamped late: the
    very times the log measures. A minute's summary is built on a thread from a snapshot, while the stream is read on;
    the run's last summary is written after any minute's still being built, so the file ends with it."""
    real = TL.TriggerProbe.summary
    built_on_the_loop = []

    def slow_first(self, margin_ms=50.0):
        built_on_the_loop.append(threading.current_thread() is threading.main_thread())
        if len(built_on_the_loop) == 1:
            time.sleep(0.6)  # a day's worth of triggers
        return real(self, margin_ms)

    monkeypatch.setattr(TL.TriggerProbe, "summary", slow_first)
    pulls = []
    rows_path = tmp_path / "speed.jsonl"

    def subscribe(request):
        async def updates():
            for k, at in enumerate([0.0, 30.0, 61.0, 61.1, 61.2, 61.3, 61.4, 61.5, 62.0, 200.0]):
                pulls.append(time.perf_counter())
                yield _slot(3000 + k, FIRST_SHRED), at
                await asyncio.sleep(0.03)

        return updates()

    out = asyncio.run(TL.run(secs=100.0, rows_path=rows_path, subscribe=subscribe, decode=_decoder({}),
                             clock=lambda: 0.0))  # fmt: skip
    assert max(b - a for a, b in pairwise(pulls)) < 0.3  # on the loop, one gap took the whole 0.6 s
    assert built_on_the_loop[0] is False
    written = json.loads(Path(str(rows_path) + ".summary.json").read_text())
    assert written["done"] is True and written == out and out["first_shreds"] == 10


def test_a_minutes_summary_that_cannot_be_written_is_an_error_of_the_run_and_no_drop(tmp_path, monkeypatch):
    """A minute's summary written on a thread can fail (a full disk): the run goes on, says so in its errors, and
    counts no drop of the stream for it."""
    real = TL._write_json

    def full(path, data):
        if not data["done"] and threading.current_thread() is not threading.main_thread():
            raise OSError(28, "No space left on device")
        real(path, data)

    monkeypatch.setattr(TL, "_write_json", full)

    def subscribe(request):
        async def updates():
            for k, at in enumerate([0.0, 61.0, 62.0, 63.0, 200.0]):
                yield _slot(3100 + k, FIRST_SHRED), at
                await asyncio.sleep(0.02)

        return updates()

    out = asyncio.run(TL.run(secs=100.0, rows_path=tmp_path / "speed.jsonl", subscribe=subscribe,
                             decode=_decoder({}), clock=lambda: 0.0))  # fmt: skip
    assert out["done"] is True and out["reconnects"] == 0 and out["first_shreds"] == 5
    assert any("No space left on device" in e for e in out["errors"])


def test_doctor_runs_the_speed_log_only_when_asked_with_the_wallet_list_and_the_margin(tmp_path, capsys, monkeypatch):
    from snipetech.cli import main

    seen = {}

    async def run(**kw):
        seen.update(kw)
        return {"buys": {"n": 0}, "verdict": None}

    monkeypatch.setattr(TL, "run", run)
    wallets = tmp_path / "leaders.txt"
    wallets.write_text(f"{LEADER}\n\n{FOLLOWER}\n")
    assert main(["--db", str(tmp_path / "t.db"), "doctor", "--trigger-latency", "86400", "--min-sol", "1",
                 "--wallets", str(wallets), "--margin-ms", "80"]) == 0  # fmt: skip
    assert json.loads(capsys.readouterr().out) == {"buys": {"n": 0}, "verdict": None}
    assert seen["secs"] == 86400.0 and seen["min_sol"] == 1.0 and seen["margin_ms"] == 80.0
    assert seen["wallets"] == {LEADER, FOLLOWER}
    # a folder of its own: the job tools read every .json file in jobs/ as a job record, and the summary is one
    assert seen["rows_path"].parent == tmp_path / "speed" and seen["rows_path"].name.startswith("trigger-latency-")


def test_a_remote_speed_log_gets_the_time_limit_its_seconds_need():
    """Review of 4 Dec: `remote run doctor --trigger-latency 86400` without `--timeout` got the server's 6 h, and the
    timeout ended it at hour 6 with a summary that could pass for the day's. Its limit is its seconds and 10 minutes
    over; `--timeout` still wins; a plain doctor, or seconds past a week, keep the server's default."""
    from snipetech import cli

    speed = ["doctor", "--trigger-latency", "86400", "--min-sol", "1"]
    assert cli._job_limit(speed, None) == 86400 + 600
    assert cli._job_limit(["--profile", *speed], None) == 86400 + 600
    assert cli._job_limit(speed, 120.0) == 120 * 60
    for argv in (["doctor"], ["doctor", "--trigger-latency", "1e12"], ["doctor", "--trigger-latency", "nan"]):
        assert cli._job_limit(argv, None) is None, argv
