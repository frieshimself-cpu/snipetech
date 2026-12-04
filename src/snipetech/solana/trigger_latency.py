"""The speed test's logger (own fast bot, step 1; docs/own-buyer.md, "The speed test"): when each trigger reached this
machine, against the slot it landed in.

A trigger is a buy on a pump.fun bonding curve of `min_sol` or more, or a social fee claim. The scalper study
(docs/research/2026-12-04-run-8-what-else-pays.md) found the money in the place right behind a big buy inside the
buy's own block; a bot of our own can only take that place if the buy reaches it while that block is still being made.
This logger says how often that is so, before any server time or SOL goes into the bot.

For every trigger it writes one line: how many ms after its slot's first shred it came (`ms_after_first_shred`), how
many ms its block still had when it came (`ms_left`: to the earlier of the next slot's first shred and its own slot's
completion, both as they reached us; negative: too late for its block), its place in the block and the block's size,
and how many landed transactions of the same coin stood behind it in that block, from how many fee payers other than
its own (`behind`, `behind_signers`: someone did land there). The first ten of those (`first_behind`) come with how
far behind they stood, their fee payer, what they paid for the place (`bid`: priority fee, tips and the services they
went to, other payments, compute price and limit, durable nonce, SOL spent) and whether that is the trigger's own fee
setup (`same_setup`, study FB3's test of one operator: a leader's second wallet, a launch bundle); the trigger's own
bid is in its row too. The summary's `front` gives the price and the holders of the place right behind the triggers'
runs, from the first follower without the trigger's setup: the place a bot of our own would race for (`front_any`:
from the first follower of any kind). A trigger on a fork that died is written (`dead`) and never counted. The
summary's verdict is the speed test's stop rule: go when at least half the triggers came with more than `margin_ms`
left (the time to decide and send, and the trips between the leader and us: docs/own-buyer.md), stop when fewer did,
each only when the 95 % interval of that share lies on its side of a half and the timed triggers come from at least
`MIN_SLOTS` blocks (else not sure yet).

What it cannot say: whether a buy sent at that moment would have landed (step 3 of the test, live), nor the place a
bid buys. Every update is stamped on this machine's clock as it is read, so a backlog here stamps the end of a block
late and stretches the time left: the logger decodes only what may be a trigger (`worth_decoding`), builds its
minute's summary on a thread (`run`), and the summary gives the spread of the slot steps' delay against the stream's
own stamp (`feed_lag_ms`) to show how far to trust it.
"""

from __future__ import annotations

import asyncio
import copy
import json
import math
import os
import time
from collections import Counter
from collections.abc import AsyncIterator, Callable, Iterable
from pathlib import Path
from typing import Any

from ..claims.landing_check import CLAIM_AUTHORITY, read_claim
from ..models import CURVE
from . import laserstream as LS
from .base58 import b58decode, b58encode
from .normalize import normalize
from .programs import PUMP_PROGRAM
from .tips import BASE_FEE_PER_SIGNATURE, RELAY_TIP_ACCOUNTS, SYSTEM
from .tx import extract_from_transaction

LAMPORTS = 1_000_000_000
# geyser.proto SlotStatus (laserstream.SLOT_STEPS names them)
CONFIRMED, FINALIZED, FIRST_SHRED, COMPLETED = 1, 2, 3, 4
KEEP_SLOTS = 400  # about 86 s of slots: what is older is dropped, a trigger still open there written unresolved
PRUNE_EVERY = 100  # slots
NEXT_SLOT_SEARCH = 64  # how far a skipped stretch may run before "the next slot's first shred" is not known
LEFT_OVER_MS = (0, 50, 100, 200)  # the shares of triggers that came with more than this many ms left
SUMMARY_EVERY_SECS = 60.0
NO_FIRST_SHRED_SECS = 300.0  # a run that has seen no first shred by then stops: no trigger could be timed
NO_FIRST_SHRED = (f"no first shred came in {NO_FIRST_SHRED_SECS:.0f} s: the feed sends no steps inside a slot "
                  "(interslot updates) or nothing at all, so no trigger can be timed")  # fmt: skip
Z95 = 1.96  # the verdict goes either way only when the 95 % interval of the share lies on that side of a half
MIN_SLOTS = 30  # ... and only with timed triggers from this many blocks: triggers in one block share its end

COMPUTE_BUDGET = "ComputeBudget111111111111111111111111111111"
# each buy names this many of the first landed transactions of its coin behind it, with their bids: enough to reach
# past a leader's own run (its companions, a launch bundle) to the first outside follower, the one that prices the place
FIRST_BEHIND = 10
KEEP_BIDS = FIRST_BEHIND + 3  # bids read for the first followers to reach us (the stream's order is nearly the block's)
FRONT_GAPS = (0, 2, 10)  # the summary's shares of buys whose first follower stood within this many transactions
SAME_SETUP_WITHIN = 0.02  # FB3's test of one operator: a priority fee and a compute price each within 2 % of the other

