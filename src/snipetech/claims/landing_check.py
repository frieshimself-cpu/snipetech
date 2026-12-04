"""Where each buy of the claim landing test landed: milliseconds after the first social fee claim it bought on, read from
the chain (3 Dec 2026; docs/live-recipe.md, "The claim landing test at 0.1 SOL").

Track T1 found that the first-claim plans make their money in the first 15 to 25 ms after the claim. Its checker (3 Dec)
showed that judging the test by its 6th-fastest buy can be wrong by a factor of two to three, so the test is judged by
the averaged value of its landings (`value_share`, `grade`): each buy is worth the share of the front's value the plan
to size up to keeps at its landing, three quarters or more is full value, a third or more is go, less fails. Re-priced
on complete trade lists (4 Dec), on 5 Nov - 4 Dec the front's whole value holds to about 25 ms, three quarters to about
29 ms and a third to about 95 ms; from 125 ms on the plan loses (`VALUE_CURVE`; aim at 15 ms or less). Sizing up also needs 7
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
  after the claim, ahead of us or behind, and the bid each one landed with. World C counts on them not buying behind a
  buy of ours;
- **the bid our buy landed with** (`read_bid`, research run 7's checker of 4 Dec): its priority fee, compute units,
  the tip and the relay it went to (OKTech sends each buy in several versions on one durable nonce, and the version
  without the tip sometimes lands), SOL sent to an account no relay list names, and the validator that led the slot.

A test of two tips alternates them on a schedule written in docs/live-recipe.md before it starts: `assign_arms` puts
each buy in the arm its time falls in, `grade_arms` grades each arm on its own and sets each against the first by the
repo's tip rule (fees.py: the dearer bid only on 10+ buys that landed measurably earlier, Welch's z at the one-sided
80 % level).

Read-only RPC calls; nothing is signed or sent. A claim the sniper never bought is not listed: only OKTech's own list of
snipes shows a send that never reached the chain (T1 counts it as later than 3 s)."""

from __future__ import annotations

import math
import statistics
import time
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from itertools import pairwise
from typing import Any

from ..fees import Z_80
from ..measure import chain_landing as CL
from ..solana.programs import PUMP_FEES_PROGRAM, WSOL_MINT
from ..solana.rpc import RpcError
from ..solana.tx import _account_keys, ix_data
from ..solana.txmeta import extract_tx_meta
from .events import FIRST_OR_NOTHING
from .landing import slot_seconds

CLAIM_AUTHORITY = "2sMrGNK8i36YRkF5WWCwnaUYuwDJhHe1g2xA8aPvhkjM"  # co-signs every social fee claim
CLAIM_KINDS = {
    bytes.fromhex("e115fb85a11ec7e2"): "claim_social_fee_pda",
    bytes.fromhex("114df0863abc3595"): "claim_social_fee_pda_v2",
}
FULL_MS, GO_MS, LATE_MS = 25.0, 60.0, 3000.0  # T1's classes A and B1, and "later than 3 s"
AIM_MS = 15.0  # the aim: the front's whole value holds to about 25 ms on 5 Nov - 4 Dec, three quarters to about 29 ms
BATCH = 10  # the first 10 buys are judged
# The plan to size up to (claims-10: 10 SOL on every first claim of 0.4 SOL+, sold at 20 s, real pump.fun fees and
# 0.0555 SOL a claim, world C, sellers selling the tokens they really sold, the 20 % limit), re-priced on complete trade
# lists on 4 Dec (study CL, docs/research/2026-12-04-claim-plan-complete-lists.md; its checker's replay at fixed
# landings), on 5 Nov - 4 Dec, in SOL a day at each landing in ms after the claim, placed as T1 placed them (each
# block's own transaction count). That month the value fell off between 90 and 125 ms; over 1 Sep - 4 Dec the same
# replay gives 8.34 at 5 ms, 2.16 at 100 ms and 1.49 at 200 ms. The curve of 3 Dec (research run 2's model on partial
# lists, September - 2 December) kept a third anywhere in the claim's block: 7.06 at the front, 2.91 at 100 ms.
VALUE_CURVE = ((0, 6.30), (5, 6.30), (10, 5.99), (15, 6.29), (20, 6.30), (25, 6.22), (30, 4.50), (35, 4.06), (40, 4.06),
               (50, 3.01), (60, 3.00), (75, 3.04), (90, 2.79), (100, 1.02), (125, -0.05), (150, -0.16), (175, -0.05),
               (200, -0.08), (250, -0.07), (300, -0.17), (400, -0.40), (500, -0.44), (750, -0.46),
               (1000, -0.46))  # fmt: skip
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
    between the measured landings; past its last landing, 1 s, the 1 s value). None, a buy no claim could be found for:
    past 1 s."""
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


def bot_bought(row: Mapping[str, Any]) -> bool:
    """A first-or-nothing wallet bought the claim's coin, ahead of our buy or behind it."""
    return bool(row.get("bots_after_us") or row.get("bots_before_us"))


