"""Where each buy of the claim landing test landed: milliseconds after the first social fee claim it bought on, read from
the chain (3 Dec 2026; docs/live-recipe.md, "The claim landing test at 0.1 SOL").

Track T1 found that the first-claim plans make their money in the first 15 to 25 ms after the claim. Its checker (3 Dec)
showed that judging the test by its 6th-fastest buy can be wrong by a factor of two to three, so the test is judged by
the averaged value of its landings (`value_share`, `grade`): each buy is worth the share of the front's value the plan
to size up to keeps at its landing, three quarters or more is full value, a third or more is go, less fails. On the
test period three quarters needs about 14 ms (aim at 15 ms or less), 25 ms keeps 55 %, and a buy anywhere in the
claim's own block keeps a third (`VALUE_CURVE`, rebuilt with research run 2's corrected model). Sizing up also needs 7
of the last 10 buys in the claim's own block ahead of the claim bot and of any 20 % rise (track T2, checked:
`grade_rows`). For every buy of the test wallet this reads:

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
from itertools import pairwise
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
FULL_MS, GO_MS, LATE_MS = 25.0, 60.0, 3000.0  # T1's classes A and B1, and "later than 3 s"
AIM_MS = 15.0  # three quarters of the front's value is kept to about 14 ms on the test period
BATCH = 10  # the first 10 buys are judged
# The plan to size up to (claims-10: 10 SOL on every first claim of 0.4 SOL+, sold at 20 s, 3 % + 0.0555 SOL a claim,
# world C, the 20 % limit) on the test period (Sep - 2 Dec 2026, 262 first claims), in SOL a day at each landing in ms
# after the claim, placed as T1 placed them (each block's own transaction count). The corrected model of research run 2
# (no clamp on our SOL in the pool, each coin's own pool, PumpSwap buys net of their fee; scratchpad
# tracks/S23/value_curve.py, which first reproduces the checked headline: +5.25 a day at 50 transactions). The first
# curve (T1's checker: bot sizes, the old sale formula, winners x 0.7) put the third at about 120 ms instead of 230 ms.
# As measured: 1 s reads a hair above 500 ms.
VALUE_CURVE = ((0, 7.06), (5, 7.06), (10, 6.35), (15, 5.17), (20, 4.71), (25, 3.87), (30, 3.39), (40, 3.33), (50, 3.19),
               (60, 3.05), (75, 3.04), (100, 2.91), (150, 2.53), (300, 2.20), (500, 1.76), (1000, 1.77), (2000, 1.50),
               (3000, 0.94), (5000, 0.23), (8000, -0.18))  # fmt: skip
FULL_SHARE, GO_SHARE = 0.75, 1 / 3  # of the front's value: full value, go
CLOSE = 0.05  # a share this near a mark is a close call: 10 more claims decide
AHEAD_NEEDED = 7  # of the batch, in the claim's block ahead of the bot and of a 20 % rise, before any size (T2)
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


def value_share(ms: float | None) -> float:
    """The share of the front's value a plan keeps at a landing `ms` after the claim (VALUE_CURVE, straight lines
    between the measured landings; past 8 s the 8 s value). None, a buy no claim could be found for: past 8 s."""
    front = VALUE_CURVE[0][1]
    if ms is None or ms >= VALUE_CURVE[-1][0]:
        return VALUE_CURVE[-1][1] / front
    x = max(0.0, float(ms))
    for (a, va), (b, vb) in pairwise(VALUE_CURVE):
        if a <= x <= b:
            return (va + (vb - va) * (x - a) / (b - a)) / front
    raise AssertionError("unreachable: the curve covers 0 ms to its last landing")


def ahead_in_block(row: Mapping[str, Any]) -> bool:
    """T2's first condition, for one buy: in the claim's own block (classes A, B1, B2), let through by the 20 % limit
    (a buy behind a 20 % rise is refused: the limit refuses at about +25 %), and no first-or-nothing wallet ahead."""
    return row.get("class") in ("A", "B1", "B2") and not row.get("failed") and not row.get("bots_before_us")


def grade(ms: Iterable[float | None], batch: int = BATCH, ahead: Iterable[bool] | None = None) -> dict[str, Any]:
    """The verdict on the first `batch` buys by the averaged value of their landings (`value_share`; None: a buy no claim
    could be found for, past 8 s): "full value" at three quarters or more of the front's value, "go" at a third or
    more, else "fail"; "so far" until there are `batch`. `close_call`: within 5 points of a mark, so 10 more claims
    decide. `find_out_why`: more than 3 at 3 s or later, which no plan survives. `ahead`, per buy (`ahead_in_block`):
    sizing up needs 7 of the batch (`enough_ahead`; None when not given)."""
    vals = list(ms)[:batch]
    n = len(vals)
    share = sum(value_share(m) for m in vals) / n if n else None
    within = {k: sum(1 for m in vals if m is not None and m <= k) for k in (AIM_MS, FULL_MS, GO_MS)}
    late = sum(1 for m in vals if m is None or m >= LATE_MS)
    flags = list(ahead)[:batch] if ahead is not None else None
    n_ahead = sum(bool(f) for f in flags) if flags is not None else None
    enough = (n_ahead >= AHEAD_NEEDED) if n_ahead is not None else None
    verdict = ("so far" if n < batch or share is None else "full value" if share >= FULL_SHARE
               else "go" if share >= GO_SHARE else "fail")  # fmt: skip
    close = verdict != "so far" and min(abs(share - FULL_SHARE), abs(share - GO_SHARE)) < CLOSE
    words = {
        "so far": f"{n} of {batch} buys so far",
        "full value": "full value: the landings keep three quarters or more of the front's value",
        "go": "go: the landings keep a third to three quarters of the front's value",
        "fail": "fail: the landings keep under a third of the front's value",
    }[verdict]
    if close:
        words += "; a close call, so 10 more claims decide"
    if late > 3:
        words += "; more than 3 at 3 s or later: find out why before any size"
    if n_ahead is not None and verdict != "so far":
        words += (f"; {n_ahead} of {n} in the claim's block ahead of the claim bot and let through by the 20 % limit: "
                  + ("enough for sizing up" if enough else f"sizing up needs {AHEAD_NEEDED}"))  # fmt: skip
    return {"buys": n, "batch": batch, "value_share": share, "within_15ms": within[AIM_MS],
            "within_25ms": within[FULL_MS], "within_60ms": within[GO_MS], "late_3s": late,
            "ahead_in_claim_block": n_ahead, "enough_ahead": enough, "verdict": verdict, "close_call": close,
            "find_out_why": late > 3, "words": words}  # fmt: skip


def grade_rows(rows: Iterable[Mapping[str, Any]], batch: int = BATCH) -> dict[str, Any]:
    """`grade` on `check_wallet`'s rows: their milliseconds and, per buy, T2's first condition."""
    rows = list(rows)
    return grade([r.get("ms") for r in rows], batch, [ahead_in_block(r) for r in rows])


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
    kept = f"; they keep {v['value_share']:.0%} of the front's value" if v.get("value_share") is not None else ""
    lines.append(f"{v['within_15ms']} within 15 ms, {v['within_25ms']} within 25 ms, {v['within_60ms']} within 60 ms, "
                 f"{v['late_3s']} at 3 s or later, of {v['buys']}{kept}: {v['words']}")  # fmt: skip
    return "\n".join(lines)
