"""The book's small state, kept in the store's coverage table: the day's accounting and the last run."""

from __future__ import annotations

import time
from collections.abc import Iterable
from typing import Any

from ..measure.attribution import known_result_sol
from ..store import Store

DAY_KEY = "book:day"
LAST_RUN_KEY = "book:last_run"
# the wallets (first six characters) the book's own snipers that can still buy copied at its last reading of OKTech
# (policy.buying_book_wallets), and when it read them: {"ts", "w6"}. The qualify stage keeps a wallet the book armed
# before the 7 Nov verdict rules only while it is in here (qualify/gates.keep_armed).
COPYING_KEY = "book:copying"
# The book reads OKTech every 5 minutes; a reading older than this says nothing about now.
COPYING_MAX_AGE_SECS = 3600
# The wallets the owner dropped with `snipetech book drop`, and when: {wallet: ts}. The drop also bans the wallet, which
# verdict mode reads; a ban can be discovery's own too (platform and labelled wallets, flagged bots and exchanges), so
# copylist mode reads this record alone (book/run._copylist_inputs: the copy list's paper scored the list with those).
OWNER_DROPS_KEY = "book:owner_drops"


def record_owner_drop(store: Store, wallet: str, now: float) -> dict[str, int]:
    """Add `wallet` to the owner's drops (OWNER_DROPS_KEY), beside those already there."""
    rec = {**(store.coverage(OWNER_DROPS_KEY) or {}), str(wallet): int(now)}
    store.set_coverage(OWNER_DROPS_KEY, rec)
    return rec


def owner_drops(store: Store) -> set[str]:
    """The wallets the owner dropped (OWNER_DROPS_KEY)."""
    return set(store.coverage(OWNER_DROPS_KEY) or {})


def record_copying(store: Store, w6: Iterable[str], now: float) -> dict[str, Any]:
    """Keep the book's reading of which wallets its snipers still buy for (COPYING_KEY)."""
    rec = {"ts": int(now), "w6": sorted({str(x) for x in w6})}
    store.set_coverage(COPYING_KEY, rec)
    return rec


def copying_now(store: Store, now: float, max_age: float = COPYING_MAX_AGE_SECS) -> set[str] | None:
    """The wallets (first six characters) a book sniper still bought for at the book's last reading of OKTech, or None
    when there is no reading from the last `max_age` seconds (the book has not run since an update, or OKTech has not
    answered): then nobody knows."""
    try:
        rec = store.coverage(COPYING_KEY) or {}
    except Exception:  # noqa: BLE001 - nothing readable: nobody knows
        return None
    ts = rec.get("ts")
    if ts is None or float(now) - float(ts) > max_age:
        return None
    return {str(x) for x in rec.get("w6") or []}


def _realised(fills: list[dict]) -> float:
    # each sell's whole result: its failed duplicate sends (twin_fee_sol, measure) are part of what it cost, once; a sell
    # measure could not pair (its buy not on the tape) still costs its duplicates (review of 8 Nov)
    return round(sum(known_result_sol(f) for f in fills if f.get("side") == "sell"), 6)