def grade(ms: Iterable[float | None], batch: int = BATCH, ahead: Iterable[bool] | None = None,
          bot: Iterable[bool] | None = None) -> dict[str, Any]:  # fmt: skip
    """The verdict on the first `batch` buys by the averaged value of their landings (`value_share`; None: a buy no claim
    could be found for, past 1 s): "full value" at three quarters or more of the front's value, "go" at a third or
    more, else "fail"; "so far" until there are `batch`. `close_call`: within 5 points of a mark, so 10 more claims
    decide. `find_out_why`: more than 3 at 3 s or later, which no plan survives. `ahead`, per buy (`ahead_in_block`):
    sizing up needs 7 of the batch (`enough_ahead`; None when not given). `bot`, per buy (`bot_bought`): T2's count
    also counts claims no bot bought on, so the claims a bot bought on are counted apart (`bot_bought`), and on how
    many of them ours was ahead (`ahead_of_bot`, which needs `ahead` too)."""
    vals = list(ms)[:batch]
    n = len(vals)
    share = sum(value_share(m) for m in vals) / n if n else None
    within = {k: sum(1 for m in vals if m is not None and m <= k) for k in (AIM_MS, FULL_MS, GO_MS)}
    late = sum(1 for m in vals if m is None or m >= LATE_MS)
    flags = list(ahead)[:batch] if ahead is not None else None
    n_ahead = sum(bool(f) for f in flags) if flags is not None else None
    enough = (n_ahead >= AHEAD_NEEDED) if n_ahead is not None else None
    bots = list(bot)[:batch] if bot is not None else None
    n_bot = sum(bool(b) for b in bots) if bots is not None else None
    n_ahead_bot = (sum(bool(a and b) for a, b in zip(flags, bots, strict=False))
                   if bots is not None and flags is not None else None)  # fmt: skip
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
    if n_bot is not None and verdict != "so far":
        words += f"; a claim bot bought on {n_bot} of the {n}"
        if n_ahead_bot is not None and n_bot:
            words += f"; ours was ahead of it on {n_ahead_bot}"
    return {"buys": n, "batch": batch, "value_share": share, "within_15ms": within[AIM_MS],
            "within_25ms": within[FULL_MS], "within_60ms": within[GO_MS], "late_3s": late,
            "ahead_in_claim_block": n_ahead, "enough_ahead": enough, "bot_bought": n_bot, "ahead_of_bot": n_ahead_bot,
            "verdict": verdict, "close_call": close, "find_out_why": late > 3, "words": words}  # fmt: skip


def grade_rows(rows: Iterable[Mapping[str, Any]], batch: int = BATCH) -> dict[str, Any]:
    """`grade` on `check_wallet`'s rows: their milliseconds and, per buy, T2's first condition and whether a claim bot
    bought."""
    rows = list(rows)
    return grade([r.get("ms") for r in rows], batch, [ahead_in_block(r) for r in rows], [bot_bought(r) for r in rows])


# -- a test of two tips: arms by a schedule, each graded on its own -----------------------------------------------------


def assign_arms(rows: Iterable[Mapping[str, Any]], schedule: Iterable[tuple[int, str]]) -> list[dict[str, Any]]:
    """Each buy in the arm whose start (unix seconds) is the latest at or before its time; a buy before the first start
    is in none (None). `schedule`: (start, name), an arm's name repeated at each switch back to it. New rows."""
    starts = sorted((int(t), str(name)) for t, name in schedule)
    out = []
    for r in rows:
        ts = r.get("ts")
        arm = None
        for t, name in starts:
            if ts is not None and t <= ts:
                arm = name
        out.append({**r, "arm": arm})
    return out