_CLAIM_AUTHORITY_KEY = b58decode(CLAIM_AUTHORITY)
_COMPUTE_BUDGET_KEY, _SYSTEM_KEY = b58decode(COMPUTE_BUDGET), b58decode(SYSTEM)
_TIP_KEYS = {b58decode(a): name for a, name in RELAY_TIP_ACCOUNTS.items()}
_TRANSFER = (2).to_bytes(4, "little")
_ADVANCE_NONCE = (4).to_bytes(4, "little")  # System instruction 4: the first instruction of a durable-nonce transaction
NO_BID: dict[str, Any] = dict.fromkeys(("priority", "tip", "tip_to", "cu_price", "cu_limit", "paid_other", "nonce",
                                        "sol"))  # fmt: skip

Decode = Callable[[Any, int], list[dict[str, Any]]]
Subscribe = Callable[[Any], AsyncIterator[tuple[Any, float]]]


def trigger_latency_request(name: str = "speed"):
    """What the logger reads: pump.fun's curve program and the claim authority, which co-signs every social fee claim
    (the fee program would bring every PumpSwap trade as well: a load that holds no trigger and stamps the rest late),
    at processed (a transaction comes while its block is being made), landed transactions only (a failed buy is no
    trigger, and the places behind a trigger are the landed ones), every status of every slot with the steps inside
    it (first shred, completed), and each block's summary (its size). Never the tape's own subscription: that stays at
    confirmed."""
    req = LS.subscribe_request([PUMP_PROGRAM, CLAIM_AUTHORITY], "processed", failed=False, slots=True, name=name,
                               metas=True)  # fmt: skip
    req.slots[name].filter_by_commitment = False
    req.slots[name].interslot_updates = True
    return req


def worth_decoding(info, min_lamports: int) -> bool:
    """Whether a transaction (the stream's SubscribeUpdateTransactionInfo) may hold a trigger, from a look that costs
    a few microseconds: an account's balance moved by 98 % of `min_lamports` or more (a curve buy of that size takes at
    least it from the buyer and puts 98.8 % of it in the curve), or it names the claim authority (a co-signer of every
    claim, so always among the transaction's own keys)."""
    floor = 0.98 * min_lamports
    meta = info.meta
    if any(abs(a - b) >= floor for a, b in zip(meta.pre_balances, meta.post_balances)):
        return True
    return _CLAIM_AUTHORITY_KEY in info.transaction.message.account_keys


def _token_balance(b) -> dict[str, Any]:
    return {"accountIndex": b.account_index, "mint": b.mint, "owner": b.owner, "programId": b.program_id,
            "uiTokenAmount": {"amount": b.ui_token_amount.amount, "decimals": b.ui_token_amount.decimals}}  # fmt: skip


def stream_json(info, slot: int) -> dict[str, Any]:
    """The stream's transaction in `getTransaction`'s shape (`laserstream.to_rpc_json`, instruction data as bytes)
    with its lamport and token balances, which a claim's SOL is read from."""
    tx = LS.to_rpc_json(info, slot, None, raw=True)
    meta = info.meta
    tx["meta"].update(preBalances=list(meta.pre_balances), postBalances=list(meta.post_balances),
                      preTokenBalances=[_token_balance(b) for b in meta.pre_token_balances],
                      postTokenBalances=[_token_balance(b) for b in meta.post_token_balances])  # fmt: skip
    return tx


def decode_triggers(tx: dict[str, Any], min_sol: float) -> list[dict[str, Any]]:
    """The triggers in one landed transaction (`getTransaction`'s shape): each curve buy of `min_sol` or more, the
    SOL the buyer paid with fees (`kind` "buy", `user` the buyer, `mint`), and a social fee claim of any size
    (`kind` "claim", `user` the account that took it, `pda` the social fee address, `sol` what it took, None when it
    was another token)."""
    found: list[dict[str, Any]] = []
    c = read_claim(tx)
    if c is not None:
        found.append({"kind": "claim", "sig": c["sig"], "user": c["recipient"], "pda": c["pda"], "sol": c["claim_sol"]})
    ev = extract_from_transaction(tx)
    if ev.failed or not ev.events:
        return found
    for t in normalize(ev, 0).trades:
        sol = (t.quote + t.fee) / LAMPORTS
        if t.venue == CURVE and t.is_buy and sol >= min_sol:
            found.append({"kind": "buy", "sig": t.sig, "user": t.user, "mint": t.mint, "sol": sol})
    return found


