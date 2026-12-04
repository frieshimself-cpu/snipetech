"""The speed test's logger (own fast bot, step 1; docs/own-buyer.md, "The speed test"): when each trigger reached this
machine, against the slot it landed in.

A trigger is a buy on a pump.fun bonding curve of `min_sol` or more, or a social fee claim. The scalper study
(docs/research/2026-12-04-run-8-what-else-pays.md) found the money in the place right behind a big buy inside the
buy's own block; a bot of our own can only take that place if the buy reaches it while that block is still being made.
This logger says how often that is so, before any server time or SOL goes into the bot.

For every trigger it writes one line: how many ms after its slot's first shred it came (`ms_after_first_shred`), how
many ms were left before the first shred of the next slot came (`ms_left`; negative: the next leader had started
before we even saw it), how many before its own slot was complete (`ms_before_completed`), its place in the block and
the block's size, and how many landed transactions of the same coin stood behind it in that block, from how many fee
payers other than its own (`behind`, `behind_signers`: someone did land there). A trigger on a fork that died is
written (`dead`) and never counted. The summary's verdict is the speed test's stop rule: go when at least half the
triggers came with more than `margin_ms` left (the time to decide and send), stop otherwise.

What it cannot say: whether a buy sent at that moment would have landed (step 3 of the test, live), nor the place a
bid buys. Every update is stamped on this machine's clock as it is read, so the logger decodes only what may be a
trigger (`worth_decoding`): decoding every pump.fun transaction would stamp the later ones of a burst late.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import AsyncIterator, Callable, Iterable
from pathlib import Path
from typing import Any

from ..claims.landing_check import CLAIM_AUTHORITY, read_claim
from ..models import CURVE
from . import laserstream as LS
from .base58 import b58decode, b58encode
from .normalize import normalize
from .programs import PUMP_FEES_PROGRAM, PUMP_PROGRAM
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

_CLAIM_AUTHORITY_KEY = b58decode(CLAIM_AUTHORITY)

Decode = Callable[[Any, int], list[dict[str, Any]]]
Subscribe = Callable[[Any], AsyncIterator[tuple[Any, float]]]


def trigger_latency_request(name: str = "speed"):
    """What the logger reads: pump.fun's curve program and its fee program at processed (a transaction comes while
    its block is being made), landed transactions only (a failed buy is no trigger, and the places behind a trigger
    are the landed ones), every status of every slot with the steps inside it (first shred, completed), and each
    block's summary (its size). Never the tape's own subscription: that stays at confirmed."""
    req = LS.subscribe_request([PUMP_PROGRAM, PUMP_FEES_PROGRAM], "processed", failed=False, slots=True, name=name,
                               metas=True)  # fmt: skip
    req.slots[name].filter_by_commitment = False
    req.slots[name].interslot_updates = True
    return req


def worth_decoding(info, min_lamports: int) -> bool:
    """Whether a transaction (the stream's SubscribeUpdateTransactionInfo) may hold a trigger, from a look that costs
    a few microseconds: an account's balance moved by 98 % of `min_lamports` or more (a curve buy of that size takes at
    least it from the buyer and puts 98.8 % of it in the curve), or the claim authority signed it."""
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


def _ms(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else round((a - b) * 1000, 1)


def _behind(txs: Iterable[tuple[int, bytes, tuple[bytes, ...]]], index: int, mint: bytes,
            own: set[bytes]) -> tuple[int, int]:  # fmt: skip
    """The landed transactions after `index` in the block that name `mint` and whose fee payer is none of `own` (the
    trigger's buyer and payer: its own next transaction is no follower), and their distinct fee payers."""
    payers = [p for i, p, keys in txs if i > index and p not in own and mint in keys]
    return len(payers), len(set(payers))


def _group(done: list[tuple], behind: bool = True) -> dict[str, Any]:
    left = [d[3] for d in done if d[3] is not None]
    return {
        "n": len(done),
        "ms_left": LS._spread(left),
        "ms_after_first_shred": LS._spread([d[4] for d in done if d[4] is not None]),
        "ms_before_completed": LS._spread([d[5] for d in done if d[5] is not None]),
        "left_over_ms": {str(m): (sum(v > m for v in left) / len(left) if left else None) for m in LEFT_OVER_MS},
        "with_behind": (sum(1 for d in done if d[6]) / len(done) if done else None) if behind else None,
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
        self.open: dict[int, list[dict[str, Any]]] = {}  # slot -> its triggers, not written yet
        self.waiting: set[int] = set()  # confirmed slots still waiting for the next slot's first shred
        self.done: list[tuple] = []  # (kind, listed, dead, ms_left, ms_after_first_shred, ms_before_completed, behind)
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
            self._slot(int(u.slot.slot), int(u.slot.status), at)
        elif u.HasField("block_meta"):
            self.executed[int(u.block_meta.slot)] = int(u.block_meta.executed_transaction_count)

    def _tx(self, u: Any, at: float, wall: float | None) -> None:
        info, slot = u.transaction.transaction, int(u.transaction.slot)
        keys = tuple(LS.account_keys(info))
        index, payer = int(info.index), (keys[0] if keys else b"")
        self.txs.setdefault(slot, []).append((index, payer, keys))
        self.seen_txs += 1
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
                self.open.setdefault(slot, []).append({
                    "kind": t["kind"], "sig": t.get("sig") or b58encode(info.signature), "slot": slot, "index": index,
                    "user": user, "payer": payer58, "mint": t.get("mint"), "pda": t.get("pda"), "sol": t.get("sol"),
                    "listed": listed, "wall": wall, "sent_at": sent, "_at": at, "_own": own,
                })  # fmt: skip
        self._advance(slot)

    def _slot(self, slot: int, status: int, at: float) -> None:
        if status == FIRST_SHRED:
            self.first_shreds += 1
            self.first_shred.setdefault(slot, at)
            for s in sorted(x for x in self.waiting if x < slot):
                self._finish(s, dead=False)
        elif status == COMPLETED:
            self.completed.setdefault(slot, at)
        elif status in (CONFIRMED, FINALIZED):
            if slot in self.open:
                if self._next_shred(slot) is None:
                    self.waiting.add(slot)
                else:
                    self._finish(slot, dead=False)
        elif status == LS.SLOT_DEAD and slot in self.open:
            self._finish(slot, dead=True)
        self._advance(slot)

    def _next_shred(self, slot: int) -> float | None:
        """When the first shred of the next slot that had one came (a skipped slot sends none)."""
        for s in range(slot + 1, slot + NEXT_SLOT_SEARCH):
            t = self.first_shred.get(s)
            if t is not None:
                return t
        return None

    def _finish(self, slot: int, dead: bool | None) -> None:
        """Write and count `slot`'s triggers: `dead` True (a fork that died), False (landed), None (never settled
        while the logger listened)."""
        self.waiting.discard(slot)
        rows = self.open.pop(slot, [])
        nxt, first = self._next_shred(slot), self.first_shred.get(slot)
        complete, block, txs = self.completed.get(slot), self.executed.get(slot), self.txs.get(slot, [])
        for row in sorted(rows, key=lambda r: r["index"]):
            at, own = row.pop("_at"), row.pop("_own")
            row["ms_after_first_shred"] = _ms(at, first)
            row["ms_left"] = _ms(nxt, at)
            row["ms_before_completed"] = _ms(complete, at)
            row["block_txs"] = block
            if row["kind"] == "buy" and row["mint"]:
                row["behind"], row["behind_signers"] = _behind(txs, row["index"], b58decode(row["mint"]), own)
            else:
                row["behind"] = row["behind_signers"] = None
            row["dead"] = dead
            self.done.append((row["kind"], row["listed"], dead, row["ms_left"], row["ms_after_first_shred"],
                              row["ms_before_completed"], row["behind"]))  # fmt: skip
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
        for table in (self.first_shred, self.completed, self.executed, self.txs):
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
        share = sum(v > margin_ms for v in timed) / len(timed) if timed else None
        return {
            "triggers": len(self.done), "dead_triggers": sum(d[2] is True for d in self.done),
            "unresolved": sum(d[2] is None for d in self.done), "txs": self.seen_txs,
            "first_shreds": self.first_shreds, "decode_errors": self.decode_errors, "buys": _group(buys),
            "listed_buys": _group(listed) if self.wallets is not None else None,
            "claims": _group([d for d in landed if d[0] == "claim"], behind=False),
            "verdict": {"basis": basis, "margin_ms": margin_ms, "n": len(timed), "share_in_time": share,
                        "go": None if share is None else share >= 0.5},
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
    `<rows_path>.summary.json` every minute and at the end; returns the summary, with the stream's drops
    (`reconnects`, the last `errors`). A dropped stream is opened again after `retry_secs`. A run that has seen no
    first shred after `NO_FIRST_SHRED_SECS` stops with an error that says so: no trigger could be timed.
    `subscribe(request)` gives each update with the moment it was read on `clock`'s time (the real stream:
    `grpc_subscribe`)."""
    rows_path = Path(rows_path)
    rows_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path = rows_path.with_name(rows_path.name + ".summary.json")
    subscribe = subscribe if subscribe is not None else grpc_subscribe(endpoint, token)
    origin, wall0 = clock(), wall()
    drops: dict[str, Any] = {"reconnects": 0, "errors": []}
    elapsed = 0.0

    def summary() -> dict[str, Any]:
        return probe.summary(margin_ms) | drops | {"secs": round(elapsed, 1), "min_sol": min_sol,
                                                   "rows": str(rows_path)}  # fmt: skip

    with rows_path.open("a") as fh:  # noqa: ASYNC230 - one append-only file, a line a trigger

        def emit(row: dict[str, Any]) -> None:
            fh.write(json.dumps(row) + "\n")
            fh.flush()

        probe = TriggerProbe(min_sol, wallets, emit, decode)
        next_summary, done = SUMMARY_EVERY_SECS, False
        while not done:
            try:
                async for u, at in subscribe(trigger_latency_request()):
                    elapsed = at - origin
                    probe.feed(u, elapsed, wall0 + elapsed)
                    if elapsed >= next_summary:
                        _write_json(summary_path, summary())
                        next_summary = elapsed + SUMMARY_EVERY_SECS
                    if elapsed >= secs:
                        done = True
                        break
                    if not probe.first_shreds and elapsed >= NO_FIRST_SHRED_SECS:
                        drops["errors"].append(NO_FIRST_SHRED)
                        done = True
                        break
                else:
                    drops["errors"].append("the stream ended")
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - a dropped stream is opened again
                drops["errors"].append(str(exc)[:300])
            drops["errors"] = drops["errors"][-20:]
            if done:
                break
            now = clock() - origin
            if now >= secs:
                break
            if not probe.first_shreds and now >= NO_FIRST_SHRED_SECS:  # no update at all, or none with a first shred
                elapsed = now
                drops["errors"] = (drops["errors"] + [NO_FIRST_SHRED])[-20:]
                break
            drops["reconnects"] += 1
            await asyncio.sleep(retry_secs)
        probe.flush()
    out = summary()
    _write_json(summary_path, out)
    return out