def _median_ms(rows: Sequence[Mapping[str, Any]]) -> float | None:
    """The middle landing, a buy no claim was found for counted as the latest."""
    if not rows:
        return None
    m = statistics.median([r["ms"] if r.get("ms") is not None else math.inf for r in rows])
    return None if math.isinf(m) else m


def _paid(r: Mapping[str, Any]) -> float:
    """SOL a buy paid to land: its priority fee, and its tip unless it failed (a failed transaction pays its fee only)."""
    b = r.get("bid") or {}
    return float(b.get("priority_sol") or 0.0) + (0.0 if r.get("failed") else float(b.get("tip_sol") or 0.0))


def against(first: Sequence[Mapping[str, Any]], other: Sequence[Mapping[str, Any]], batch: int = BATCH,
            name: str | None = None) -> dict[str, Any]:  # fmt: skip
    """`other`'s first `batch` buys set against `first`'s: the value their landings keep, as SOL a day of the plan to
    size up to (`sol_a_day`, VALUE_CURVE's front at 6.30), what each buy paid more to land (`paid_more_a_claim`), and
    the repo's tip rule (fees.py): once both have `batch` buys, `earlier` when Welch's z of the mean value kept is at
    or above the one-sided 80 % level, `later` when it is at or below minus that level (the first arm landed
    measurably earlier); None: too few buys yet."""
    a = [value_share(r.get("ms")) for r in first[:batch]]
    b = [value_share(r.get("ms")) for r in other[:batch]]
    out: dict[str, Any] = {"first": name, "buys": (len(a), len(b)), "sol_a_day": None, "paid_more_a_claim": None,
                           "z": None, "earlier": None, "later": None}  # fmt: skip
    if not a or not b:
        return out
    front = VALUE_CURVE[0][1]
    ma, mb = statistics.fmean(a), statistics.fmean(b)
    out["sol_a_day"] = round((mb - ma) * front, 3)
    out["paid_more_a_claim"] = round(statistics.fmean(_paid(r) for r in other[:batch])
                                     - statistics.fmean(_paid(r) for r in first[:batch]), 6)  # fmt: skip
    if len(a) < batch or len(b) < batch:
        return out
    se = math.sqrt(statistics.pvariance(a) / len(a) + statistics.pvariance(b) / len(b))
    z = (mb - ma) / se if se > 0 else (math.inf if mb > ma else -math.inf if mb < ma else 0.0)
    out.update(z=None if math.isinf(z) else round(z, 3), earlier=z >= Z_80, later=z <= -Z_80)
    return out


def grade_arms(rows: Iterable[Mapping[str, Any]], names: Iterable[str] | None = None,
               batch: int = BATCH) -> dict[str, dict[str, Any]]:  # fmt: skip
    """Each arm graded on its own (`grade_rows` on its buys), with how many of its first `batch` landed with a tip
    (`tipped`) and their middle landing (`median_ms`); each arm after the first set against the first (`against_first`,
    `against`). `names`: the arms in order, those with no buy yet included (default: as the rows first name them)."""
    rows = list(rows)
    order = list(dict.fromkeys(names if names is not None else (r["arm"] for r in rows if r.get("arm") is not None)))
    by = {a: [r for r in rows if r.get("arm") == a] for a in order}
    out = {}
    for i, a in enumerate(order):
        mine = by[a][:batch]
        out[a] = {**grade_rows(by[a], batch), "arm": a, "tipped": sum(1 for r in mine if (r.get("bid") or {}).get(
            "tip_sol")), "median_ms": _median_ms(mine),
            "against_first": against(by[order[0]], by[a], batch, order[0]) if i else None}  # fmt: skip
    return out