def _paid_other(info) -> list[list[Any]] | None:
    """A transaction's payments to accounts no listed landing service owns, [destination, lamports] in instruction
    order: the tape's own reading (`tx.TxEvents.pays`: a signer's transfer to an account that is no signer, no listed
    tip account and none of the trade's own, at any depth). A tip to a service the list does not know and a trading
    platform's share both stand here; the addresses tell them apart afterwards. None when it could not be read."""
    try:
        ev = extract_from_transaction(LS.to_rpc_json(info, 0, None, raw=True), b58encode(info.signature))
    except Exception:  # noqa: BLE001 - a transaction the reader fails on never ends a day's run: not known
        return None
    return [[address, lamports] for address, lamports in ev.pays]


def bid(info) -> dict[str, Any]:
    """What a landed transaction (the stream's SubscribeUpdateTransactionInfo) paid for its place, in lamports:
    - `priority`: its fee above the base fee of every signature;
    - `tip` and `tip_to`: what it sent to known landing services' tip accounts (`tips.RELAY_TIP_ACCOUNTS`), from its
      own instructions or from inside a program's (a trading bot's router pays from there), and those services;
    - `cu_price` (micro-lamports a unit) and `cu_limit`: from its compute budget instructions or, in version 1, from
      the message's own fields (txmeta's rule: the price is the whole priority fee over the limit); None: none set;
    - `paid_other`: its payments to accounts no listed service owns (`_paid_other`), None when not read;
    - `nonce`: it advances a durable nonce, which lets one signed buy go down several services while one lands;
    - `sol`: what its fee payer spent besides the fee, the tips and the other payments (a buy's SOL with any rent,
      roughly; below zero, SOL it took in: a sale's); None when that cannot be told.
    A transaction's tip in a bundle's separate tip transaction is not its own, and that one never reaches this logger
    (it names neither pump.fun nor the claim authority). Read only for the triggers and the few transactions right
    behind them, tens of microseconds each."""
    msg, meta = info.transaction.message, info.meta
    keys = LS.account_keys(info)
    cu_price = cu_limit = None
    for ix in msg.instructions:
        if keys[ix.program_id_index] == _COMPUTE_BUDGET_KEY:
            data = ix.data
            if data[:1] == b"\x02" and len(data) >= 5:
                cu_limit = int.from_bytes(data[1:5], "little")
            elif data[:1] == b"\x03" and len(data) >= 9:
                cu_price = int.from_bytes(data[1:9], "little")
    config = msg.config if msg.HasField("config") else None
    if config is not None and config.HasField("compute_unit_limit"):
        cu_limit = config.compute_unit_limit
        if config.HasField("priority_fee") and cu_limit > 0:
            cu_price = config.priority_fee * 1_000_000 // cu_limit
    tip, tip_to = 0, []
    for ix in (*msg.instructions, *(i for group in meta.inner_instructions for i in group.instructions)):
        data = ix.data
        if (keys[ix.program_id_index] == _SYSTEM_KEY and len(ix.accounts) >= 2 and len(data) >= 12
                and data[:4] == _TRANSFER):  # fmt: skip
            service = _TIP_KEYS.get(keys[ix.accounts[1]])
            if service is not None:
                tip += int.from_bytes(data[4:12], "little")
                if service not in tip_to:
                    tip_to.append(service)
    first = msg.instructions[0] if msg.instructions else None
    nonce = first is not None and keys[first.program_id_index] == _SYSTEM_KEY and first.data[:4] == _ADVANCE_NONCE
    paid_other = _paid_other(info)
    signatures = len(info.transaction.signatures) or msg.header.num_required_signatures or 1
    fee = int(meta.fee)
    sol = None
    if meta.pre_balances and meta.post_balances and paid_other is not None:
        spent = meta.pre_balances[0] - meta.post_balances[0] - fee - tip - sum(n for _, n in paid_other)
        sol = spent / LAMPORTS
    return {"priority": fee - BASE_FEE_PER_SIGNATURE * signatures, "tip": tip, "tip_to": sorted(tip_to),
            "cu_price": cu_price, "cu_limit": cu_limit, "paid_other": paid_other, "nonce": nonce,
            "sol": sol}  # fmt: skip


def same_setup(a: dict[str, Any], b: dict[str, Any]) -> bool | None:
    """Whether bid `a` has bid `b`'s fee setup: study FB3's test of one operator (or one bot product), which found 6
    of 40 winners of the place behind a big buy with the buy's own setup even after its run was cut out. The same tip
    services, and a priority fee and a compute price each within `SAME_SETUP_WITHIN` of the other's (or neither sets
    a compute price); what the tips came to is no part of it. None when either bid is not known, or when `b` paid
    nothing for its place (no priority fee, no tip): a setup of nothing names nobody."""
    pa, pb = a.get("priority"), b.get("priority")
    if pa is None or pb is None or (pb <= 0 and not b.get("tip")):
        return None
    if set(a["tip_to"]) != set(b["tip_to"]) or abs(pa - pb) > SAME_SETUP_WITHIN * max(pa, pb, 1):
        return False
    ca, cb = a["cu_price"], b["cu_price"]
    if ca is None or cb is None:
        return ca is None and cb is None
    return abs(ca - cb) <= SAME_SETUP_WITHIN * max(ca, cb, 1)


