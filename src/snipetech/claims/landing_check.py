"""Where each buy of the claim landing test landed: milliseconds after the first social fee claim it bought on, read from
the chain (3 Dec 2026; docs/live-recipe.md, "The claim landing test at 0.1 SOL").

Track T1 found that the first-claim plans make their money in the first 15 to 25 ms after the claim, and set the marks
the test is judged by: 6 or more of its 10 buys within 25 ms is full value, within 60 ms is go, fewer fails. For every
buy of the test wallet this reads:

- **our buy**: its slot, its place in the block and the block's transaction count (the block's own list of signatures;
  since November blocks carry no vote transactions, T1's table: 0 % votes from 2026-11, so the list is the
  transactions as T1 counted them), the coin, the SOL, whether it failed (a buy the slippage refused still lands, with
  a place: `measure.chain_landing.read_fill`);
- **the claim it bought on**: pump.fun's claim authority co-signs every social fee claim, so its signatures list them
  all. Of those in the CLAIM_LOOKBACK_SLOTS before our buy, the nearest whose social fee address had been paid the
  coin's creator fees (the payout names both: `linked`), else the nearest at all, said. Whether it was the address's
  first claim: no earlier claim in the part of its history read (`first`; None when that part did not reach back);
- **the milliseconds**: T1's formula (`ms_after_claim`) and class (`landing_class`);
- **the first-or-nothing wallets** (`events.FIRST_OR_NOTHING`, the claim bot first): which of them bought the coin
  after the claim, ahead of us or behind. World C counts on them not buying behind a buy of ours.

Read-only RPC calls; nothing is signed or sent. A claim the sniper never bought is not listed: only OKTech's own list of
snipes shows a send that never reached the chain (T1 counts it as later than 3 s)."""

from __future__ import annotations

import math
import time
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import Any

from ..measure import chain_landing as CL
from ..solana.programs import PUMP_FEES_PROGRAM, WSOL_MINT
from ..solana.tx import _account_keys, ix_data
from .events import FIRST_OR_NOTHING
from .landing import slot_seconds

CLAIM_AUTHORITY = "2sMrGNK8i36YRkF5WWCwnaUYuwDJhHe1g2xA8aPvhkjM"  # co-signs every social fee claim
CLAIM_KINDS = {
    bytes.fromhex("e115fb85a11ec7e2"): "claim_social_fee_pda",
    bytes.fromhex("114df0863abc3595"): "claim_social_fee_pda_v2",
}
FULL_MS, GO_MS, LATE_MS = 25.0, 60.0, 3000.0  # T1's marks, and "later than 3 s"
NEEDED, BATCH = 6, 10  # 6 or more of the first 10 buys at or under a mark
CLAIM_LOOKBACK_SLOTS = 20  # about 4 s at 215 ms a slot: a claim further back than that is no snipe of it
LOOKBACK_SECS = 30  # the claim authority's signatures are listed from this long before the first buy
BOT_WINDOW_SLOTS = 30  # a first-or-nothing wallet's buy of the coin is looked for this far after the claim
HISTORY_SIGS = 50  # signatures of the social fee address before the claim, asked for
HISTORY_TXS = 20  # of those, opened (newest first) to tie the address to the coin and find earlier claims
WALLET_PAGES = AUTH_PAGES = 5  # pages of 1,000 signatures (the claim authority signs about 84 claims a day)
BOT_PAGES = 3
LAMPORTS = 1_000_000_000


# -- milliseconds, classes, the verdict ---------------------------------------------------------------------------------


def ms_after_claim(claim_slot: int, claim_ix: int, claim_block_txs: int, our_slot: int, our_ix: int,
                   our_block_txs: int, slot_ms: float = 215.0) -> float:  # fmt: skip
    """T1's formula. In the claim's own block: (our index - the claim's) x slot / the block's transactions. d slots
    later: the rest of the claim's block, (d - 1) whole slots, and our place in our own block."""
    d = our_slot - claim_slot
    if d < 0 or (d == 0 and our_ix <= claim_ix):
        raise ValueError(f"our buy (slot {our_slot}, place {our_ix}) runs before the claim (slot {claim_slot}, place "
                         f"{claim_ix}): it is no reaction to it")  # fmt: skip
    if d == 0:
        return (our_ix - claim_ix) * slot_ms / claim_block_txs
    return ((claim_block_txs - claim_ix) / claim_block_txs * slot_ms + (d - 1) * slot_ms
            + our_ix / our_block_txs * slot_ms)  # fmt: skip