def render_arms(arms: Mapping[str, Mapping[str, Any]]) -> str:
    """One line an arm: its buys, how many landed with a tip, the middle landing, the value kept and the verdict, then
    against the first arm."""
    lines = []
    for a, g in arms.items():
        med = f"{g['median_ms']:.0f} ms" if g.get("median_ms") is not None else "-"
        kept = f", they keep {g['value_share']:.0%} of the front's value" if g.get("value_share") is not None else ""
        line = f"{a}: {g['buys']} buys, {g['tipped']} landed with a tip, median {med}{kept}: {g['words']}"
        vs = g.get("against_first")
        if vs and vs.get("sol_a_day") is not None:
            line += (f"; worth {vs['sol_a_day']:+.2f} SOL a day against {vs['first']} at 10 SOL a claim, paying "
                     f"{vs['paid_more_a_claim']:+.4g} SOL a claim more to land: ")  # fmt: skip
            z = f" (z {vs['z']:.1f})" if vs.get("z") is not None else ""
            line += ("too few buys to tell yet" if vs["earlier"] is None else "measurably earlier" + z
                     if vs["earlier"] else "measurably later" + z if vs.get("later") else "no measurable difference"
                     + z)  # fmt: skip
        lines.append(line)
    return "\n".join(lines)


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


def read_bid(tx: dict) -> dict[str, Any]:
    """What a landed transaction bid to land (txmeta's reading, exact): the priority fee (its fee above 5,000
    lamports a signature), the compute-unit limit and price (micro-lamports a unit) and the units it used, the tip and
    the relays it went to (`tip_to`, None for no tip), SOL sent to accounts no relay list names (`unlisted_sol`: a relay
    the repo does not list yet, or a fee), and whether it ran on a durable nonce. A failed transaction's tip was bid,
    not paid."""
    m = extract_tx_meta(tx)
    return {"priority_sol": m.priority_lamports / LAMPORTS, "cu_limit": m.cu_limit, "cu_price": m.cu_price,
            "cu_used": m.cu_consumed, "tip_sol": m.tip_lamports / LAMPORTS,
            "tip_to": "+".join(sorted({t["service"] for t in m.tips})) or None,
            "unlisted_sol": sum(t["lamports"] for t in m.transfers) / LAMPORTS, "nonce": m.nonce}  # fmt: skip


# -- the chain ----------------------------------------------------------------------------------------------------------


async def _leader(rpc, slot: int, leaders: dict[int, str | None]) -> str | None:
    """The validator that led `slot` (each asked for once); None when the node no longer holds that epoch's schedule."""
    if slot not in leaders:
        try:
            got = await rpc.get_slot_leaders(slot, 1)
        except RpcError:
            got = []
        leaders[slot] = got[0] if got else None
    return leaders[slot]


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
                blocks: dict[int, list[str] | None]) -> tuple[list[str], list[str], dict[str, dict]]:  # fmt: skip
    """The first-or-nothing wallets whose first buy of the coin after the claim came behind ours, those ahead, and the
    bid each of those buys landed with."""
    after, before, bids = [], [], {}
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
            bids[w] = read_bid(tx)
            break
    return after, before, bids


def _slot_ms(ts: int | None) -> float:
    month = datetime.fromtimestamp(ts, UTC).strftime("%Y-%m") if ts else datetime.now(UTC).strftime("%Y-%m")
    return slot_seconds(month) * 1000