def _ms(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else round((a - b) * 1000, 1)


def _time_left(slot: int, next_shred_slot: int | None, to_next: float | None, to_done: float | None) -> float | None:
    """The time left in a trigger's block when it reached us: the earlier of the next slot's first shred and its own
    slot's completion. The first shred of a later slot bounds nothing: it comes a slot or more late when the next slot
    was skipped or its first shred lost in a dropped stream. None when neither is known."""
    bounds = [v for v in (to_done, to_next if next_shred_slot == slot + 1 else None) if v is not None]
    return min(bounds) if bounds else None


def _wilson(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    """The interval of a share of k in n (Wilson's score interval; z 1.96: 95 %)."""
    p, zz = k / n, z * z
    centre, half = p + zz / (2 * n), z * math.sqrt(p * (1 - p) / n + zz / (4 * n * n))
    return (centre - half) / (1 + zz / n), (centre + half) / (1 + zz / n)


def _spread_counts(counts: Counter) -> dict[str, float] | None:
    """`laserstream._spread` for values kept as counts of whole numbers (a day's slot steps would be a long list)."""
    n = sum(counts.values())
    if not n:
        return None
    items = sorted(counts.items())

    def rank(p: float) -> float:
        k = max(0, math.ceil(p / 100 * n) - 1)
        for value, count in items:
            if k < count:
                return float(value)
            k -= count
        return float(items[-1][0])

    return {"n": n, "p10": rank(10), "p50": rank(50), "p90": rank(90), "max": float(items[-1][0])}


def _behind(txs: Iterable[tuple[int, bytes, tuple[bytes, ...]]], index: int, mint: bytes,
            own: set[bytes]) -> tuple[int, int]:  # fmt: skip
    """The landed transactions after `index` in the block that name `mint` and whose fee payer is none of `own` (the
    trigger's buyer and payer: its own next transaction is no follower), and their distinct fee payers."""
    payers = [p for i, p, keys in txs if i > index and p not in own and mint in keys]
    return len(payers), len(set(payers))


def _first_behind(txs: Iterable[tuple[int, bytes, tuple[bytes, ...]]], index: int, mint: bytes, own: set[bytes],
                  bids: dict[int, dict[str, Any]], trigger_bid: dict[str, Any]) -> list[dict[str, Any]]:  # fmt: skip
    """The first `FIRST_BEHIND` followers `_behind` counts, in block order: each one's index, `gap` (transactions of
    any kind between the trigger and it: 0, right behind), fee payer, bid (`bid`; all None when it reached us before
    the trigger, so that its bid was not read) and whether that bid has the trigger's own setup (`same_setup`)."""
    later = sorted((i, p) for i, p, keys in txs if i > index and p not in own and mint in keys)[:FIRST_BEHIND]
    named = []
    for i, p in later:
        b = bids.get(i, NO_BID)
        named.append({"index": i, "gap": i - index - 1, "payer": b58encode(p), **b,
                      "same_setup": same_setup(b, trigger_bid)})  # fmt: skip
    return named


# where each finished trigger's followers stand in `TriggerProbe.done`: its first one, and its first without its setup
FIRST_ANY, FIRST_OUTSIDE = 8, 9


def _front(done: list[tuple], at: int) -> dict[str, Any] | None:
    """The price and the holders of the place right behind these buys, from each one's follower at `at` in the done
    rows (`FIRST_OUTSIDE` or `FIRST_ANY`): how many had one; the shares whose follower stood within `FRONT_GAPS`
    transactions; the spread of its priority fee (lamports, the bids that were read); the spread of its tip over those
    whose tip went to a listed service (`first_tip_found`: their share; a tip to a service the list does not know is
    no tip of 0) and the services; the share that paid accounts no listed service owns (`first_paid_other`), the
    spread of those sums and the accounts paid most often (an unlisted tip or a platform's share: the addresses say
    which); the share that sent on a durable nonce; and the fee payers that took the place most often."""
    if not done:
        return None
    n, firsts = len(done), [d[at] for d in done if d[at] is not None]
    known = [f for f in firsts if f["priority"] is not None]
    tipped = [f for f in known if f["tip"]]
    read = [f for f in known if f["paid_other"] is not None]
    paying = [f for f in read if f["paid_other"]]
    services = Counter(s for f in tipped for s in f["tip_to"])
    paid_to = Counter(a for f in paying for a in dict.fromkeys(a for a, _ in f["paid_other"]))
    return {
        "n": n, "with_follower": len(firsts) / n,
        "first_gap_le": {str(g): sum(f["gap"] <= g for f in firsts) / n for g in FRONT_GAPS},
        "first_priority": LS._spread([f["priority"] for f in known]),
        "first_tip": LS._spread([f["tip"] for f in tipped]),
        "first_tip_found": len(tipped) / len(known) if known else None,
        "first_tip_to": dict(services.most_common()),
        "first_paid_other": len(paying) / len(read) if read else None,
        "first_paid_other_lamports": LS._spread([sum(x for _, x in f["paid_other"]) for f in paying]),
        "first_paid_other_to": [[a, k] for a, k in paid_to.most_common(10)],
        "first_nonce": sum(1 for f in known if f["nonce"]) / len(known) if known else None,
        "first_payers": [[p, k] for p, k in Counter(f["payer"] for f in firsts).most_common(10)],
    }  # fmt: skip


def _group(done: list[tuple], behind: bool = True) -> dict[str, Any]:
    left = [d[3] for d in done if d[3] is not None]
    return {
        "n": len(done),
        "ms_left": LS._spread(left),
        "ms_after_first_shred": LS._spread([d[4] for d in done if d[4] is not None]),
        "ms_before_completed": LS._spread([d[5] for d in done if d[5] is not None]),
        "left_over_ms": {str(m): (sum(v > m for v in left) / len(left) if left else None) for m in LEFT_OVER_MS},
        "with_behind": (sum(1 for d in done if d[6]) / len(done) if done else None) if behind else None,
        "front": _front(done, FIRST_OUTSIDE) if behind else None,
        "front_any": _front(done, FIRST_ANY) if behind else None,
    }  # fmt: skip


class TriggerProbe:
    """Feed it every update of `trigger_latency_request` with the moment it was read (`at`, seconds on one monotonic
    clock; `wall`, the same moment as unix time, written as is). Each trigger is held until its slot is settled:
    confirmed (or finalized) with the next slot's first shred known, or dead; then it is written through `emit(row)`
    and counted. `wallets`: the leaders the verdict is about (a trigger is `listed` when its buyer or fee payer is
    one); without them every buy counts. `decode(info, slot)`: the triggers in a transaction (tests); by default
    `worth_decoding`, then `decode_triggers`."""

    def __init__(self, min_sol: float = 1.0, wallets: Iterable[str] | None = None,
                 emit: Callable[[dict[str, Any]], None] | None = None, decode: Decode | None = None):  # fmt: skip
        self.min_sol = min_sol
        self.min_lamports = int(min_sol * LAMPORTS)
        self.wallets = set(wallets) if wallets is not None else None
        self.emit = emit
        self.decode = decode if decode is not None else self._decode
        self.first_shred: dict[int, float] = {}
        self.completed: dict[int, float] = {}
        self.executed: dict[int, int] = {}
        self.txs: dict[int, list[tuple[int, bytes, tuple[bytes, ...]]]] = {}  # slot -> (index, fee payer, keys)
        self.sigs: dict[int, set[bytes]] = {}  # slot -> the signatures seen in it (a copy is read once)
        self.lag: Counter = Counter()  # ms between the stream's stamp and ours, for each first shred and completion
        self.open: dict[int, list[dict[str, Any]]] = {}  # slot -> its triggers, not written yet
        self.waiting: set[int] = set()  # confirmed slots still waiting for the next slot's first shred
        # (kind, listed, dead, ms_left, ms_after_first_shred, ms_before_completed, behind, slot, its first follower,
        # its first follower without its own fee setup: `FIRST_ANY`, `FIRST_OUTSIDE`)
        self.done: list[tuple] = []
        self.top = self.pruned = 0
        self.seen_txs = self.decode_errors = self.first_shreds = 0

    def _decode(self, info, slot: int) -> list[dict[str, Any]]:
        if not worth_decoding(info, self.min_lamports):
            return []
        return decode_triggers(stream_json(info, slot), self.min_sol)

    def feed(self, u: Any, at: float, wall: float | None = None) -> None:
        if u.HasField("transaction"):
            self._tx(u, at, wall)
        elif u.HasField("slot"):
            created = u.created_at.ToMicroseconds() / 1e6 if u.HasField("created_at") else None
            self._slot(int(u.slot.slot), int(u.slot.status), at, wall, created)
        elif u.HasField("block_meta"):
            self.executed[int(u.block_meta.slot)] = int(u.block_meta.executed_transaction_count)

    def _tx(self, u: Any, at: float, wall: float | None) -> None:
        info, slot = u.transaction.transaction, int(u.transaction.slot)
        sigs = self.sigs.setdefault(slot, set())
        if info.signature in sigs:  # a copy (a reconnect, a switch between the stream's nodes): read once
            return
        sigs.add(info.signature)
        keys = tuple(LS.account_keys(info))
        index, payer = int(info.index), (keys[0] if keys else b"")
        self.txs.setdefault(slot, []).append((index, payer, keys))
        self.seen_txs += 1
        for row in self.open.get(slot, ()):  # one of the first followers of a buy already here: read what it paid
            mint, bids = row["_mint"], row["_bids"]
            if (mint is not None and index > row["index"] and payer not in row["_own"] and len(bids) < KEEP_BIDS
                    and mint in keys):  # fmt: skip
                bids[index] = bid(info)
        try:
            found = self.decode(info, slot)
        except Exception:  # noqa: BLE001 - one transaction the decoder could not read never ends a day's run
            self.decode_errors += 1
            found = []
        if found:
            sent = u.created_at.ToMicroseconds() / 1e6 if u.HasField("created_at") else None
            payer58 = b58encode(payer) if payer else ""
            own_bid = bid(info)  # what the trigger itself paid: its followers' setups are measured against it
            for t in found:
                user = t.get("user") or ""
                listed = None if self.wallets is None else (user in self.wallets or payer58 in self.wallets)
                own = {payer}
                try:
                    own.add(b58decode(user))
                except ValueError:  # no address: the fee payer alone is the trigger's own
                    pass
                mint = None
                if t["kind"] == "buy" and t.get("mint"):
                    try:
                        mint = b58decode(t["mint"])
                    except ValueError:  # not an address: no coin to look behind
                        pass
                self.open.setdefault(slot, []).append({
                    "kind": t["kind"], "sig": t.get("sig") or b58encode(info.signature), "slot": slot, "index": index,
                    "user": user, "payer": payer58, "mint": t.get("mint"), "pda": t.get("pda"), "sol": t.get("sol"),
                    "bid": own_bid, "listed": listed, "wall": wall, "sent_at": sent, "_at": at, "_own": own,
                    "_mint": mint, "_bids": {},
                })  # fmt: skip
        self._advance(slot)

    def _slot(self, slot: int, status: int, at: float, wall: float | None = None, created: float | None = None) -> None:
        if status in (FIRST_SHRED, COMPLETED) and wall is not None and created is not None:
            self.lag[round((wall - created) * 1000)] += 1
        if status == FIRST_SHRED:
            self.first_shreds += 1
            self.first_shred.setdefault(slot, at)
            for s in sorted(x for x in self.waiting if x < slot):
                self._finish(s, dead=False)
        elif status == COMPLETED:
            self.completed.setdefault(slot, at)
        elif status in (CONFIRMED, FINALIZED):
            if slot in self.open:
                if self._next_shred(slot)[0] is None:
                    self.waiting.add(slot)
                else:
                    self._finish(slot, dead=False)
        elif status == LS.SLOT_DEAD and slot in self.open and slot not in self.waiting:  # once confirmed, it landed
            self._finish(slot, dead=True)
        self._advance(slot)

    def _next_shred(self, slot: int) -> tuple[int | None, float | None]:
        """The next slot that sent a first shred, and when it came (a skipped slot sends none; nor does one whose first
        shred a dropped stream lost)."""
        for s in range(slot + 1, slot + NEXT_SLOT_SEARCH):
            t = self.first_shred.get(s)
            if t is not None:
                return s, t
        return None, None

    def _finish(self, slot: int, dead: bool | None) -> None:
        """Write and count `slot`'s triggers: `dead` True (a fork that died), False (landed), None (never settled
        while the logger listened)."""
        self.waiting.discard(slot)
        rows = self.open.pop(slot, [])
        (nxt_slot, nxt), first = self._next_shred(slot), self.first_shred.get(slot)
        complete, block, txs = self.completed.get(slot), self.executed.get(slot), self.txs.get(slot, [])
        for row in sorted(rows, key=lambda r: r["index"]):
            at, own, mint, bids = row.pop("_at"), row.pop("_own"), row.pop("_mint"), row.pop("_bids")
            to_next, to_done = _ms(nxt, at), _ms(complete, at)
            row["ms_after_first_shred"] = _ms(at, first)
            row["ms_left"] = _time_left(slot, nxt_slot, to_next, to_done)
            row["ms_to_next_shred"], row["next_shred_slot"], row["ms_before_completed"] = to_next, nxt_slot, to_done
            row["block_txs"] = block
            if mint is not None:
                row["behind"], row["behind_signers"] = _behind(txs, row["index"], mint, own)
                row["first_behind"] = _first_behind(txs, row["index"], mint, own, bids, row["bid"])
            else:
                row["behind"] = row["behind_signers"] = row["first_behind"] = None
            row["dead"] = dead
            named = row["first_behind"] or []
            first_any = named[0] if named else None
            # the first one that is not the trigger's own setup; one whose bid was not read is taken for an outsider
            first_outside = next((f for f in named if f["same_setup"] is not True), None)
            self.done.append((row["kind"], row["listed"], dead, row["ms_left"], row["ms_after_first_shred"],
                              row["ms_before_completed"], row["behind"], slot, first_any, first_outside))  # fmt: skip
            if self.emit is not None:
                self.emit(row)

    def _advance(self, slot: int) -> None:
        if slot <= self.top:
            return
        self.top = slot
        if slot - self.pruned < PRUNE_EVERY:
            return
        self.pruned, cut = slot, slot - KEEP_SLOTS
        for s in sorted(s for s in self.open if s < cut):  # a confirmed slot landed; any other never settled
            self._finish(s, dead=False if s in self.waiting else None)
        for table in (self.first_shred, self.completed, self.executed, self.txs, self.sigs):
            for s in [s for s in table if s < cut]:
                del table[s]

    def flush(self) -> None:
        """At the end of a run: a confirmed slot still waiting for the next first shred is written as landed (its
        time left not known), every other open slot as unresolved."""
        for s in sorted(self.open):
            self._finish(s, dead=False if s in self.waiting else None)

    def snapshot(self) -> TriggerProbe:
        """A copy of what `summary` reads (the finished triggers, the feed's lag, the counts), for a summary built on
        another thread while `feed` goes on (`run`)."""
        snap = copy.copy(self)
        snap.done, snap.lag = list(self.done), Counter(self.lag)
        return snap

    def summary(self, margin_ms: float = 50.0) -> dict[str, Any]:
        landed = [d for d in self.done if d[2] is False]
        buys = [d for d in landed if d[0] == "buy"]
        listed = [d for d in buys if d[1]]
        basis, rows = ("listed_buys", listed) if self.wallets is not None else ("buys", buys)
        timed = [d[3] for d in rows if d[3] is not None]
        slots = len({d[7] for d in rows if d[3] is not None})
        share = low = high = go = None
        if timed:
            k = sum(v > margin_ms for v in timed)
            share, (low, high) = k / len(timed), _wilson(k, len(timed))
            if slots >= MIN_SLOTS:  # else not sure yet: too few blocks, too few triggers, or too near half
                go = True if low >= 0.5 else False if high < 0.5 else None
        return {
            "triggers": len(self.done), "dead_triggers": sum(d[2] is True for d in self.done),
            "unresolved": sum(d[2] is None for d in self.done), "txs": self.seen_txs,
            "first_shreds": self.first_shreds, "decode_errors": self.decode_errors,
            "feed_lag_ms": _spread_counts(self.lag), "buys": _group(buys),
            "listed_buys": _group(listed) if self.wallets is not None else None,
            "claims": _group([d for d in landed if d[0] == "claim"], behind=False),
            "verdict": {"basis": basis, "margin_ms": margin_ms, "n": len(timed), "slots": slots, "share_in_time": share,
                        "share_low": None if low is None else round(low, 3),
                        "share_high": None if high is None else round(high, 3), "go": go},
        }  # fmt: skip


def grpc_subscribe(endpoint: str = LS.DEFAULT_ENDPOINT, token: str | None = None) -> Subscribe:
    """The real stream: `subscribe(request)` gives each update with the moment it was read (time.monotonic())."""
    token = token if token is not None else os.environ.get("HELIUS_API_KEY", "")

    def subscribe(request) -> AsyncIterator[tuple[Any, float]]:
        async def updates() -> AsyncIterator[tuple[Any, float]]:
            import grpc

            from .ys import geyser_pb2, geyser_pb2_grpc

            async def requests() -> AsyncIterator[Any]:
                yield request
                n = 0
                while True:  # client pings keep load balancers from closing an idle-looking stream
                    await asyncio.sleep(LS.PING_SECS)
                    n += 1
                    yield geyser_pb2.SubscribeRequest(ping=geyser_pb2.SubscribeRequestPing(id=n))

            opts = [("grpc.max_receive_message_length", 64 << 20), ("grpc.keepalive_time_ms", 20000),
                    ("grpc.keepalive_timeout_ms", 10000)]  # fmt: skip
            async with grpc.aio.secure_channel(endpoint, grpc.ssl_channel_credentials(), options=opts) as ch:
                async for u in geyser_pb2_grpc.GeyserStub(ch).Subscribe(requests(), metadata=[("x-token", token)]):
                    yield u, time.monotonic()

        return updates()

    return subscribe


def _write_json(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(path)


def _write_summary(path: Path, probe: TriggerProbe, margin_ms: float, extra: dict[str, Any]) -> None:
    """A minute's summary, built from a snapshot and written, on a thread (`run`)."""
    _write_json(path, probe.summary(margin_ms) | extra)


async def run(secs: float, rows_path: Path | str, min_sol: float = 1.0, wallets: Iterable[str] | None = None,
              margin_ms: float = 50.0, *, endpoint: str = LS.DEFAULT_ENDPOINT, token: str | None = None,
              subscribe: Subscribe | None = None, decode: Decode | None = None, retry_secs: float = 2.0,
              clock: Callable[[], float] = time.monotonic, wall: Callable[[], float] = time.time) -> dict[str, Any]:  # fmt: skip
    """Listen for `secs` seconds and write every trigger as a line of `rows_path` (JSON), the summary to
    `<rows_path>.summary.json` every minute, at every drop and at the end. A minute's summary is built and written on a
    thread from a snapshot taken here: from a whole day's triggers it takes a large part of a second, which the stream
    must not wait (the updates read meanwhile would be stamped late); one that fails is an error of the run, never a
    drop; the summary at a drop and at the end is written after any minute's still being built. Returns the summary,
    with the stream's tries to open it again (`reconnects`) and the last `errors`, the seconds asked and run
    (`secs_asked`, `secs`), the seconds of those the stream was down (`secs_down`: from the start and from each drop to
    the next update a stream delivered, or to the end) and `done`, true only in the summary of a run that reached its
    end (a run its job limit cut short leaves one that says false; a day with hours down says done, and `secs_down`
    says how many). A dropped stream is opened again after `retry_secs`. A run that has seen no first shred after
    `NO_FIRST_SHRED_SECS` stops with an error that says so: no trigger could be timed. `subscribe(request)` gives each
    update with the moment it was read on `clock`'s time (the real stream: `grpc_subscribe`)."""
    rows_path = Path(rows_path)
    rows_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path = rows_path.with_name(rows_path.name + ".summary.json")
    subscribe = subscribe if subscribe is not None else grpc_subscribe(endpoint, token)
    origin, wall0 = clock(), wall()
    drops: dict[str, Any] = {"reconnects": 0, "errors": []}
    elapsed = down = 0.0
    down_since: float | None = 0.0  # down from the start until a stream delivers its first update
    writing: asyncio.Future | None = None  # a minute's summary being built and written on a thread

    def parts(done: bool = False) -> dict[str, Any]:
        """The run's own figures next to the probe's summary, as they stand now (copied: a minute's summary is built on
        a thread while the run goes on)."""
        gap = 0.0 if down_since is None else max(0.0, elapsed - down_since)
        return {"reconnects": drops["reconnects"], "errors": list(drops["errors"]), "secs": round(elapsed, 1),
                "secs_down": round(down + gap, 1), "secs_asked": secs, "done": done, "min_sol": min_sol,
                "rows": str(rows_path)}  # fmt: skip

    def settled() -> bool:
        """Whether no minute's summary is still being written; one that failed goes into the run's errors."""
        nonlocal writing
        if writing is not None and writing.done():
            failed = None if writing.cancelled() else writing.exception()
            if failed is not None:
                drops["errors"] = (drops["errors"] + [f"summary not written: {failed}"[:300]])[-20:]
            writing = None
        return writing is None

    async def write_now(done: bool = False) -> dict[str, Any]:
        """The summary as it stands, written after any minute's still being built: what a reader finds is this one."""
        if writing is not None:
            await asyncio.wait([writing])
        settled()
        out = probe.summary(margin_ms) | parts(done)
        _write_json(summary_path, out)
        return out

    with rows_path.open("a") as fh:  # noqa: ASYNC230 - one append-only file, a line a trigger

        def emit(row: dict[str, Any]) -> None:
            fh.write(json.dumps(row) + "\n")
            fh.flush()

        probe = TriggerProbe(min_sol, wallets, emit, decode)
        next_summary, stop = SUMMARY_EVERY_SECS, False
        while not stop:
            try:
                async for u, at in subscribe(trigger_latency_request()):
                    elapsed = at - origin
                    if down_since is not None:  # a stream delivers again: the time since the drop was not listened
                        down, down_since = down + max(0.0, elapsed - down_since), None
                    probe.feed(u, elapsed, wall0 + elapsed)
                    if elapsed >= secs:
                        stop = True
                        break
                    if elapsed >= next_summary and settled():
                        writing = asyncio.ensure_future(asyncio.to_thread(
                            _write_summary, summary_path, probe.snapshot(), margin_ms, parts()))  # fmt: skip
                        next_summary = elapsed + SUMMARY_EVERY_SECS
                    if not probe.first_shreds and elapsed >= NO_FIRST_SHRED_SECS:
                        drops["errors"].append(NO_FIRST_SHRED)
                        stop = True
                        break
                else:
                    drops["errors"].append("the stream ended")
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - a dropped stream is opened again
                drops["errors"].append(str(exc)[:300])
            drops["errors"] = drops["errors"][-20:]
            if stop:
                break
            now = clock() - origin
            elapsed = max(elapsed, now)
            if down_since is None:
                down_since = elapsed
            if now >= secs:
                break
            if not probe.first_shreds and now >= NO_FIRST_SHRED_SECS:  # no update at all, or none with a first shred
                drops["errors"] = (drops["errors"] + [NO_FIRST_SHRED])[-20:]
                break
            await write_now()  # what a reader finds while the stream is down
            drops["reconnects"] += 1
            await asyncio.sleep(retry_secs)
        probe.flush()
    return await write_now(done=elapsed >= secs)