def landing_class(claim_slot: int, our_slot: int | None, ms: float | None) -> str:
    """T1's classes: A within 25 ms in the claim's block (full value), B1 25-60 ms (go), B2 the rest of the block,
    C the next block, D 2-4 blocks after, E 5-14 after, F later or none."""
    if ms is None or our_slot is None:
        return "F"
    d = our_slot - claim_slot
    if d == 0:
        return "A" if ms <= FULL_MS else "B1" if ms <= GO_MS else "B2"
    return "C" if d == 1 else "D" if d <= 4 else "E" if d <= 14 else "F"


def grade(ms: Iterable[float | None], batch: int = BATCH) -> dict[str, Any]:
    """The verdict on the first `batch` buys (None: a buy no claim could be found for, counted as later than 3 s):
    "full value" with 6 or more within 25 ms, "go" with 6 or more within 60 ms, else "fail"; "so far" until there are
    `batch`. `ten_more`: one buy short of a mark, so 10 more claims decide. `find_out_why`: more than 3 at 3 s or
    later, which no plan survives."""
    vals = list(ms)[:batch]
    n = len(vals)
    full = sum(1 for m in vals if m is not None and m <= FULL_MS)
    go = sum(1 for m in vals if m is not None and m <= GO_MS)
    late = sum(1 for m in vals if m is None or m >= LATE_MS)
    ranked = sorted(math.inf if m is None else float(m) for m in vals)
    sixth = ranked[NEEDED - 1] if n >= NEEDED and ranked[NEEDED - 1] != math.inf else None
    verdict = "so far" if n < batch else "full value" if full >= NEEDED else "go" if go >= NEEDED else "fail"
    ten_more = n >= batch and verdict != "full value" and NEEDED - 1 in (full, go)
    words = {
        "so far": f"{n} of {batch} buys so far",
        "full value": "full value: the plans can run at their paper size",
        "go": "go: a third to three quarters of the plans' value",
        "fail": "fail: no plan at its paper size",
    }[verdict]
    if ten_more:
        words += "; one buy short of a mark, so 10 more claims decide"
    if late > 3:
        words += "; more than 3 at 3 s or later: find out why before any size"
    return {"buys": n, "batch": batch, "within_25ms": full, "within_60ms": go, "late_3s": late,
            "sixth_fastest_ms": sixth, "verdict": verdict, "ten_more": ten_more, "find_out_why": late > 3,
            "words": words}  # fmt: skip


# -- a claim, read off its transaction ----------------------------------------------------------------------------------


def _instructions(tx: dict) -> Iterable[dict]:
    yield from (tx.get("transaction") or {}).get("message", {}).get("instructions") or []
    for group in (tx.get("meta") or {}).get("innerInstructions") or []:
        yield from group.get("instructions") or []


def read_claim(tx: dict | None) -> dict[str, Any] | None:
    """A landed social fee claim (claim_social_fee_pda or its v2, called directly or from another program): who took
    it (`recipient`), from which social fee address (`pda`), and the SOL it took (the address's own lamports, or its
    wrapped SOL for v2; None when it was another token). None for anything else."""
    if not tx or (tx.get("meta") or {}).get("err") is not None:
        return None
    keys = _account_keys(tx)
    for ix in _instructions(tx):
        p = ix.get("programIdIndex")
        if p is None or p >= len(keys) or keys[p] != PUMP_FEES_PROGRAM:
            continue
        kind = CLAIM_KINDS.get(bytes(ix_data(ix)[:8]))
        accounts = [keys[i] for i in ix.get("accounts") or [] if i < len(keys)]
        if kind is None or len(accounts) < 2:
            continue
        recipient, pda = accounts[0], accounts[1]
        pre, post = CL._lamports(tx).get(pda, (0, 0))
        wrapped = sum(r["pre"] - r["post"] for r in CL._token_accounts(tx).values()
                      if r["owner"] == pda and r["mint"] == WSOL_MINT)  # fmt: skip
        took = max(pre - post, 0) + max(wrapped, 0)
        return {"sig": tx["transaction"]["signatures"][0], "slot": tx.get("slot"), "ts": tx.get("blockTime"),
                "pda": pda, "recipient": recipient, "kind": kind, "claim_sol": took / LAMPORTS if took else None}  # fmt: skip
    return None


# -- the chain ----------------------------------------------------------------------------------------------------------


async def _place(rpc, row: Mapping[str, Any], blocks: dict[int, list[str] | None]) -> tuple[int | None, int | None]:
    """A listed signature's place in its block and the block's transaction count (each block asked for once)."""
    slot = int(row["slot"])
    if slot not in blocks:
        blocks[slot] = await rpc.get_block_signatures(slot)
    sigs = blocks[slot]
    if sigs is not None and row["signature"] in sigs:
        return sigs.index(row["signature"]), len(sigs)
    ix = row.get("transactionIndex")
    return (int(ix) if ix is not None else None), (len(sigs) if sigs is not None else None)