async def _one(rpc, row: dict, fill: dict, bid: dict | None, auth: list[dict], blocks: dict, leaders: dict,
               slot_ms: float | None, lookback_slots: int) -> dict[str, Any]:  # fmt: skip
    out = {"sig": fill["sig"], "ts": fill["ts"], "slot": fill["slot"], "index": None, "block_txs": None,
           "mint": fill["mint"], "sol": fill["sol"], "failed": fill["failed"], "claim": None, "ms": None, "class": "F",
           "bots_after_us": [], "bots_before_us": [], "bid": bid, "leader": None, "bot_bids": {},
           "note": None}  # fmt: skip
    our_slot = int(fill["slot"])
    out["leader"] = await _leader(rpc, our_slot, leaders)
    unlisted = ([(f"{bid['unlisted_sol']:.4g} SOL went to an account no relay list names (a relay the repo does not "
                  "list yet, or a fee)")] if bid and bid.get("unlisted_sol") else [])  # fmt: skip

    def finish(*notes: str) -> dict[str, Any]:
        out["note"] = "; ".join([*notes, *unlisted]) or None
        return out

    our_ix, our_n = await _place(rpc, row, blocks)
    out.update(index=our_ix, block_txs=our_n)
    if our_ix is None or not our_n:
        return finish("our buy's place in its block could not be read")
    near = []
    for a in sorted((a for a in auth if our_slot - lookback_slots <= a["slot"] <= our_slot),
                    key=lambda a: (a["slot"], a.get("transactionIndex") or 0), reverse=True):  # fmt: skip
        ix, n = await _place(rpc, a, blocks)
        if ix is None or not n or (a["slot"] == our_slot and ix >= our_ix):
            continue
        near.append((a, ix, n))
    near.sort(key=lambda x: (x[0]["slot"], x[1]), reverse=True)  # nearest first
    if not near:
        return finish(f"no claim in the {lookback_slots} slots before it: later than about "
                      f"{lookback_slots * (slot_ms or _slot_ms(fill['ts'])) / 1000:.0f} s after its claim, or no "
                      "claim buy")  # fmt: skip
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
        return finish("the claims before it could not be read")
    ms = ms_after_claim(int(a["slot"]), ix, n, our_slot, our_ix, our_n, slot_ms or _slot_ms(c["ts"] or fill["ts"]))
    after, before, bot_bids = await _bots(rpc, fill["mint"], int(a["slot"]), int(c["ts"] or fill["ts"] or 0),
                                          (our_slot, our_ix), blocks)  # fmt: skip
    notes = []
    if not hist["linked"]:
        notes.append("the claim is not tied to the coin (no payout of its fees to the claim's address was found): "
                     "placed behind the nearest claim")  # fmt: skip
    if hist["first"] is False:
        notes.append("not the user's first claim")
    elif hist["first"] is None:
        notes.append("whether it was the user's first claim is not known (its history was not read to the start)")
    out.update(claim={**c, "slot": int(a["slot"]), "index": ix, "block_txs": n, **hist}, ms=ms,
               bots_after_us=after, bots_before_us=before, bot_bids=bot_bids)  # fmt: skip
    out["class"] = landing_class(int(a["slot"]), our_slot, ms)
    return finish(*notes)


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
            buys.append((s, fill, read_bid(tx)))
    if not buys:
        return []
    first_ts = min(int(f["ts"] or since_ts) for _, f, _b in buys)
    auth = [a for a in await CL.wallet_signatures(rpc, CLAIM_AUTHORITY, first_ts - LOOKBACK_SECS, AUTH_PAGES)
            if a.get("err") is None and a.get("signature")]  # fmt: skip
    blocks: dict[int, list[str] | None] = {}
    leaders: dict[int, str | None] = {}
    return [await _one(rpc, s, fill, bid, auth, blocks, leaders, slot_ms, lookback_slots)
            for s, fill, bid in sorted(buys, key=lambda x: (x[1]["slot"], x[1]["sig"]))]  # fmt: skip


# -- the table ----------------------------------------------------------------------------------------------------------


def render(rows: list[dict[str, Any]], verdict: Mapping[str, Any]) -> str:
    """One line a buy (with the tip it landed with, and its arm when the rows have arms), then the verdict."""
    head = (f"{'buy (UTC)':19} {'coin':9} {'claim SOL':>9} {'claim slot:place/txs':>24} {'our slot:place/txs':>24} "
            f"{'ms':>7} {'class':5} {'tip':16} {'claim bot'}")  # fmt: skip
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
        b = r.get("bid") or {}
        tip = f"{b['tip_sol']:g} {b['tip_to']}" if b.get("tip_sol") else "none" if b else "-"
        arm = f"  [{r['arm']}]" if r.get("arm") else ""
        lines.append(f"{when:19} {r['mint'][:8] + '…':9} {sol:>9} {claim_at:>24} {ours:>24} {ms:>7} {r['class']:5} "
                     f"{tip:16} {bot}" + (" (failed)" if r["failed"] else "") + arm
                     + (f"\n    {r['note']}" if r["note"] else ""))  # fmt: skip
    v = verdict
    kept = f"; they keep {v['value_share']:.0%} of the front's value" if v.get("value_share") is not None else ""
    lines.append(f"{v['within_15ms']} within 15 ms, {v['within_25ms']} within 25 ms, {v['within_60ms']} within 60 ms, "
                 f"{v['late_3s']} at 3 s or later, of {v['buys']}{kept}: {v['words']}")  # fmt: skip
    return "\n".join(lines)