def realised_today(store: Store, wallet: str, now: float) -> float:
    """The round trips closed since 00:00 UTC, in SOL: each sell's result from `fills` (the measure stage pairs it with
    the buys it closed, whenever they were made, real fees included) less its failed duplicate sends; a sell with no
    buy on record counts its failed duplicate sends alone. Only the bot's own trades are in it (measure/ours.py: the
    owner's hand trades in the same wallet are not; 22 Nov 02:45 they tripped the day stop), so a deposit or a
    withdrawal never moves it either (the wallet-wide guard's day stop rests on it). The sales that close our own
    buyer's buys count too (measure/ours.own_buy_sigs: `snipetech buy`, whose fees are no sniper's)."""
    from ..measure.ours import bot_sells, own_buy_sigs

    rows = store.fills(wallet=wallet, since_ts=int(now // 86400) * 86400, side="sell", limit=100_000)
    return _realised(bot_sells(store, rows, own=own_buy_sigs(store, wallet)))


def day_accounting(store: Store, wallet: str, now: float, equity_now: float | None = None) -> dict[str, Any]:
    """Realised result and risk used since 00:00 UTC from `fills`; the day's starting equity is fixed on the first call."""
    from ..measure.ours import bot_buy, bot_sells, fee_marks

    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    day_start = int(now // 86400) * 86400
    fills = store.fills(wallet=wallet, since_ts=day_start, limit=100_000)
    marks = fee_marks(store)  # the bot's own trades only (measure/ours.py), never the owner's hand trades
    realised = _realised(bot_sells(store, fills, marks))
    risk = round(sum(float(f.get("sol") or 0.0) for f in fills if f.get("side") == "buy" and bot_buy(f, marks)), 6)
    rec = store.coverage(DAY_KEY)
    if rec.get("day") != day:
        rec = {"day": day, "equity_at_day_start": equity_now}
        store.set_coverage(DAY_KEY, rec)
    elif rec.get("equity_at_day_start") is None and equity_now is not None:
        rec["equity_at_day_start"] = equity_now
        store.set_coverage(DAY_KEY, rec)
    return {
        "day": day,
        "realised_sol": realised,
        "risk_used_sol": risk,
        "equity_at_day_start": rec.get("equity_at_day_start"),
    }


def record_run(store: Store, plan, dry: bool, now: float, **extra: Any) -> dict[str, Any]:
    actions = plan["actions"] if isinstance(plan, dict) else plan.actions
    kill = plan.get("kill_reason") if isinstance(plan, dict) else plan.kill_reason
    counts: dict[str, int] = {}
    for a in actions:
        k = a["kind"] if isinstance(a, dict) else a.kind
        counts[k] = counts.get(k, 0) + 1
    rec = {"ts": int(now), "dry": bool(dry), "kill_reason": kill, "actions": counts} | extra
    store.set_coverage(LAST_RUN_KEY, rec)
    return rec


def last_run_line(store: Store, now: float | None = None) -> str:
    """What the book saw on its last run, in one line for /book status: halted and why, no wallet above the bar (and
    the best one it has), or how many wallets it copies and what it did. A copylist run (its record holds `list_day`)
    has no bar: the line names the copy list's traders and the list's day, or says there was no list to trade."""
    import time as _time

    rec = store.coverage(LAST_RUN_KEY) or {}
    if not rec.get("ts"):
        return "the book has not run yet"
    when = _time.strftime("%H:%M UTC", _time.gmtime(int(rec["ts"])))
    if now is not None:
        age = max(0.0, float(now) - float(rec["ts"]))
        when += f" ({int(age // 60)} min ago)" if age < 90 * 60 else f" ({age / 3600:.0f} h ago)"
    if rec.get("kill_reason"):
        return f"last run {when}: halted: {rec['kill_reason']}"
    stale = int(rec.get("stale") or 0)
    wait = f"; {stale} qualified by the old lab wait for a re-qualify" if stale else ""
    ranked = rec.get("ranked")
    n = ranked if ranked is not None else "?"
    copylist = "list_day" in rec
    if copylist:
        whom = f"{n} trader(s) from the copy list of {rec['list_day']}" if rec["list_day"] else "no copy list to trade"
    else:
        whom = f"{n} wallet(s) above the bar"
    if ranked == 0 and not copylist:
        best = rec.get("best") or {}
        tail = (
            f" (best {str(best.get('wallet'))[:6]}… at {float(best['score']):g})"
            if best.get("score") is not None
            else " (none qualified yet)"
        )
        return f"last run {when}: no qualified wallet scores at least the bar{tail}{wait}"
    did = ", ".join(f"{k} {v}" for k, v in sorted((rec.get("actions") or {}).items())) or "nothing to change"
    waiting = int(rec.get("waiting") or 0)
    if waiting and not rec.get("dry"):  # the owner asks (/book status): said plainly, with the reason
        from ..positions import BUY_NATIVE_SOL

        fill, need = rec.get("waiting_fill"), rec.get("waiting_need")
        size = f"a {float(fill):g} SOL buy" if fill else "a buy"
        if fill and need:  # what one copy needs in plain SOL, beside what OKTech wraps from it (review of book#6)
            wrap = float(need) - float(fill) - BUY_NATIVE_SOL
            size += (f" (one copy needs {float(need):.3f} SOL of plain SOL: the buy, about {BUY_NATIVE_SOL:g} SOL "
                     "for its costs" + (f", and the {wrap:.3f} SOL OKTech wraps from it to keep beside a running "
                                        "sniper)" if wrap > 0.0005 else ")"))  # fmt: skip
        armed = rec.get("armed")
        none = "none armed" if not armed else f"{armed} armed, {waiting} not"
        return (f"last run {when}: {whom}, {none}: the wallet cannot pay {size}, so no sniper is made until it can "
                f"({did}){wait}")  # fmt: skip
    return f"last run {when}: {whom}, {'dry' if rec.get('dry') else 'live'}: {did}{wait}"