async def _history(rpc, claim: dict, claim_tx: dict, mint: str) -> dict[str, Any]:
    """Whether the social fee address had been paid this coin's fees (a transaction before the claim names both, or the
    claim's own does), and whether it had claimed before."""
    linked = mint in _account_keys(claim_tx)
    sigs = await rpc.get_signatures(claim["pda"], before=claim["sig"], limit=HISTORY_SIGS)
    earlier = 0
    for s in sigs[:HISTORY_TXS]:
        if s.get("err") is not None:
            continue
        tx = await rpc.get_transaction(s["signature"])
        if tx is None:
            continue
        linked = linked or mint in _account_keys(tx)
        before = read_claim(tx)
        earlier += bool(before and before["pda"] == claim["pda"])
    whole = len(sigs) < HISTORY_SIGS and len(sigs) <= HISTORY_TXS
    return {"linked": linked, "first": False if earlier else (True if whole else None)}


async def _bots(rpc, mint: str, claim_slot: int, claim_ts: int, ours: tuple[int, int],
                blocks: dict[int, list[str] | None]) -> tuple[list[str], list[str]]:  # fmt: skip
    """The first-or-nothing wallets whose first buy of the coin after the claim came behind ours, and those ahead."""
    after, before = [], []
    for w in FIRST_OR_NOTHING:
        sigs = await CL.wallet_signatures(rpc, w, int(claim_ts) - 5, BOT_PAGES)
        for s in sorted(sigs, key=lambda s: (s["slot"], s.get("transactionIndex") or 0)):
            if s.get("err") is not None or not claim_slot <= s["slot"] <= claim_slot + BOT_WINDOW_SLOTS:
                continue
            tx = await rpc.get_transaction(s["signature"])
            if not tx or w not in CL.buyers(tx, mint):
                continue
            ix, _n = await _place(rpc, s, blocks)
            (after if (s["slot"], ix if ix is not None else math.inf) > ours else before).append(w)
            break
    return after, before


def _slot_ms(ts: int | None) -> float:
    month = datetime.fromtimestamp(ts, UTC).strftime("%Y-%m") if ts else datetime.now(UTC).strftime("%Y-%m")
    return slot_seconds(month) * 1000


async def _one(rpc, row: dict, fill: dict, auth: list[dict], blocks: dict, slot_ms: float | None,
               lookback_slots: int) -> dict[str, Any]:  # fmt: skip
    out = {"sig": fill["sig"], "ts": fill["ts"], "slot": fill["slot"], "index": None, "block_txs": None,
           "mint": fill["mint"], "sol": fill["sol"], "failed": fill["failed"], "claim": None, "ms": None, "class": "F",
           "bots_after_us": [], "bots_before_us": [], "note": None}  # fmt: skip
    our_slot = int(fill["slot"])
    our_ix, our_n = await _place(rpc, row, blocks)
    out.update(index=our_ix, block_txs=our_n)
    if our_ix is None or not our_n:
        out["note"] = "our buy's place in its block could not be read"
        return out
    near = []
    for a in sorted((a for a in auth if our_slot - lookback_slots <= a["slot"] <= our_slot),
                    key=lambda a: (a["slot"], a.get("transactionIndex") or 0), reverse=True):  # fmt: skip
        ix, n = await _place(rpc, a, blocks)
        if ix is None or not n or (a["slot"] == our_slot and ix >= our_ix):
            continue
        near.append((a, ix, n))
    near.sort(key=lambda x: (x[0]["slot"], x[1]), reverse=True)  # nearest first
    if not near:
        out["note"] = (f"no claim in the {lookback_slots} slots before it: later than about "
                       f"{lookback_slots * (slot_ms or _slot_ms(fill['ts'])) / 1000:.0f} s after its claim, or no "
                       "claim buy")  # fmt: skip
        return out
    picked = nearest = None
    for a, ix, n in near:
        tx = await rpc.get_transaction(a["signature"])
        c = read_claim({**tx, "slot": a["slot"]} if tx else None)
        if c is None:
            continue
        found = (a, ix, n, c, await _history(rpc, c, tx, fill["mint"]))
        nearest = nearest or found
        if found[4]["linked"]:
            picked = found
            break
    a, ix, n, c, hist = picked or nearest or (None,) * 5
    if a is None:
        out["note"] = "the claims before it could not be read"
        return out
    ms = ms_after_claim(int(a["slot"]), ix, n, our_slot, our_ix, our_n, slot_ms or _slot_ms(c["ts"] or fill["ts"]))
    after, before = await _bots(rpc, fill["mint"], int(a["slot"]), int(c["ts"] or fill["ts"] or 0), (our_slot, our_ix),
                                blocks)  # fmt: skip
    notes = []
    if not hist["linked"]:
        notes.append("the claim is not tied to the coin (no payout of its fees to the claim's address was found): "
                     "placed behind the nearest claim")  # fmt: skip
    if hist["first"] is False:
        notes.append("not the user's first claim")
    elif hist["first"] is None:
        notes.append("whether it was the user's first claim is not known (its history was not read to the start)")
    out.update(claim={**c, "slot": int(a["slot"]), "index": ix, "block_txs": n, **hist}, ms=ms,
               bots_after_us=after, bots_before_us=before, note="; ".join(notes) or None)  # fmt: skip
    out["class"] = landing_class(int(a["slot"]), our_slot, ms)
    return out


