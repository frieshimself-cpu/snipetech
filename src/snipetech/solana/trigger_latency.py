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
its own (`behind`, `behind_signers`: someone did land there). The first three of those (`first_behind`) come with how
far behind they stood, their fee payer and what they paid for the place (`bid`: priority fee, tip and the service it
went to, compute price and limit, SOL spent), and the summary's `front` gives the price and the holders of the place
right behind the triggers: the place a bot of our own would race for. A trigger on a fork that died is written
(`dead`) and never counted. The summary's verdict is the speed test's stop rule: go when at least half the triggers
came with more than `margin_ms` left (the time to decide and send, and the trips between the leader and us:
docs/own-buyer.md), stop when fewer did, each only when the 95 % interval of that share lies on its side of a half and
the timed triggers come from at least `MIN_SLOTS` blocks (else not sure yet).

What it cannot say: whether a buy sent at that moment would have landed (step 3 of the test, live), nor the place a
bid buys. Every update is stamped on this machine's clock as it is read, so a backlog here stamps the end of a block
late and stretches the time left: the logger decodes only what may be a trigger (`worth_decoding`), and the summary
gives the spread of the slot steps' delay against the stream's own stamp (`feed_lag_ms`) to show how far to trust it.
"""

from __future__ import annotations

import asyncio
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
FIRST_BEHIND = 3  # each buy names this many of the first landed transactions of its coin behind it, with their bids
KEEP_BIDS = FIRST_BEHIND + 3  # bids read for the first followers to reach us (the stream's order is nearly the block's)
FRONT_GAPS = (0, 2, 10)  # the summary's shares of buys whose first follower stood within this many transactions

_CLAIM_AUTHORITY_KEY = b58decode(CLAIM_AUTHORITY)
_COMPUTE_BUDGET_KEY, _SYSTEM_KEY = b58decode(COMPUTE_BUDGET), b58decode(SYSTEM)
_TIP_KEYS = {b58decode(a): name for a, name in RELAY_TIP_ACCOUNTS.items()}
_TRANSFER = (2).to_bytes(4, "little")
NO_BID: dict[str, Any] = dict.fromkeys(("priority", "tip", "tip_to", "cu_price", "cu_limit", "sol"))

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


def bid(info) -> dict[str, Any]:
    """What a landed transaction (the stream's SubscribeUpdateTransactionInfo) paid for its place: `priority`, its fee
    above the base fee of every signature (lamports); `tip`, what it sent to known landing services' tip accounts
    (lamports, `tips.RELAY_TIP_ACCOUNTS`) and `tip_to`, those services by name; `cu_price` (micro-lamports a unit) and
    `cu_limit` from its compute budget instructions (None when it sets none); `sol`, what its fee payer spent besides
    the fee and the tips (a buy's SOL with its fees and any rent, roughly; below zero, SOL it took in: a sale's). Read
    only for the few transactions right behind a trigger, so its cost does not count."""
    msg, meta = info.transaction.message, info.meta
    keys = LS.account_keys(info)
    tip, tip_to = 0, []
    cu_price = cu_limit = None
    for ix in msg.instructions:
        program, data = keys[ix.program_id_index], ix.data
        if program == _COMPUTE_BUDGET_KEY:
            if data[:1] == b"\x02" and len(data) >= 5:
                cu_limit = int.from_bytes(data[1:5], "little")
            elif data[:1] == b"\x03" and len(data) >= 9:
                cu_price = int.from_bytes(data[1:9], "little")
        elif program == _SYSTEM_KEY and len(ix.accounts) >= 2 and data[:4] == _TRANSFER and len(data) >= 12:
            service = _TIP_KEYS.get(keys[ix.accounts[1]])
            if service is not None:
                tip += int.from_bytes(data[4:12], "little")
                if service not in tip_to:
                    tip_to.append(service)
    signatures = len(info.transaction.signatures) or msg.header.num_required_signatures or 1
    fee = int(meta.fee)
    sol = None
    if meta.pre_balances and meta.post_balances:
        sol = (meta.pre_balances[0] - meta.post_balances[0] - fee - tip) / LAMPORTS
    return {"priority": fee - BASE_FEE_PER_SIGNATURE * signatures, "tip": tip, "tip_to": sorted(tip_to),
            "cu_price": cu_price, "cu_limit": cu_limit, "sol": sol}  # fmt: skip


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
                  bids: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:  # fmt: skip
    """The first `FIRST_BEHIND` followers `_behind` counts, in block order: each one's index, `gap` (transactions of
    any kind between the trigger and it: 0, right behind), fee payer and bid (`bid`; all None when it reached us before
    the trigger, so that its bid was not read)."""
    later = sorted((i, p) for i, p, keys in txs if i > index and p not in own and mint in keys)[:FIRST_BEHIND]
    return [{"index": i, "gap": i - index - 1, "payer": b58encode(p), **bids.get(i, NO_BID)} for i, p in later]


def _front(done: list[tuple]) -> dict[str, Any] | None:
    """The price and the holders of the place right behind these buys, from each one's first follower: how many had
    one, the shares whose first follower stood within `FRONT_GAPS` transactions, the spread of its priority fee and of
    its tip (lamports; the bids that were read), the services it tipped and the fee payers that took it most often."""
    if not done:
        return None
    n, firsts = len(done), [d[8] for d in done if d[8] is not None]
    known = [f for f in firsts if f["priority"] is not None]
    services = Counter(s for f in known for s in f["tip_to"])
    return {
        "n": n, "with_follower": len(firsts) / n,
        "first_gap_le": {str(g): sum(f["gap"] <= g for f in firsts) / n for g in FRONT_GAPS},
        "first_priority": LS._spread([f["priority"] for f in known]), "first_tip": LS._spread([f["tip"] for f in known]),
        "first_tip_to": dict(services.most_common()),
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
        "front": _front(done) if behind else None,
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
        # (kind, listed, dead, ms_left, ms_after_first_shred, ms_before_completed, behind, slot)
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
                    "listed": listed, "wall": wall, "sent_at": sent, "_at": at, "_own": own, "_mint": mint, "_bids": {},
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
                row["first_behind"] = _first_behind(txs, row["index"], mint, own, bids)
            else:
                row["behind"] = row["behind_signers"] = row["first_behind"] = None
            row["dead"] = dead
            first_follower = row["first_behind"][0] if row["first_behind"] else None
            self.done.append((row["kind"], row["listed"], dead, row["ms_left"], row["ms_after_first_shred"],
                              row["ms_before_completed"], row["behind"], slot, first_follower))  # fmt: skip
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


async def run(secs: float, rows_path: Path | str, min_sol: float = 1.0, wallets: Iterable[str] | None = None,
              margin_ms: float = 50.0, *, endpoint: str = LS.DEFAULT_ENDPOINT, token: str | None = None,
              subscribe: Subscribe | None = None, decode: Decode | None = None, retry_secs: float = 2.0,
              clock: Callable[[], float] = time.monotonic, wall: Callable[[], float] = time.time) -> dict[str, Any]:  # fmt: skip
    """Listen for `secs` seconds and write every trigger as a line of `rows_path` (JSON), the summary to
    `<rows_path>.summary.json` every minute, at every drop and at the end; returns the summary, with the stream's
    tries to open it again (`reconnects`) and the last `errors`, the seconds asked and run (`secs_asked`, `secs`), the
    seconds of those the stream was down (`secs_down`: from the start and from each drop to the next update a stream
    delivered, or to the end) and `done`, true only in the summary of a run that reached its end (a run its job limit
    cut short leaves one that says false; a day with hours down says done, and `secs_down` says how many). A
    dropped stream is opened again after `retry_secs`. A run that has seen no first shred after `NO_FIRST_SHRED_SECS`
    stops with an error that says so: no trigger could be timed. `subscribe(request)` gives each update with the moment
    it was read on `clock`'s time (the real stream: `grpc_subscribe`)."""
    rows_path = Path(rows_path)
    rows_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path = rows_path.with_name(rows_path.name + ".summary.json")
    subscribe = subscribe if subscribe is not None else grpc_subscribe(endpoint, token)
    origin, wall0 = clock(), wall()
    drops: dict[str, Any] = {"reconnects": 0, "errors": []}
    elapsed = down = 0.0
    down_since: float | None = 0.0  # down from the start until a stream delivers its first update

    def summary(done: bool = False) -> dict[str, Any]:
        gap = 0.0 if down_since is None else max(0.0, elapsed - down_since)
        return probe.summary(margin_ms) | drops | {"secs": round(elapsed, 1), "secs_down": round(down + gap, 1),
                                                   "secs_asked": secs, "done": done, "min_sol": min_sol,
                                                   "rows": str(rows_path)}  # fmt: skip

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
                    if elapsed >= next_summary:
                        _write_json(summary_path, summary())
                        next_summary = elapsed + SUMMARY_EVERY_SECS
                    if elapsed >= secs:
                        stop = True
                        break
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
            _write_json(summary_path, summary())  # what a reader finds while the stream is down
            drops["reconnects"] += 1
            await asyncio.sleep(retry_secs)
        probe.flush()
    out = summary(done=elapsed >= secs)
    _write_json(summary_path, out)
    return out