async def check_wallet(rpc, wallet: str, since_ts: int, until_ts: int | None = None, *, slot_ms: float | None = None,
                       lookback_slots: int = CLAIM_LOOKBACK_SLOTS) -> list[dict[str, Any]]:  # fmt: skip
    """Every buy of `wallet` from `since_ts` to `until_ts` (now), oldest first, each placed behind the claim it bought
    on. A failed send counts as a buy when the wallet held none of the coin before it (a failed sale would hold some).
    `slot_ms`: the slot's length (default: the month's, `landing.slot_seconds`)."""
    until_ts = int(until_ts if until_ts is not None else time.time())
    listed = [s for s in await CL.wallet_signatures(rpc, wallet, int(since_ts), WALLET_PAGES)
              if s.get("signature") and (s.get("blockTime") or 0) <= until_ts]  # fmt: skip
    txs = await rpc.get_transactions([s["signature"] for s in listed]) if listed else {}
    buys = []
    for s in listed:
        tx = txs.get(s["signature"])
        fill = CL.read_fill(tx, wallet, ours=True) if tx else None
        if fill and fill["mint"] and (fill["side"] == "buy" or (fill["side"] == "failed" and not fill["held_before"])):
            buys.append((s, fill))
    if not buys:
        return []
    first_ts = min(int(f["ts"] or since_ts) for _, f in buys)
    auth = [a for a in await CL.wallet_signatures(rpc, CLAIM_AUTHORITY, first_ts - LOOKBACK_SECS, AUTH_PAGES)
            if a.get("err") is None and a.get("signature")]  # fmt: skip
    blocks: dict[int, list[str] | None] = {}
    return [await _one(rpc, s, fill, auth, blocks, slot_ms, lookback_slots)
            for s, fill in sorted(buys, key=lambda x: (x[1]["slot"], x[1]["sig"]))]  # fmt: skip


# -- the table ----------------------------------------------------------------------------------------------------------


def render(rows: list[dict[str, Any]], verdict: Mapping[str, Any]) -> str:
    """One line a buy, then the verdict."""
    head = (f"{'buy (UTC)':19} {'coin':9} {'claim SOL':>9} {'claim slot:place/txs':>24} {'our slot:place/txs':>24} "
            f"{'ms':>7} {'class':5} {'claim bot'}")  # fmt: skip
    lines = [head]
    for r in rows:
        c = r["claim"] or {}
        when = datetime.fromtimestamp(r["ts"], UTC).strftime("%Y-%m-%d %H:%M:%S") if r["ts"] else "-"
        claim_at = f"{c['slot']}:{c['index']}/{c['block_txs']}" if c else "-"
        ours = f"{r['slot']}:{r['index']}/{r['block_txs']}"
        bot = ("behind us " + ",".join(w[:6] for w in r["bots_after_us"]) if r["bots_after_us"]
               else "ahead " + ",".join(w[:6] for w in r["bots_before_us"]) if r["bots_before_us"] else "-")  # fmt: skip
        sol = f"{c['claim_sol']:.3g}" if c.get("claim_sol") else "-"
        ms = f"{r['ms']:.1f}" if r["ms"] is not None else "-"
        lines.append(f"{when:19} {r['mint'][:8] + '…':9} {sol:>9} {claim_at:>24} {ours:>24} {ms:>7} {r['class']:5} "
                     f"{bot}" + (" (failed)" if r["failed"] else "") + (f"\n    {r['note']}" if r["note"] else ""))  # fmt: skip
    v = verdict
    lines.append(f"{v['within_25ms']} within 25 ms, {v['within_60ms']} within 60 ms, {v['late_3s']} at 3 s or later, "
                 f"of {v['buys']}: {v['words']}")  # fmt: skip
    return "\n".join(lines)
