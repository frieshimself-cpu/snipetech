"""`book run`: gather → plan → in dry mode write what it would do, in live mode execute through the Service's OKTech
calls (stop → retire → delete the ended → create → start), one Telegram line per action. Dry is the default and is forced under a kill
reason. A retire stops and deletes a sniper that made its relied-on buy while the wallet holds nothing, and the same
run creates its replacement."""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from ..config import Config
from ..copylist import store as copylist_store
from ..oktech import validate_exit
from ..operator import risk_guard
from ..operator.notify import Notifier, from_env
from ..operator.paths import OperatorPaths
from ..operator.snapshot import rpc_balances
from ..operator.tools import NoteSink
from ..positions import SPENT_STATUSES, curve_plain_need, is_active
from ..qualify.non_coin import NON_COIN_REASON, non_coin_traders
from .copylist import (
    COPYLIST_ARM,
    COPYLIST_SOURCE,
    book_rows,
    dropped_traders,
    latest_listing,
    list_file,
    trader_links,
    window_short,
)
from .policy import (
    BOOK_NAME_RE,
    BUYING_STATUSES,
    CANNOT_PAY,
    COPYLIST_EXIT,
    GUARD_KILL,
    ONE_SNIPER,
    WAITS_FOR_MONEY,
    BookInputs,
    BookPlan,
    ExitChoice,
    arm_bid,
    buying_book_wallets,
    copied_leaders,
    pause_applies,
    plan_book,
)
from .state import day_accounting, owner_drops, record_copying, record_run
from .switch import book_live, book_stops, book_switch, book_switched_at, effective_min_score
from .watch import watch_pass, watched_within


def _qualified(store) -> list[dict]:
    """Qualified verdicts of wallets that are not banned (a wallet banned after it qualified keeps its verdict)."""
    banned = {r["wallet"] for r in store.candidates(status="banned", limit=1_000_000)}
    return [v for v in store.latest_verdicts("qualified") if v.get("wallet") not in banned]


def _bookable(store) -> list[dict]:
    """Qualified wallets the book may copy: only verdicts the lab wrote since it simulates the live sniper (they carry
    a copy plan). The older lab rated 2YDn at +0.0146 SOL a trade and it lost 5 of 5 live copies, so its verdicts wait
    for a re-qualify (store.candidates makes them due at once)."""
    return [v for v in _qualified(store) if v.get("copy_plan")]


def _watch(cfg: Config, store, notifier: Notifier, notes: NoteSink, wallet: str, holdings: list[dict] | None,
           tasks: list[dict] | None, now: float) -> None:  # fmt: skip
    """The unmanaged-coin watch at the end of the run, unless the one-minute pass watched in the last 3 minutes. It
    only reports (book/watch.py never sells) and a failure never breaks the book."""
    try:
        if not watched_within(OperatorPaths(Path(cfg.storage.db_path).resolve().parent), now):
            watch_pass(cfg, store, notifier, wallet, list(holdings or []), tasks, now, notes=notes)
    except Exception as exc:  # noqa: BLE001
        notes.write(f"book: the unsold-coin watch failed: {type(exc).__name__}: {str(exc)[:120]}", "info")


def _other_copies(store, tasks: list[dict]) -> set[str]:
    """The leaders an active sniper that is not the book's already copies (OKTech buys once per signal per wallet, so
    a book sniper on the same leader would only add failed sells and crossed exits). OKTech's task documents carry no
    config: what a task copies comes from our own record of it; a task made in the OKTech app is unknown here."""
    local = {r["id"]: r for r in store.oktech_snipers(active=False)}
    out: set[str] = set()
    for t in tasks:
        if not is_active(t.get("status")) or BOOK_NAME_RE.match(str(t.get("name") or "")):
            continue
        out |= copied_leaders(local.get(t.get("id")) or {"kind": t.get("kind"), "source": t.get("source")})
    return out


# A sniper's leader is read for its ties this long after the sniper was removed. 19 Nov (a review): the clean-up
# deletes ended snipers, and a wallet that no longer qualifies was read only while OKTech listed a sniper of it. Where
# its record was the one tie between two qualified wallets, the delete untied them: two snipers on one signal.
ACTOR_MEMORY_SECS = 14 * 86400


def _actor_links(store, qualified: list[dict], tasks: list[dict], twins: bool = False,
                 now: float | None = None) -> dict[str, list[str]]:  # fmt: skip
    """Which wallets buy together, for the policy (BookInputs.actors): what qualify kept in each wallet's record
    (qualify/one_actor.py: its companions, the wallets it was chosen over, the one it yields to), for the qualified
    wallets and for the leaders our own records name for a sniper OKTech still lists (its tasks carry no config) or
    that was removed in the last ACTOR_MEMORY_SECS (`now`: when that is counted from; None reads the listed alone).
    A wallet whose record ties it to nobody is left out; no record at all says nothing, and the book then books that
    wallet by itself, as before 13 Nov. `twins`: the wallets each record names its twins instead
    (BookInputs.twins; one_actor.twin_links), which the first reading leaves out."""
    from ..qualify.one_actor import actor_block, actor_links, twin_links

    local = {r["id"]: r for r in store.oktech_snipers(active=False)}
    leaders = {w for t in tasks for w in copied_leaders(local.get(t.get("id")) or {})}
    if now is not None:
        leaders |= {w for r in local.values() if (r.get("removed_at") or 0) >= now - ACTOR_MEMORY_SECS
                    for w in copied_leaders(r)}  # fmt: skip
    out: dict[str, list[str]] = {}
    for w in dict.fromkeys([*(str(v["wallet"]) for v in qualified if v.get("wallet")), *sorted(leaders)]):
        links = (twin_links if twins else actor_links)(actor_block(store, w)) - {w}
        if links:
            out[w] = sorted(links)
    return out


def _bought_by_us(store, wallet: str, mint: str, marks: dict | None = None) -> bool:
    """Whether a buy of ours explains holding `mint`: a buy of the bot's by the wallet on the tape, or a buy fill of
    the bot's in the wallet (measure/ours.py: the fees a sniper of ours pays, a sniper the measure stage tied it to,
    fees nobody recorded, or at other fees a copy's shape: right behind a followed wallet's buy of the coin AND at the
    size a sniper that follows that wallet buys at; a copied wallet named on a fill says nothing alone; `marks`:
    fee_marks, read here when not given). The owner's own buy at other fees explains nothing (22 Nov audit: three hand
    buys of one coin held every book sniper armed beside it). Each buy goes to that rule with its signature, coin and
    place (`_tape_buy`), not its fees alone, and the rule reads what it lacks by that signature (the size off the
    tape, a fill's row whole), so that whatever else the rule tells a buy of ours by is asked here too. Any read that
    fails counts as ours (the coin then keeps equity unknown, as before)."""
    from ..measure.ours import bot_buy, bot_tape_buy, fee_marks

    if not mint or mint == "unknown":
        return True
    try:
        marks = fee_marks(store) if marks is None else marks
        for row in store._q("SELECT sig, slot, pos, ts, priority, tip FROM trades WHERE mint=? AND user=? "
                            "AND is_buy=1", (mint, wallet)):  # fmt: skip
            if bot_tape_buy(_tape_buy(mint, *row), marks):
                return True
        rows = store._q("SELECT sig, sniper_id, wallet_copied, priority_lamports, tip_lamports FROM fills "
                        "WHERE wallet=? AND mint=? AND side='buy'", (wallet, mint))  # fmt: skip
        return any(bot_buy({"sig": g, "mint": mint, "sniper_id": s, "wallet_copied": c, "priority_lamports": p,
                            "tip_lamports": t}, marks) for g, s, c, p, t in rows)  # fmt: skip
    except Exception:  # noqa: BLE001
        return True


def _tape_buy(mint: str, sig, slot, pos, ts, priority, tip):
    """A buy on the tape as measure/ours.bot_tape_buy reads one: its fees, and its signature, coin and place in the
    block. The fees alone left a copy that paid a pair no payload on record names (OKTech varies what it pays: 22 Nov
    00:19 a copy went out without its tip) the owner's own to every reader here, though the rule can tell such a copy by
    where it stands behind the copied wallet's buy (second round of the 22 Nov audit)."""
    from types import SimpleNamespace

    return SimpleNamespace(sig=sig, mint=mint, slot=slot, pos=pos, ts=ts, priority=priority, tip=tip)


STRAY_AFTER_SECS = 600  # a coin no buy of ours explains, seen this long: no tape lag can explain it either


def _strays(store, wallet: str, holdings: list[dict] | None, paths: OperatorPaths, now: float) -> set[str]:
    """Coins in the wallet that no buy of ours explains (an airdrop, the owner's own trade in another app or by hand
    in this wallet) and that the unsold-coin watch first saw STRAY_AFTER_SECS ago or more: no sniper of ours holds
    them, so they never keep a spent sniper from being replaced (8 Nov: a dust airdrop held every replacement for
    hours), nor a book sniper armed under a kill, nor the clean-up waiting. A coin seen just now may be a buy the tape
    has not caught up with, and still counts as held. So does one the measure stage has not run past since it showed:
    our copy into a coin the tape does not hold (an older PumpSwap coin) is on record only in that stage's fills, and
    while it stood still such a copy, held ten minutes, was a stray whose sniper a kill stopped (second round of the
    22 Nov audit). With no record of that stage at all (it never ran) the ten minutes decide alone, as before."""
    from ..measure.ours import fee_marks
    from .watch import _load, _measured_at

    seen = (_load(paths).get("first_seen") or {}) if holdings else {}
    marks = fee_marks(store) if holdings else None
    measured = _measured_at(store) if holdings else None
    out: set[str] = set()
    for h in holdings or []:
        m = str(h.get("mint") or "")
        t = seen.get(m)
        if not m or t is None or now - float(t) < STRAY_AFTER_SECS:
            continue
        if measured is not None and measured < float(t):
            continue  # the fills cannot hold its buy yet
        if not _bought_by_us(store, wallet, m, marks):
            out.add(m)
    return out


def _owners_coins(store, wallet: str, held: list[dict] | None) -> set[str]:
    """The coins among `held` (the wallet's coins as just read, each row with its `raw` amount) that are the owner's own
    beyond doubt (measure/ours.owner_coins: every buy of the coin by the wallet since its last sale of it paid fees no
    sniper of ours pays, and those buys explain all the wallet holds of it). No sniper on record holds them, so they
    keep no book sniper armed under a kill and hold back no retire and no clean-up: the rule /stop got on 22 Nov
    (operator/commands._not_ours). `_strays` alone kept such a coin a holding whenever the bot had ever bought it (a
    copy sold yesterday, the owner's hand buy today), and for ten minutes otherwise. Each reading of the wallet is
    weighed on its own amounts: more of the coin than the owner's buys explain may be a buy of ours not written yet.
    None when the records cannot be read: each coin may be ours."""
    from ..measure.ours import fee_marks, owner_coins

    if store is None or not held:
        return set()
    try:
        return set(owner_coins(store, wallet, held, fee_marks(store)))
    except Exception:  # noqa: BLE001 - not known: each coin may be ours
        return set()


def _no_fee_record(svc, snipers: list[dict]) -> set[str]:
    """The book's snipers among `snipers` (OKTech's tasks) the bot holds no fee record of (no payload of theirs on
    record names a priority: operator/commands._unrecorded, as /stop asks). The owner's coins are told by the fees of
    the snipers on record, so one of these may have bought a coin read as the owner's: it is never stopped, retired or
    deleted beside one. Every one when it cannot be told."""
    mine = [t for t in snipers if t.get("id") is not None and BOOK_NAME_RE.match(str(t.get("name") or ""))]
    try:
        from ..operator.commands import _unrecorded

        return set(_unrecorded(svc, mine))
    except Exception:  # noqa: BLE001 - not known: each may have bought it
        return {str(t["id"]) for t in mine}


CREATED_GRACE_SECS = 60  # our clock against block time: a buy just before the recorded creation can still be its own


def _alive(rec: dict, ts: float) -> bool:
    born, gone = rec.get("created_at"), rec.get("removed_at")
    return born is not None and float(born) <= ts and (gone is None or ts <= float(gone))


def _buys_by_sniper(store, wallet: str, tasks: list[dict]) -> dict[str, int]:
    """Buys each book sniper that can still buy (running, starting, idle) has made, read from the tape rather than
    from fills, which lag by minutes. It counts high on purpose: our wallet's buys since the sniper was made (a minute
    of clock grace) in coins its leader bought before us, plus every buy of ours that no leader we copy explains (the
    leader's own buy failed, or the tape missed it). Counting high only replaces a sniper early; counting low relies
    on the buy that uses up OKTech's cap. A buy from before the sniper existed, while another of our snipers on that
    leader was alive, is that one's (a replacement never inherits its predecessor's buy). A sniper without our own
    record of it (when it was made, what it copies) is not counted, so it is never retired. A buy at fees no sniper of
    ours pays is the owner's own (measure/ours.bot_tape_buy) and is no sniper's (22 Nov audit: counted for every book
    sniper, one hand buy would have retired them all)."""
    local = {r["id"]: r for r in store.oktech_snipers(active=False)}
    mine: list[tuple[str, str, float]] = []
    for t in tasks:
        book = BOOK_NAME_RE.match(str(t.get("name") or ""))
        if not book or str(t.get("status")) not in ("running", "starting", "idle"):
            continue
        rec = local.get(t.get("id")) or {}
        leaders = sorted(copied_leaders(rec))
        if leaders and rec.get("created_at") is not None:
            mine.append((str(t["id"]), leaders[0], float(rec["created_at"])))
    if not mine:
        return {}
    buys = _bot_buys(store, wallet, min(born for _, _, born in mine) - CREATED_GRACE_SECS)
    every_leader = sorted({ld for r in local.values() for ld in copied_leaders(r)})

    def leaders_before(mint: str, slot: int, pos: int) -> set[str]:
        if not every_leader:
            return set()
        rows = store._q(f"SELECT DISTINCT user FROM trades WHERE mint=? AND is_buy=1 AND user IN ({','.join('?' * len(every_leader))}) "
                        "AND (slot<? OR (slot=? AND pos<?))", (mint, *every_leader, slot, slot, pos))  # fmt: skip
        return {r[0] for r in rows}

    before = {sig: leaders_before(mint, slot, pos) for sig, mint, slot, pos, _ts in buys}
    out: dict[str, int] = {}
    for sid, leader, born in mine:
        others = [r for r in local.values() if r["id"] != sid and leader in copied_leaders(r)]
        n = 0
        for sig, _mint, _slot, _pos, ts in buys:
            if ts < born - CREATED_GRACE_SECS or (ts < born and any(_alive(o, ts) for o in others)):
                continue
            explained_by = before[sig]
            n += leader in explained_by or not explained_by
        out[sid] = n
    return out


def _bot_buys(store, wallet: str, since: float) -> list[tuple[str, str, int, int, int]]:
    """The bot's buys by `wallet` on the tape since `since`, in block order: (signature, coin, slot, place, time). A
    buy at fees no sniper of ours pays is the owner's own and is left out (measure/ours.bot_tape_buy); a send OKTech
    made without its tip is ours."""
    from ..measure.ours import bot_tape_buy, fee_marks

    marks = fee_marks(store)
    return [(sig, mint, slot, pos, ts) for sig, mint, slot, pos, ts, priority, tip in
            store._q("SELECT DISTINCT sig, mint, slot, pos, ts, priority, tip FROM trades WHERE user=? AND is_buy=1 "
                     "AND ts>=? ORDER BY slot, pos", (wallet, int(since)))
            if bot_tape_buy(_tape_buy(mint, sig, slot, pos, ts, priority, tip), marks)]  # fmt: skip


NOT_CHECKED = "[book] OKTech's buying wallet cannot be checked"


def _oktech_wallet_problem(status: Any, cfg: Config) -> str | None:
    """Why the book cannot tell that OKTech's snipers buy from the wallet it means, or None: OKTech must list a wallet
    under the name the book's creates give (`[oktech] wallet`, else SNIPER). OKTech's answer (service.oktech_status)
    names its wallets by name alone, and no answer of its /wallets on record carries an address, so the name is all
    that is checked against it: not that the wallet is [operator] wallet."""
    name = cfg.oktech.wallet or "SNIPER"
    wallets = status.get("wallets") if isinstance(status, dict) else None
    if not isinstance(wallets, list):
        return "OKTech's answer names no wallets"
    if name not in {str(w) for w in wallets}:
        return f"OKTech has no wallet named {name}"
    return None


TEST_ENDED = "[book] the copy list's test ended itself"
CANNOT_END = "[book] the copy list's test cannot end itself"
NOT_COUNTED = "[book] the copy list's test could not count its buys"


def _test_ended(cfg: Config, store, wallet: str, paths: OperatorPaths, notes: NoteSink, notifier, now: float) -> bool:
    """[book] copylist_stop_after_buys (0: never), in a live copylist run: the copy list's test ends itself. Once the
    bot's buys on the tape since the book was switched on (`book_switched_at`) reach that many, the run switches the
    book off, tells the owner, and goes on as a run of a book that is off: it stops the snipers that hold nothing,
    keeps every one beside a coin, and makes and starts nothing. The buys are read as `_buys_by_sniper` reads them
    (`_bot_buys`): a send OKTech made without its tip counts, the owner's own buy at fees no sniper of ours pays does
    not, and so does a buy of any sniper of ours (counting high ends the test early, never late). A book on through
    `[book] enabled = true` cannot switch itself off: a note says so once a day, and nothing is counted. True when
    this run switched the book off."""
    cap = int(cfg.book.copylist_stop_after_buys or 0)
    if cap <= 0:
        return False
    if cfg.book.enabled:
        _note_daily(notes, notifier, CANNOT_END, f"{CANNOT_END}: [book] enabled = true in the server's config file "
                    f"keeps the book on, so its copylist_stop_after_buys = {cap} switches nothing off; whoever started "
                    "the test ends it (/stop halts everything now; for good, that line set to false over SSH)",
                    now, True)  # fmt: skip
        return False
    since = book_switched_at(paths)
    if since is None:  # no switch file: no moment to count from (a run told to be live while the book is off)
        return False
    try:
        n = len({b[0] for b in _bot_buys(store, wallet, since)})
    except Exception as exc:  # noqa: BLE001 - not counted: the test goes on this run
        _note_daily(notes, notifier, NOT_COUNTED, f"{NOT_COUNTED} on the tape ({type(exc).__name__}): it goes on "
                    "until a run can", now, True)  # fmt: skip
        return False
    if n < cap:
        return False
    when = time.strftime("%d %b %H:%M UTC", time.gmtime(since))
    line = (f"{TEST_ENDED}: {n} buys since the book was switched on ({when}) reached its {cap} ([book] "
            "copylist_stop_after_buys), so the book switched itself off. It makes and starts no sniper now and stops "
            "its snipers that hold nothing; while the wallet holds any coin, every book sniper keeps running (each "
            f"can still buy up to {cfg.book.max_buys_per_sniper}) until the coin is sold. `book on` starts a new "
            "test, counted from then")  # fmt: skip
    try:
        still_on = book_switch(paths, False, by=f"book: the copy list's test ended at {n} buys")
    except OSError as exc:
        still_on, line = True, f"{line} ({type(exc).__name__})"
    if still_on:  # this run acts as off all the same; the next one reads the switch again
        _note_daily(notes, notifier, TEST_ENDED, f"{line}. The switch file could not be removed: send `book off`",
                    now, True)  # fmt: skip
    else:
        notifier.send(notes.write(line, "decision"))
    return True


PAUSED_KEY = "book:paused"  # wallets paused on their live losses: wallet -> reason, ts, lab_version, [book] source
TAPE_SETTLE_SECS = 60  # any buy of ours this recent counts as holding (the sniper's leader is active right now)
TAPE_OPEN_SECS = 600  # an unsold buy of ours this recent counts as holding; older ones the wallet read sees by itself
TAPE_STALE_SECS = 120  # the tape further behind than this: no new sniper, start or replacement


def _tape_holding(store, wallet: str, now: float) -> bool:
    """The tape (our own recorder, seconds ahead of the wallet read) shows a buy of ours in the last minute, or one in
    the last 10 minutes it has not seen sold: count it as holding, so no sniper is stopped or retired on a stale read."""
    rows = store._q("SELECT mint, is_buy, base, ts FROM trades WHERE user=? AND ts>=? ORDER BY slot, pos",
                    (wallet, int(now - TAPE_OPEN_SECS)))  # fmt: skip
    bought: dict[str, float] = {}
    sold: dict[str, float] = {}
    for mint, is_buy, base, ts in rows:
        if is_buy:
            if ts >= now - TAPE_SETTLE_SECS:
                return True
            bought[mint] = bought.get(mint, 0.0) + float(base or 0)
        else:
            sold[mint] = sold.get(mint, 0.0) + float(base or 0)
    return any(b > 0 and sold.get(m, 0.0) < 0.99 * b for m, b in bought.items())


def _tape_age(store, now: float) -> float | None:
    """Seconds since the newest trade on the tape; None for an empty tape (a fresh install)."""
    row = store._q("SELECT MAX(ts) FROM trades")
    return None if not row or row[0][0] is None else max(0.0, float(now) - float(row[0][0]))


class BookBusy(RuntimeError):
    pass


@contextlib.contextmanager
def book_lock(data_dir: str | Path):
    """One book run at a time (the 5-minute timer and a run started by hand): two overlapping runs could each make a
    sniper for the same leader."""
    p = Path(data_dir) / "operator" / "book.lock"
    p.parent.mkdir(parents=True, exist_ok=True)
    fh = open(p, "a+")  # noqa: SIM115 - held for the whole run
    try:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise BookBusy("another book run is in progress") from None
        yield
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(fh, fcntl.LOCK_UN)
        fh.close()


def _floor(b, a) -> float:
    """The smallest leader buy a new sniper copies: the wallet's own floor from its verdict (its opening buys, not its
    top-ups), never below [book] min_copy_sol. On the copy list's arm, the list's floor exactly (the plan's, from
    [book] copylist_min_leader_sol, the owner's only): min_copy_sol is the strategist's to tune and never moves it."""
    if getattr(a, "arm", None) == COPYLIST_ARM:
        return float(a.min_sol or b.copylist_min_leader_sol)
    return max(float(b.min_copy_sol), float(a.min_sol or 0.0))


def _line(a) -> str:
    bits = [a.kind, (a.wallet or "")[:6], a.arm or "", f"{a.fill_sol:g} SOL" if a.fill_sol else "", a.sniper_id or ""]
    return " ".join(b for b in bits if b) + f" — {a.reason}"


# OKTech takes 20 creates a minute a key (oktech.apply waits after each 18), and the machine ends the book's unit after
# four minutes: a run makes at most this many snipers, best first, and the rest wait for the next run (a first copylist
# run wants up to 40, [book] copylist_max_traders)
CREATES_PER_RUN = 18
# and begins no create past this many seconds after its first one. A create already sent is never cut off: one cut off
# while OKTech makes it can leave a sniper there with no record here
CREATE_SECS = 60.0
UNSENT = "unsent"  # the source of _sent_exit's marker: that create is skipped, and no other exit is sent in its place
NOT_MADE = "[book] the copy list's snipers are not made"  # the run's one line for the creates skipped for their exit


def _sent_exit(a, cfg: Config) -> ExitChoice | None:
    """The exit a create sends: the plan's choice, after the full config's last check of a wallet's own exit (its copy
    exit must still be the one snipers send); lab, sent by name as always, when that check finds a problem. The copy
    list's exit gets the same check, and the copy list's arm and exit go out together or not at all: on a problem, or
    on that arm with another exit (or that exit on another arm), a marker (source UNSENT) and the create is skipped."""
    e = getattr(a, "exit", None)
    on_list = e is not None and e.source == COPYLIST_EXIT.source
    if on_list != (getattr(a, "arm", None) == COPYLIST_ARM):
        why = (f"the copy list's arm and its exit {COPYLIST_EXIT.name} go out together, not the "
               f"{getattr(a, 'arm', None)} arm with exit {e.name if e is not None else 'none'}")  # fmt: skip
        return ExitChoice(COPYLIST_EXIT.name, None, UNSENT, why)
    if e is None or e.source not in ("wallet", COPYLIST_EXIT.source):
        return e
    problems = validate_exit(e.params, cfg)
    if not problems:
        return e
    why = f"{e.name} cannot be sent: {'; '.join(problems)}"
    return ExitChoice(e.name, None, UNSENT, why) if on_list else ExitChoice("lab", None, "lab", why)


def _exit_words(e: ExitChoice | None) -> str:
    """The exit in the owner's line: plain lab in fixed mode; in per_wallet mode, why this exit."""
    if e is None or e.source == "fixed":
        return "exit lab"
    if e.source == UNSENT:
        return f"no exit can be sent ({e.reason}), so no sniper is made"
    return f"exit {e.name} ({e.reason})"


RUN_MESSAGE_MAX = 3500  # characters of a copylist run's one message (a Telegram message holds 4,096)


class RunMessage:
    """The notifier of a copylist run: every line the run sends, pages included, is kept, and `flush` sends them as one
    message when the run ends, cut at RUN_MESSAGE_MAX characters on a whole line with how many more lines the notes
    hold (forty traders would otherwise be about 80 messages in a first run). A line told once a day
    (`_tell_once_a_day`) counts as told only once Telegram has taken the message that holds it."""

    def __init__(self, inner: Notifier):
        self.inner = inner
        self._lines: list[tuple[str, Callable[[], None] | None]] = []

    def send(self, text: str, taken: Callable[[], None] | None = None) -> bool:
        """Keeps the line for the run's message (False: nothing is sent yet); `taken` runs once Telegram takes it."""
        self._lines.append((str(text), taken))
        return False

    def flush(self) -> bool:
        """The kept lines as one message, and forgets them; nothing kept, nothing sent. True when Telegram took it."""
        lines, self._lines = self._lines, []
        if not lines:
            return False
        k = _lines_that_fit([t for t, _ in lines], RUN_MESSAGE_MAX)
        tail = f"\n… ({len(lines) - k} more lines in the notes)" if k < len(lines) else ""
        head = "\n".join(t for t, _ in lines[:k])
        if len(head) + len(tail) > RUN_MESSAGE_MAX:  # a first line longer than a message is itself cut
            head = head[: RUN_MESSAGE_MAX - len(tail) - 1] + "…"
        if not self.inner.send(head + tail):
            return False
        for _, taken in lines[:k]:
            if taken is not None:
                with contextlib.suppress(Exception):
                    taken()
        return True


def _lines_that_fit(texts: list[str], limit: int) -> int:
    """How many of `texts`, from the first, go in one message of `limit` characters beside the line that counts the
    rest; at least one."""
    best, size = 1, -1
    for k, text in enumerate(texts, 1):
        size += len(text) + 1
        if size > limit:
            break
        rest = len(texts) - k
        if size + (len(f"\n… ({rest} more lines in the notes)") if rest else 0) <= limit:
            best = k
    return best


CUT_OFF = ("[book] this run was cut off before it ended (the four-minute limit on a book run, or a stop): the lines "
           "before this one are what it did, and the next run goes on from what OKTech lists")  # fmt: skip


async def run_book(svc, cfg: Config, now: float, *, notifier: Notifier | None = None, dry: bool | None = None,
                   balances: Callable | None = None, notes: NoteSink | None = None) -> dict[str, Any]:  # fmt: skip
    """One book run under the book lock; a run that finds another in progress does nothing. In copylist mode the owner
    gets the run's lines as one message when it ends (RunMessage); verdict mode sends each line as it goes. A run
    cancelled on its way (`book run` turns SIGTERM, the machine's end of the unit after four minutes, into a cancel)
    tells the owner so (CUT_OFF), and in copylist mode its one message still goes out. What a cancel leaves is what a
    kill at the same moment would: a create cut off while OKTech makes it can leave a sniper there with no record here
    (a later run starts it as ranked and idle, and never replaces it before its cap)."""
    try:
        with book_lock(Path(cfg.storage.db_path).resolve().parent):
            message = None
            if cfg.book.source == COPYLIST_SOURCE:
                message = RunMessage(
                    notifier or from_env(OperatorPaths(Path(cfg.storage.db_path).resolve().parent).ensure())
                )
            try:
                return await _run_book(svc, cfg, now, notifier=message or notifier, dry=dry, balances=balances,
                                       notes=notes)  # fmt: skip
            except asyncio.CancelledError:
                _cut_off(cfg, now, message or notifier, notes)
                raise
            finally:
                if message is not None:
                    message.flush()
    except BookBusy as exc:
        return {"dry": True, "skipped": str(exc), "actions": {}, "ranked": 0}


def _cut_off(cfg: Config, now: float, notifier, notes: NoteSink | None) -> None:
    """The owner's line for a run cancelled on its way, in the notes and to the owner (in copylist mode in the run's
    one message). It never raises: the cancel goes on."""
    with contextlib.suppress(Exception):
        paths = OperatorPaths(Path(cfg.storage.db_path).resolve().parent).ensure()
        line = (notes or NoteSink(paths, now=lambda: now)).write(CUT_OFF, "decision")
        (notifier or from_env(paths)).send(line)


NO_LIST = "[book] no copy list for today or yesterday"


def _note_daily(notes: NoteSink, notifier, sig: str, text: str, now: float, page: bool) -> None:
    """`text` (it starts with `sig`) once a day: sent to the owner as a decision line while `page` (the book is live),
    else only noted; a day noted while the book was off is still sent once it is live."""
    if notes.has_today(f"[decision] {sig}", now) or (not page and notes.has_today(sig, now)):
        return
    line = notes.write(text, "decision" if page else "info")
    if page:
        notifier.send(line)


def _why(exc: BaseException) -> str:
    return (str(exc) if type(exc) is ValueError else f"{type(exc).__name__}: {exc}")[:160]


def _no_list_words(folder: Path, today: date) -> tuple[str, str] | None:
    """Why a run found no list to trade, as the note's (sig, text): the newest file that cannot be read and why (JSON
    null holds no list of wallets), or no file for today or yesterday. None when the newest file reads well now
    (written since: the next run trades it)."""
    for day in (today, today - timedelta(days=1)):
        sig = f"[book] the copy list of {day.isoformat()} cannot be read"
        try:
            if not list_file(folder, day).exists():
                continue
            listing = copylist_store.read_json(folder, "list", day)
        except Exception as exc:  # noqa: BLE001 - a file that does not parse, or cannot be opened
            return sig, f"{sig}: {_why(exc)}; no trader is wanted"
        if not isinstance(listing, dict) or not isinstance(listing.get("listed"), list):
            return sig, f"{sig}: it holds no list of wallets; no trader is wanted"
        return None
    return NO_LIST, f"{NO_LIST}: no trader is wanted"


def _whole_list(folder: Path, day: date, cfg: Config) -> tuple[date, dict, list[dict], dict] | None:
    """The list of `day` as (its day, the file, its rows, its links) when it reads well, holds that day's list and was
    chosen from a whole window (copylist.window_short); else None: a missing, broken or short list stands in for none."""
    try:
        listing = copylist_store.read_json(folder, "list", day)
        if not isinstance(listing, dict) or not isinstance(listing.get("listed"), list):
            return None
        if window_short(listing, cfg.book.copylist_min_window_days) is not None:
            return None
        rows = book_rows(listing, cfg.book.copylist_min_leader_sol, named_day=day)
        return day, listing, rows, trader_links(listing)
    except Exception:  # noqa: BLE001 - a file that cannot be read is not read in part
        return None


@dataclass
class ListRead:
    """What a copylist run read from the copy list (`_copylist_inputs`): its rows and ties, its day (None: no list is
    traded), the wallets it names and those left out of the rows with why (BookInputs.listed and .left_out)."""

    rows: list[dict] = field(default_factory=list)
    actors: dict[str, list[str]] = field(default_factory=dict)
    day: str | None = None
    listed: frozenset[str] = frozenset()
    left_out: dict[str, str] = field(default_factory=dict)


def _copylist_inputs(cfg: Config, now: float, notes: NoteSink, notifier, page: bool, dropped: set[str]) -> ListRead:
    """Copylist mode's wallets, ties and list day: the rows of today's copy list (the UTC date of `now`), else
    yesterday's (copylist.latest_listing: never an older day's, never past a newer file that cannot be read), and its
    traders' links as the only ties (no qualify record joins two of its traders). When today's list is traded,
    yesterday's file adds links, never rows (a trader whose list names another wallet overnight keeps one sniper); one
    that cannot be read adds none and says nothing. A wallet the owner dropped (`dropped`: state.owner_drops; a ban
    discovery made alone does not count, the list's paper scored the list with those in it) takes its whole trader
    out: it and every wallet one trader with it by those links leave the rows before a trader's wallet is chosen
    (copylist.dropped_traders), and their snipers stop as any the list no longer wants, never one that holds a coin.
    No list, or one that cannot be read: no wallet is wanted, so the plan stops the snipers that hold nothing, and a
    note says why once a day. Today's list chosen from part of its window (copylist.window_short; the daily writes it
    at 00:47 UTC, before yesterday's day is built) is not traded: yesterday's stands in when it is whole (_whole_list),
    with a note once a day that is never sent to the owner; without one, no wallet is wanted, as for no list."""
    folder = copylist_store.root(cfg)
    today = datetime.fromtimestamp(now, UTC).date()
    try:
        found = latest_listing(folder, today)
    except Exception:  # noqa: BLE001 - read as no list; the note below says which file and why
        found = None
    if found is None:
        words = _no_list_words(folder, today)
        if words is not None:
            _note_daily(notes, notifier, *words, now, page)
        return ListRead()
    day, listing = found
    floor = cfg.book.copylist_min_leader_sol
    try:  # a broken file is never used in part
        rows, actors = book_rows(listing, floor, named_day=day), trader_links(listing)
    except Exception as exc:  # noqa: BLE001
        sig = f"[book] the copy list of {day.isoformat()} cannot be read"
        _note_daily(notes, notifier, sig, f"{sig}: {_why(exc)}; no trader is wanted", now, page)
        return ListRead()
    short = window_short(listing, cfg.book.copylist_min_window_days)
    if short is not None:  # chosen from part of its window: the paper never scored such a list
        stand_in = _whole_list(folder, today - timedelta(days=1), cfg) if day == today else None
        if stand_in is None:
            sig = f"[book] the copy list of {day.isoformat()} is not traded"
            _note_daily(notes, notifier, sig, f"{sig}: {short}; no trader is wanted", now, page)
            return ListRead()
        # The daily writes today's list at 00:47 UTC from the days built so far; yesterday's day is built about two
        # hours later. Until then yesterday's whole list is traded, as it was before today's file was written.
        day, listing, rows, actors = stand_in
        sig = f"[book] yesterday's copy list ({day.isoformat()}) stands in for today's"
        _note_daily(notes, notifier, sig, f"{sig}: today's is not traded yet ({short})", now, False)
    if day == today:  # exactly yesterday's file, never an older one; one that cannot be read leaves today's links
        with contextlib.suppress(Exception):
            older = copylist_store.read_json(folder, "list", today - timedelta(days=1))
            if isinstance(older, dict) and isinstance(older.get("listed"), list):
                actors = trader_links(listing, older)
    listed = [str(e["wallet"]) for e in listing["listed"]]
    left_out = dropped_traders(dropped, listed, actors)
    if left_out:  # chosen again without them: no other wallet of a dropped wallet's trader stands in for it
        rows = book_rows(listing, floor, left_out, named_day=day)
    return ListRead(rows, actors, day.isoformat(), frozenset(listed), left_out)


async def _run_book(svc, cfg: Config, now: float, *, notifier: Notifier | None = None, dry: bool | None = None,
                    balances: Callable | None = None, notes: NoteSink | None = None) -> dict[str, Any]:  # fmt: skip
    store = svc.store
    paths0 = OperatorPaths(Path(cfg.storage.db_path).resolve().parent)
    b = replace(cfg.book, min_score=effective_min_score(cfg, paths0))  # the owner's /book bar, if set
    wallet = cfg.operator.wallet
    paths = OperatorPaths(Path(cfg.storage.db_path).resolve().parent).ensure()
    notes = notes or NoteSink(paths, now=lambda: now)
    notifier = notifier or from_env(paths)
    if not wallet:
        return {"error": "no [operator] wallet configured", "dry": True}
    # equity and holdings
    native = wsol = None
    held_from_balances: list[dict] = []
    try:
        res = balances(wallet) if balances else rpc_balances(svc, wallet)
        if hasattr(res, "__await__"):
            res = await res
        native, wsol, held_from_balances = res
    except Exception as exc:  # noqa: BLE001
        notes.write(f"book: balances failed: {type(exc).__name__}: {exc}", "info")
    holdings_known = True
    try:
        holdings = await svc.open_positions(wallet, ignore=cfg.operator.ignore_mints)
    except Exception:  # noqa: BLE001 - unknown holdings count as holding: the policy then stops nothing
        holdings = held_from_balances or [{"mint": "unknown", "amount": 1}]
        holdings_known = False
    read_at = asyncio.get_running_loop().time()  # the plan's reading: a stop reads again SECOND_READ_SECS after it
    # equity = SOL + wrapped SOL + the tape value of the coins held; a coin of ours the tape has not priced makes it
    # unknown (the kill path then creates nothing and stops nothing), never a false floor breach after the book's own
    # buys. An unpriced coin no buy of ours explains (the owner's own trade in another app, a dust airdrop: 8 Nov
    # 17:30-20:40 the book halted three hours on one) counts as worth 0 SOL: that only lowers equity, so the floor
    # still trips and never wrongly holds; it stays a holding, so no sniper is stopped over it
    unpriced = [h for h in holdings or [] if not h.get("priced", True)]
    if unpriced and holdings_known:
        unpriced = [h for h in unpriced if _bought_by_us(store, wallet, str(h.get("mint") or ""))]
    if native is None or wsol is None or unpriced:
        equity = None
    else:
        equity = native + wsol + sum(float(h.get("value_sol") or 0) for h in holdings or [])
    try:
        status = await svc.oktech_status()
        snipers = list(status.get("snipers") or [])
    except Exception as exc:  # noqa: BLE001
        notes.write(f"book: OKTech did not answer ({type(exc).__name__}); no action this run", "info")
        record_run(store, {"actions": [], "kill_reason": "oktech unknown"}, True, now)
        _watch(cfg, store, notifier, notes, wallet, holdings, None, now)
        return {"dry": True, "kill_reason": "oktech unknown", "actions": {}, "ranked": 0}
    try:  # which wallets its snipers still buy for, whatever this run does next: the qualify stage reads it
        record_copying(store, buying_book_wallets(snipers), now)
    except Exception as exc:  # noqa: BLE001 - never breaks the book; the qualify stage then waits on a stale reading
        notes.write(f"book: could not record which wallets its snipers copy ({type(exc).__name__})", "info")
    acc = day_accounting(store, wallet, now, equity_now=equity)
    live_mode = book_live(cfg, paths) if dry is None else not dry
    act_on_stops = dry is not True  # an explicit dry preview never acts; the routine run always applies its stops
    if live_mode and b.source == COPYLIST_SOURCE and _test_ended(cfg, store, wallet, paths, notes, notifier, now):
        live_mode = False  # the copy list's test ended itself: the rest of the run is one of a book that is off
    try:
        buys = _buys_by_sniper(store, wallet, snipers)
    except Exception as exc:  # noqa: BLE001 - no count, no retire: the snipers keep their spare buys this run
        buys = {}
        notes.write(f"book: could not count the snipers' buys on the tape ({type(exc).__name__}); none is replaced "
                    "this run", "info")  # fmt: skip
    try:
        tape_holding = _tape_holding(store, wallet, now)
    except Exception:  # noqa: BLE001 - the tape cannot be read: count it as holding (nothing is stopped or retired)
        tape_holding = True
    # the owner's wallet-wide guard, from what this run read: SOL and wrapped SOL, and the coins (None when unread). A
    # guard that cannot tell is never clear: coins that could not be read leave the book's own floor a SOL balance to
    # pass on, so the guard halts the run (its holders are all kept: unknown coins count as held)
    sol = native + wsol if native is not None and wsol is not None else None
    try:
        guard = risk_guard.evaluate(store, cfg, paths, now, wallet=wallet, sol=sol,
                                    held=list(holdings or []) if holdings_known else None)  # fmt: skip
    except Exception as exc:  # noqa: BLE001 - the guard never breaks the book's own stops
        guard = None
        notes.write(f"book: the wallet-wide guard could not be read ({type(exc).__name__})", "info")
    from .switch import book_fresh_starts

    try:
        strays = _strays(store, wallet, holdings if holdings_known else None, paths, now)
    except Exception:  # noqa: BLE001 - no stray is called while anything cannot be read
        strays = set()
    # the coins that are the owner's own beyond doubt hold no sniper on record either (as /stop reads them); a book
    # sniper with no fee record may have bought one, and stays beside it
    owners = _owners_coins(store, wallet, list(holdings or [])) if holdings_known else set()
    unrecorded = _no_fee_record(svc, snipers)
    not_ours = strays | owners
    fresh = book_fresh_starts(paths)
    paused_rec = dict(store.coverage(PAUSED_KEY) or {})
    lifted = [w for w, rec in paused_rec.items() if w in fresh and fresh[w] >= float((rec or {}).get("ts") or 0)]
    if lifted:  # the owner's fresh start lifts a live pause from before it
        for w in lifted:
            paused_rec.pop(w, None)
        store.set_coverage(PAUSED_KEY, paused_rec)
    # a live row computed before a wallet's fresh start still holds its old trips: not read until measure recomputes it
    live_rows = {r["wallet"]: r for r in store.wallet_live()
                 if not (r["wallet"] in fresh and float(r.get("updated_at") or 0) < fresh[r["wallet"]])}  # fmt: skip
    copylist = b.source == COPYLIST_SOURCE
    read = ListRead()  # copylist mode's reading of the copy list (verdict mode reads none)
    twins: dict[str, list[str]] = {}
    actors: dict[str, list[str]] | None
    if copylist:  # the daily copy list in place of the verdicts: its rows, and its traders as the only ties
        read = _copylist_inputs(cfg, now, notes, notifier, live_mode, owner_drops(store))
        bookable, actors = read.rows, read.actors
    else:
        bookable = _bookable(store)
        try:  # which wallets buy together, and which are twins: one sniper an actor (policy.actor_members)
            actors = _actor_links(store, bookable, snipers, now=now)
            twins = _actor_links(store, bookable, snipers, twins=True, now=now)
        except Exception as exc:  # noqa: BLE001 - not known this run: nothing new is added below
            actors = None
            sig = "[book] could not read which wallets buy together"
            if not notes.has_today(sig, now):
                notes.write(f"{sig} ({type(exc).__name__}): no new sniper, start or replacement in such a run", "info")
    non_coin: dict[str, str] | None = {}
    try:  # which of them swap into a dollar coin or wrapped SOL: a copy sniper follows them there (qualify/non_coin.py)
        non_coin = non_coin_traders(store, [str(v["wallet"]) for v in bookable if v.get("wallet")], now)
    except Exception as exc:  # noqa: BLE001 - not known this run: nothing new is added below
        non_coin = None  # a wallet stopped for it would be ranked again and its stopped sniper started
        sig = "[book] could not read which wallets trade a non-coin"
        if not notes.has_today(sig, now):
            notes.write(f"{sig} ({type(exc).__name__}): no new sniper, start or replacement in such a run", "info")
    inp = BookInputs(equity_sol=equity, day_realised_sol=acc["realised_sol"], day_risk_used_sol=acc["risk_used_sol"],
                     qualified=bookable, live=live_rows, actors=actors or {}, twins=twins, non_coin=non_coin or {},
                     bid_model={r["arm"]: r for r in store.bid_model()}, snipers=snipers,
                     holdings=[h for h in holdings or [] if str(h.get("mint") or "") not in not_ours], now=now,
                     stopped=paths.stop_flag.exists(), switched_on=live_mode, holders=None,
                     other_copies=_other_copies(store, snipers), buys_by_sniper=buys, holdings_known=holdings_known,
                     tape_holding=tape_holding, paused=paused_rec,
                     guard=guard is None or guard.tripped or not guard.known,
                     stops=book_stops(cfg, paths),  # the owner's /risk values where set, else [book]'s
                     native_sol=native, wsol=wsol, restart=_restarts(store, snipers),
                     may_hold=unrecorded if owners else set(),
                     listed=read.listed if copylist else None, left_out=read.left_out)  # fmt: skip
    # holders=None: while the wallet holds a coin of ours every book sniper is kept. A measured fill can name the wrong
    # leader (a co-buying leader, a failed leader attempt, an older closed position in the same coin), and stopping the
    # sniper that really holds a coin strands it; each kept sniper can add at most max_buys_per_sniper buys.
    plan: BookPlan = plan_book(inp, b)
    if actors is None or non_coin is None:  # a read failed: when in doubt the book adds no sniper
        plan.actions = [a for a in plan.actions if a.kind not in ("create", "start", "retire")]
    for a in plan.actions:  # a qualified wallet the book will not copy at all, once a day a wallet
        if a.kind == "skip" and a.reason.startswith(NON_COIN_REASON):
            sig = f"[book] {(a.wallet or '')[:6]} is not copied"
            if not notes.has_today(sig, now):
                notes.write(f"{sig}: {a.reason}", "decision")
    for a in plan.actions:  # why a qualified wallet gets no sniper of its own, once a day a wallet
        if a.kind == "skip" and ONE_SNIPER in a.reason:
            sig = f"[book] {(a.wallet or '')[:6]} gets no sniper of its own"
            if not notes.has_today(sig, now):
                notes.write(f"{sig}: {a.reason}", "info")
    if plan.kill_reason == GUARD_KILL and guard is not None:
        # the guard's own line says why the book halts (the book's own stops keep their own line); the owner is paged
        # when the book is on or stops a sniper, an off book with nothing running only notes it
        stopping = act_on_stops and any(a.kind == "stop" for a in plan.actions)
        risk_guard.announce(guard, notes, notifier, now, page=live_mode or stopping)
    if plan.paused:  # remember each live pause: the wallet stays out after its losing trips leave the window
        rec = dict(store.coverage(PAUSED_KEY) or {})
        versions = {v.get("wallet"): (v.get("copy_plan") or {}).get("lab_version") if isinstance(v.get("copy_plan"), dict)
                    else None for v in inp.qualified}  # fmt: skip
        for w, why in plan.paused.items():  # a record of this source is kept; one of the other never counts here
            if not pause_applies(rec.get(w), copylist):
                rec[w] = {"reason": why, "ts": int(now), "lab_version": versions.get(w), "source": b.source}
        store.set_coverage(PAUSED_KEY, rec)
    try:
        age = _tape_age(store, now)
    except Exception:  # noqa: BLE001
        age = None
    tape_behind = age is not None and age > TAPE_STALE_SECS
    if tape_behind:
        # each sniper's buys and a fresh buy of ours are read on the tape: while it is behind, nothing new starts
        held_back = [a for a in plan.actions if a.kind in ("create", "start", "retire")]
        plan.actions = [a for a in plan.actions if a.kind not in ("create", "start", "retire")]
        sig = "[book] the tape is"
        if held_back and not notes.has_today(sig, now):
            notes.write(f"{sig} {int(age // 60)} min behind: no new sniper, start or replacement until it catches up "
                        f"({len(held_back)} held back)", "info")  # fmt: skip
    # one live run on the wallet at a time: a cycler or a guard started by hand or by a test (the owner's 5 SOL day,
    # 21 Nov) reads every buy of the wallet as its own, so a book sniper armed beside it holds its re-arms back and its
    # buys count against its place rule. Stops of the book's own snipers that hold nothing still go out (safety)
    from ..operator.live_test import _drivers

    try:
        drivers = _drivers(paths)
    except Exception:  # noqa: BLE001 - not known this run: when in doubt the book adds no sniper
        drivers = [{"id": "unknown", "argv": ["a job list that could not be read"]}]
    if drivers:
        held_back = [a for a in plan.actions if a.kind in ("create", "start", "retire")]
        plan.actions = [a for a in plan.actions if a.kind not in ("create", "start", "retire")]
        sig = "[book] a live run drives the wallet"
        if held_back and not notes.has_today(sig, now):
            d = drivers[0]
            notes.write(f"{sig} ({' '.join(str(x) for x in (d.get('argv') or [])[:2])}, job {d.get('id')}): no new "
                        f"sniper, start or replacement until it ends ({len(held_back)} held back)", "info")  # fmt: skip
    # OKTech's snipers buy from the wallet its answer names under [oktech] wallet: one it does not list may not be the
    # wallet this run read, so nothing is made, started, replaced or stopped (a stop could strand a coin of its)
    unchecked = _oktech_wallet_problem(status, cfg)
    if unchecked is not None:
        held_back = [a for a in plan.actions if a.kind in ("create", "start", "retire", "stop")]
        plan.actions = [a for a in plan.actions if a.kind not in ("create", "start", "retire", "stop")]
        _note_daily(notes, notifier, NOT_CHECKED, f"{NOT_CHECKED}: {unchecked}, so the book makes, starts, replaces "
                    "and stops no sniper until OKTech lists it (every sniper is kept as it is); it checks the wallet by "
                    "its name alone ([oktech] wallet, empty: SNIPER), OKTech's answer giving no address",
                    now, live_mode or bool(held_back))  # fmt: skip
    effective_dry = (not live_mode) or plan.kill_reason is not None
    stops = [a for a in plan.actions if a.kind == "stop" and a.sniper_id]
    kept = [a for a in plan.actions if a.kind == "keep" and "never stop a holder" in a.reason]
    # the guard's own line (risk_guard.announce) is only for a stop that holds; a guard that cannot tell (a stalled
    # measure stage, coins that could not be read) halts the book all the same, and this line says why
    blind = plan.kill_reason == GUARD_KILL and (guard is None or not guard.tripped)
    if plan.kill_reason and not notes.has_today(f"[decision] [book] kill: {plan.kill_reason}", now):
        line = (
            f"[book] kill: {plan.kill_reason}"
            + (f" ({guard.reason if guard is not None else 'the guard could not be read'})" if blind else "")
            + (" (stopping its snipers that hold nothing)" if act_on_stops and stops else "")
            + (f"; {len(kept)} book sniper(s) kept running while the wallet holds a coin (each can still buy up to "
               f"{b.max_buys_per_sniper})" if kept else "")
        )  # fmt: skip
        guarded = (
            plan.kill_reason == GUARD_KILL and not blind and not kept
        )  # the guard's own line told the owner; each stop has its own
        if not guarded and (
            live_mode or (act_on_stops and stops) or kept
        ):  # the owner hears it; an off book only notes it
            notifier.send(notes.write(line, "decision"))
        elif not notes.has_today(f"[book] kill: {plan.kill_reason}", now):
            notes.write(line, "info")
    qualified = inp.qualified
    best_q = max(qualified, key=lambda v: float(v.get("score") or 0), default=None)
    seen = {"ranked": len(plan.ranked),
            "best": {"wallet": best_q.get("wallet"), "score": best_q.get("score")} if best_q else None,
            "stale": 0 if copylist else len(_qualified(store)) - len(qualified)}  # fmt: skip
    if copylist:  # the copy list's day the run traded; None without a list (no verdict is read: none is stale)
        seen["list_day"] = read.day
    counts: dict[str, int] = {}
    for a in plan.actions:
        counts[a.kind] = counts.get(a.kind, 0) + 1
    # the ranked wallets no sniper is made for because the wallet cannot pay a buy (and those of their actors that wait
    # with them), and the ones that have or get a sniper: what the owner is told the book copies (book_reason)
    waits = [a for a in plan.actions if a.kind == "skip" and (CANNOT_PAY in a.reason or WAITS_FOR_MONEY in a.reason)]
    if waits:
        fill = min((float(a.fill_sol) for a in waits if a.fill_sol), default=None)
        seen |= {
            "waiting": len(waits),
            "armed": sum(counts.get(k, 0) for k in ("keep", "create", "start")),
            "waiting_fill": fill,
        }
        if fill and native is not None and wsol is not None:  # what one copy needs in plain SOL (policy.CANNOT_PAY)
            seen["waiting_need"] = round(curve_plain_need(wsol, fill), 4)
    if effective_dry:
        for a in plan.actions:
            if a.kind in ("create", "start", "stop", "retire"):
                sig = f"[book dry] would {a.kind} {(a.wallet or '')[:6]} {a.arm or ''}".rstrip()
                if not notes.has_today(sig, now):
                    floor = f" on its buys of {_floor(b, a):g} SOL or more" if a.kind == "create" else ""
                    size = f" ({a.fill_sol:g} SOL{floor})" if a.fill_sol else ""
                    exit_ = f", {_exit_words(_sent_exit(a, cfg))}" if a.kind == "create" else ""
                    notes.write(f"{sig}{size}{exit_} — {a.reason}", "info")
        if act_on_stops and plan.kill_reason:  # stops of non-holders are safety, not new money: on or off
            for a in stops:
                if await _stop(svc, wallet, notifier, notes, a, store, now, strays, unrecorded, cfg=cfg,
                               read_at=read_at) is None:  # fmt: skip
                    break  # the wallet gave no answer, or a buy is on its way: no further stop is tried this run
        record_run(store, plan, True, now, **seen)
        _watch(cfg, store, notifier, notes, wallet, holdings, snipers, now)
        return {
            "dry": True,
            "kill_reason": plan.kill_reason,
            "actions": counts,
            "ranked": len(plan.ranked),
            "notes": plan.notes,
        }
    # live: stop → retire (stop, delete) → create → start
    for a in [a for a in plan.actions if a.kind == "stop" and a.sniper_id]:
        if await _stop(svc, wallet, notifier, notes, a, store, now, strays, unrecorded, cfg=cfg,
                       read_at=read_at) is None:  # fmt: skip
            break  # the wallet gave no answer, or a buy is on its way: no further stop is tried this run
    not_replaced: set[str] = set()  # wallets whose old sniper is still there: no second one this run
    for a in plan.actions:
        if (
            a.kind == "retire"
            and a.sniper_id
            and not await _retire(
                svc, wallet, notifier, notes, a, store, now, strays, unrecorded, cfg=cfg, read_at=read_at
            )
        ):
            not_replaced.add(a.wallet or "")
    # the ended ones go before a new one is made: OKTech counts them against the key's 200 (19 Nov); none while its
    # wallet is not checked (every sniper kept as it is)
    if unchecked is None:
        await _prune_ended(svc, wallet, notes, snipers, store, now, strays, tape_behind=tape_behind,
                           wanted=plan.wanted, unrecorded=unrecorded)  # fmt: skip
    new_ids: list[tuple[str, Any]] = []
    from .switch import book_mcaps

    caps = book_mcaps(OperatorPaths(Path(cfg.storage.db_path).resolve().parent))
    unsent: list[str] = []  # why each create skipped for its exit was (only the copy list's arm and exit go unsent)
    made, until, wait = 0, None, ""  # creates sent this run, when the time for them ends, why the rest wait
    waiting = 0
    for a in plan.actions:
        if a.kind == "create" and a.wallet and a.arm:
            if a.wallet in not_replaced:
                notes.write(f"[book] create {a.wallet[:6]} waits: its old sniper is still on OKTech", "info")
                continue
            arm, floor = b.bid_arms.get(a.arm) or {}, _floor(b, a)
            ex = _sent_exit(a, cfg)
            if ex is not None and ex.source == UNSENT:  # no sniper rather than one with another exit
                unsent.append(ex.reason)
                continue
            if not wait and made >= CREATES_PER_RUN:
                wait = f"a run makes at most {CREATES_PER_RUN} (OKTech takes 20 creates a minute)"
            elif not wait and until is not None and time.monotonic() >= until:
                wait = f"the run's {CREATE_SECS:g} s for making snipers is spent"
            if wait:  # the plan lists its creates best first: the rest are made by the next run
                waiting += 1
                continue
            until = time.monotonic() + CREATE_SECS if until is None else until
            made += 1
            # lab goes by name, exactly the call the book always made; a wallet's own exit and the copy list's are sent
            # as exit_params, under their names
            own = ex is not None and ex.source in ("wallet", COPYLIST_EXIT.source)
            name, extra = (ex.name, {"exit_params": dict(ex.params)}) if own else ("lab", {})
            if caps.get(a.wallet):
                extra["max_mcap_sol"] = caps[a.wallet]  # the owner's cap: a ceiling on our own fill (maxMcapUsd)
            try:
                # salt = this run's second: a sniper replaced within 5 minutes needs an externalId of its own. The arm
                # is the floor of the buy bid, sent with the bid in the tip and the priority at OKTech's minimum
                # (policy.arm_bid: OKTech charges the buy priority again on every sell): the fee policy (fees.py) may
                # raise the tip for this leader on evidence inside the owner's [fees] bounds, and prices the sells
                # (sell tip + near-zero sell priority). The copy list's arm is sent as its bid exactly, never a floor
                # the policy may raise: its paper priced that bid
                if a.arm == COPYLIST_ARM:
                    exact = arm_bid(b.bid_arms[COPYLIST_ARM])
                    bid: dict[str, Any] = {"priority_fee": exact["buy_priority"], "tip": exact["buy_tip"]}
                else:
                    bid = {"fee_floor": arm_bid(arm)}
                rep = await svc.oktech_copylist([f"{a.wallet}:book:{floor:g}:{name}"], cfg.oktech.wallet or "SNIPER", create=True,
                                                buy_sol=a.fill_sol or b.fill_min_sol, max_buys=b.max_buys_per_sniper, exit_name=name,
                                                send_count=b.send_count, tag=f"arm:{a.arm}", **bid,
                                                compute_units=arm.get("cu"), salt=f"g{int(now)}", **extra)  # fmt: skip
                for s in rep.get("snipers", []):
                    if s.get("oktech_id"):
                        new_ids.append((s["oktech_id"], a))
                notifier.send(notes.write(f"[book] create {a.wallet[:6]} {a.arm} {a.fill_sol:g} SOL on its buys of "
                                          f"{floor:g} SOL or more, {_exit_words(ex)} — {a.reason}", "decision"))  # fmt: skip
            except Exception as exc:  # noqa: BLE001
                # the same refusal run after run is told once a day (19 Nov: 188 of one line in five hours)
                _tell_once_a_day(
                    store,
                    notifier,
                    notes,
                    f"[book] create {a.wallet[:6]} failed: {type(exc).__name__}: {str(exc)[:120]}",
                    now,
                )
    if unsent:  # the copy list's one exit (and arm) for every create: one line for the run, once a day
        _note_daily(notes, notifier, NOT_MADE, f"{NOT_MADE}: {unsent[0]}; no other exit is sent in its place "
                    f"({len(unsent)} skipped)", now, True)  # fmt: skip
    if waiting:
        notifier.send(notes.write(f"[book] {waiting} more sniper(s) wait for the next run: {wait}", "decision"))
    for sid, a in new_ids:
        try:
            await svc.oktech_task("start", sid)
            notifier.send(notes.write(f"[book] start {a.wallet[:6]} {a.arm} ({sid}) — new sniper", "decision"))
        except Exception as exc:  # noqa: BLE001
            _tell_once_a_day(
                store, notifier, notes, f"[book] start {sid} failed: {type(exc).__name__}: {str(exc)[:120]}", now
            )
    for a in plan.actions:
        if a.kind == "start" and a.sniper_id:
            await _do(svc, notifier, notes, "start", a, store, now)
    record_run(store, plan, False, now, **seen)
    _watch(cfg, store, notifier, notes, wallet, holdings, snipers, now)
    return {
        "dry": False,
        "kill_reason": plan.kill_reason,
        "actions": counts,
        "ranked": len(plan.ranked),
        "notes": plan.notes,
    }


async def _do(svc, notifier: Notifier, notes: NoteSink, action: str, a, store=None, now: float | None = None) -> None:
    """Stop or start one sniper and tell the owner. A failure that repeats run after run (OKTech refuses the same
    stop every five minutes) is told once a day when `store` and `now` are given (`_tell_once_a_day`)."""
    try:
        await svc.oktech_task(action, a.sniper_id)
        notifier.send(
            notes.write(
                f"[book] {action} {(a.wallet or '')[:6]} {a.arm or ''} ({a.sniper_id}) — {a.reason}", "decision"
            )
        )
    except Exception as exc:  # noqa: BLE001
        line = f"[book] {action} {a.sniper_id} failed: {type(exc).__name__}: {str(exc)[:120]}"
        if store is not None and now is not None:
            _tell_once_a_day(store, notifier, notes, line, now)
        else:
            notifier.send(notes.write(line, "decision"))


def _ignored(svc) -> list[str]:
    """The owner's [operator] ignore_mints: coins never counted as held (spam airdrops and the like)."""
    return list(getattr(getattr(getattr(svc, "cfg", None), "operator", None), "ignore_mints", None) or [])


async def _wallet_now(svc, wallet: str, strays: set[str] | frozenset,
                      store=None) -> tuple[list[dict], list[dict], list[dict]] | None:  # fmt: skip
    """The wallet's coins by its own balances now (the owner's ignored coins left out), in two parts: those a sniper of
    ours may hold, and (given the `store`) those that are the owner's own on this reading's amounts (`_owners_coins`).
    A stray that is not the owner's is in neither. Third: every coin the reading showed. None when the wallet cannot
    be read."""
    try:
        held = list(await svc.open_positions(wallet, ignore=_ignored(svc)))
    except Exception:  # noqa: BLE001 - unknown holdings
        return None
    theirs = _owners_coins(store, wallet, held)
    own = [p for p in held if str(p.get("mint")) in theirs]
    return [p for p in held if str(p.get("mint")) not in theirs and str(p.get("mint")) not in strays], own, held


def _may_hold(got: tuple[list[dict], list[dict], list[dict]] | None, blind: bool = False) -> list[dict] | None:
    """Of a reading of the wallet (`_wallet_now`), the coins a sniper of ours may hold: the strays and the owner's own
    coins left out; None for a wallet that could not be read. `blind`: for a sniper the bot holds no fee record of
    (`_no_fee_record`), which may have bought a coin read as the owner's: those stay in (as /stop keeps such a sniper
    running beside one)."""
    if got is None:
        return None
    return [*got[0], *got[1]] if blind else got[0]


def _tape_holds(store, wallet: str, now: float) -> bool:
    """`_tape_holding`, with a tape that cannot be read counting as holding."""
    try:
        return bool(store is not None and now and _tape_holding(store, wallet, now))
    except Exception:  # noqa: BLE001
        return True


STOP_READ_SECS = 20.0  # the wallet's reading before a stop, at most: past it the wallet is not known, and nothing stops
# and that reading comes no sooner than this after the run's own (the plan's): a buy on its way shows in a second
# reading only when it comes later. As long as /stop, the live test's close and the round's clean-up of a dead run wait
# between their two (operator/live_test.SECOND_READ_SECS). A run waits it out once: its later stops are past it.
SECOND_READ_SECS = 5.0


async def _wallet_read(svc, wallet: str, strays: set[str] | frozenset,
                       store=None) -> tuple[list[dict], list[dict], list[dict]] | None:  # fmt: skip
    """`_wallet_now` in STOP_READ_SECS at most: None past it, or when the wallet cannot be read. A stop's or a retire's
    reading that waited as long as the RPC client took (minutes on a refusal) let the machine end the book's unit in
    the middle: once between a retire's stop and its next reading, the sniper stayed stopped with no record for a run
    to start it again (third round of the 22 Nov audit). Unknown holdings never stop a sniper, and after a stop they
    start it again."""
    try:
        return await asyncio.wait_for(_wallet_now(svc, wallet, strays, store), STOP_READ_SECS)
    except Exception:  # noqa: BLE001 - no answer in time: not known
        return None


async def _settle(read_at: float | None) -> None:
    """Wait out what is left of SECOND_READ_SECS since the run read the wallet (`read_at`, on the loop's clock; None:
    no reading to count from, no wait)."""
    if read_at is not None:
        left = SECOND_READ_SECS - (asyncio.get_running_loop().time() - float(read_at))
        if left > 0:
            await asyncio.sleep(left)


async def _buy_coming(svc, cfg: Config | None, wallet: str, shown: list[dict], now: float) -> dict[str, Any] | None:
    """What the wallet bought moments ago that neither its readings nor the tape show: its `coins`, `why` no sniper
    may be stopped yet (in plain words) and whether the look `failed`; None with nothing on its way. The look /stop
    makes before it stops a sniper, reused whole (operator/commands._on_its_way): the wallet's own newest signatures
    on the chain since moments before this run began (`now`), for a buy whose coin the reading did not show (`shown`:
    what it did), or whose buy no record has weighed yet, and for a landed transaction the node cannot serve yet (it
    may be the buy). A copy into a coin the tape does not follow (a PumpSwap coin past the tape's 30 minutes: three of
    the six copies of 20 Nov) that lands within a second of a stop is in no reading and on no tape (third round of the
    22 Nov audit). A chain that does not answer tells nothing new there, as for /stop: the readings and the tape
    decide. A look that cannot be made at all is a wallet nobody looked at: it holds the stop, and says so. With no
    clock to look back from (`now` 0: a caller outside a run), no look."""
    if not now:
        return None
    try:
        from ..operator.commands import _on_its_way

        cfg = cfg if cfg is not None else svc.cfg
        coming, unread = await _on_its_way(svc, cfg, wallet, {str(h.get("mint")) for h in shown}, float(now))
    except Exception as exc:  # noqa: BLE001 - not looked at: unknown, and unknown holdings never stop a sniper
        why = f"the chain could not be looked at for a buy on its way ({type(exc).__name__})"
        return {"coins": [], "why": why, "failed": True}
    why = []
    if coming:
        why.append(f"the wallet bought {', '.join(f'{m[:6]}…' for m in coming[:5])} moments ago and what it bought "
                   "has not shown in the wallet yet")  # fmt: skip
    if unread:
        why.append(
            f"{unread} transaction(s) of the wallet landed moments ago and cannot be read yet (one may be a buy)"
        )
    return {"coins": list(coming), "why": "; ".join(why), "failed": False} if why else None


async def _stop(svc, wallet: str, notifier: Notifier, notes: NoteSink, a, store, now: float,
                strays: set[str] | frozenset = frozenset(),
                unrecorded: set[str] | frozenset = frozenset(), *, cfg: Config | None = None,
                read_at: float | None = None) -> bool | None:  # fmt: skip
    """Stop a sniper the plan found to hold nothing, once the wallet, read again now, says the same: True when it was
    asked to stop, False when a coin holds the stop back, None when the wallet gave no answer or a buy is on its way.
    The plan's reading is seconds old by then (OKTech, the tape and the records are read after it), and a copy that
    landed in between is held by the very sniper about to be stopped: a stopped sniper sells nothing (rule 1). Since
    the owner's own coin keeps no book sniper running, that gap is open beside it too (review of the second round of
    the 22 Nov audit). The second reading comes SECOND_READ_SECS after the run's own (`read_at`, `_settle`). A wallet
    that holds a coin one of ours may hold now (`_may_hold`, and the tape's buys), or that does not answer in
    STOP_READ_SECS, stops nothing; nor does one that bought moments ago a coin no reading shows yet, by the look
    /stop makes at the chain (`_buy_coming`: a coin the tape does not follow). The next run plans again, and the
    owner hears once a day that the sniper keeps running (a kill's own line had just said its snipers are stopped).
    The caller ends its stops at the first None: each further one would wait as long, and the machine ends the book's
    unit after four minutes."""
    await _settle(read_at)
    got = await _wallet_read(svc, wallet, strays, store)
    coins = _may_hold(got, a.sniper_id in unrecorded)
    waits, coming = None, None
    if coins is None or coins or _tape_holds(store, wallet, float(now or 0)):
        waits = "a coin came into the wallet as this run went on (or the wallet could not be read again)"
    else:
        coming = await _buy_coming(svc, cfg, wallet, got[2], float(now or 0))
        if coming is not None:  # in fixed words where a coin would be named: said once a day whatever the coin
            waits = coming["why"] if coming["failed"] else (
                "the wallet bought a coin moments ago that has not shown in it yet (or a transaction of moments ago "
                "cannot be read yet)")  # fmt: skip
    if waits:
        line = (f"[book] stop {(a.wallet or '')[:6]} ({a.sniper_id}) waits: {waits}, and a stopped sniper sells "
                "nothing: it keeps running, and a later run stops it once the wallet holds nothing")  # fmt: skip
        if store is not None and now:
            _tell_once_a_day(store, notifier, notes, line, float(now))
        else:
            notifier.send(notes.write(line, "decision"))
        return None if coins is None or coming is not None else False
    await _do(svc, notifier, notes, "stop", a, store, now)
    return True


# A retire undone by a coin bought while its stop went out starts the sniper again (a stopped sniper sells nothing):
# this many tries, RESTART_PAUSE_SECS apart, each RESTART_SECS at most (OKTech's client waits out a rate limit for up to
# three minutes a call, and the machine ends the book's unit after four). 22 Nov audit: one try, its failure swallowed,
# and the owner was told it had started.
RESTART_TRIES = 2
RESTART_PAUSE_SECS = 2.0
RESTART_SECS = 45.0
# after the tries failed, OKTech's own list is read once, this long at most: a start whose answer came too late, or a
# second start refused because the first went through, left the sniper running (review of 22 Nov: the owner was told
# the start had failed, with a /sell line, while it ran)
RESTART_CHECK_SECS = 20.0
# the snipers such a start failed for, or was answered only by OKTech's list: {sniper id: {"ts": when, "mints": the
# coins seen then}}. Written before the start (a run cut off on its way leaves it for the next one); the plan starts
# each while the wallet holds a coin (BookInputs.restart), and one OKTech lists running again, or not at all, leaves it
RESTART_KEY = "book:restart"


def _restarts(store, snipers: list[dict]) -> set[str]:
    """The snipers RESTART_KEY holds that OKTech still lists stopped (idle, or stopping on its way there); the rest
    leave the record. Nothing when it cannot be read."""
    try:
        rec = dict(store.coverage(RESTART_KEY) or {})
    except Exception:  # noqa: BLE001
        return set()
    stopped = {str(s.get("id")) for s in snipers if str(s.get("status")) in ("idle", "stopping")}
    keep = {sid: v for sid, v in rec.items() if sid in stopped}
    if keep != rec:
        with contextlib.suppress(Exception):
            store.set_coverage(RESTART_KEY, keep)
    return set(keep)


def _mark_restart(store, sid: str, now: float, mints: list[str], pending: bool) -> None:
    with contextlib.suppress(Exception):
        rec = dict(store.coverage(RESTART_KEY) or {})
        if pending:
            rec[sid] = {"ts": int(now), "mints": mints}
        else:
            rec.pop(sid, None)
        store.set_coverage(RESTART_KEY, rec)


async def _start_again(svc, sid: str) -> str | None:
    """Start `sid` again, RESTART_TRIES tries: None once OKTech has answered a start, else what the last try said. A
    try that fails here may have gone through there (its answer lost or late): `_listed_buying` asks OKTech's list."""
    said = ""
    for attempt in range(RESTART_TRIES):
        try:
            await asyncio.wait_for(svc.oktech_task("start", sid), RESTART_SECS)
            return None
        except Exception as exc:  # noqa: BLE001 - tried again, then told
            said = f"{type(exc).__name__}: {str(exc)[:120]}".rstrip(": ")
            if attempt + 1 < RESTART_TRIES:
                await asyncio.sleep(RESTART_PAUSE_SECS)
    return said


async def _listed_buying(svc, sid: str) -> bool:
    """Whether OKTech's own list shows `sid` buying again, read once (RESTART_CHECK_SECS at most): a start whose answer
    was lost went through. False when the list does not answer: told as it was seen here, and the next run starts it."""
    try:
        tasks = (await asyncio.wait_for(svc.oktech_status(), RESTART_CHECK_SECS)).get("snipers") or []
    except Exception:  # noqa: BLE001 - not known
        return False
    return any(str(t.get("id")) == str(sid) and str(t.get("status")) in BUYING_STATUSES for t in tasks)


TOLD_KEY = "book:told"  # the lines of today that Telegram has taken: {"day": "YYYY-MM-DD", "lines": [...]}


def _tell_once_a_day(store, notifier: Notifier, notes: NoteSink, line: str, now: float) -> None:
    """A line for the owner that every run would send again while its cause lasts (a create OKTech refuses): written
    to the notes once a day, in the words a note holds (NoteSink.stored: the check looked for the raw text and never
    found one with a line break or a trailing space), and sent until Telegram has taken it once that day (the note
    used to be written before the send, so a message that was not taken counted as told)."""
    line = notes.stored(line)
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    try:
        rec = store.coverage(TOLD_KEY) or {}
    except Exception:  # noqa: BLE001 - not known: told again, never lost
        rec = {}
    told = set(rec.get("lines") or []) if rec.get("day") == day else set()
    text = None if notes.has_today(line, now) else notes.write(line, "decision")
    if line in told:
        return
    if isinstance(notifier, RunMessage):  # a copylist run: told once Telegram takes the run's one message
        notifier.send(text or line, taken=lambda: _mark_told(store, day, line))
        return
    if notifier.send(text or line):
        with contextlib.suppress(Exception):
            store.set_coverage(TOLD_KEY, {"day": day, "lines": sorted(told | {line})[-100:]})


def _mark_told(store, day: str, line: str) -> None:
    """`line` told on `day` (TOLD_KEY), beside the lines told before it: read again here, since a run's one message
    marks its lines one after another."""
    with contextlib.suppress(Exception):
        rec = store.coverage(TOLD_KEY) or {}
        told = set(rec.get("lines") or []) if rec.get("day") == day else set()
        store.set_coverage(TOLD_KEY, {"day": day, "lines": sorted(told | {line})[-100:]})


# 19 Nov: 191 of the key's 200 snipers were the book's own and ended (OKTech: "finished"), and nothing ever deleted
# one: a retire deletes only a sniper the book itself stops after its buy. From 11:40 UTC OKTech refused every new
# sniper ("TASK_LIMIT: This key already has 200 snipers. Delete some before creating more").
PRUNE_PER_RUN = 30
# The longest the clean-up may take in one run, in seconds. The machine ends the book's unit after four minutes, and
# OKTech's client waits out a rate limit for up to three minutes a call: housekeeping never holds up the run's
# creates, starts and watch.
PRUNE_SECS = 45.0
PRUNE_REFUSALS = 3  # this many snipers that OKTech will not delete end the run's clean-up too
# The book's ended snipers as the last run saw them: {"ids": [...], "ts": when}. A sniper is deleted only when the run
# before already saw it ended. OKTech counts a sniper's attempts, so one can read "finished" while its last buy is
# still on its way: five minutes on that buy is in the wallet, and the wallet check keeps its sniper (a review, 19 Nov).
ENDED_KEY = "book:ended"


def _one_sniper_refused(exc: BaseException) -> bool:
    """OKTech answered about this one sniper (it will not delete it): the next one can still be tried. Not so when it
    gave no answer in time, the network failed, it asked us to slow down or its server broke: the next delete would
    meet the same."""
    from ..oktech import OktechError

    return (isinstance(exc, OktechError) and 400 <= int(exc.status or 0) < 500 and exc.status != 429
            and exc.code not in ("NETWORK", "RATE_LIMITED"))  # fmt: skip


async def _prune_ended(svc, wallet: str, notes: NoteSink, snipers: list[dict], store, now: float,
                       strays: set[str] | frozenset = frozenset(), tape_behind: bool = False,
                       wanted: set[str] | None = None,
                       unrecorded: set[str] | frozenset = frozenset()) -> int:  # fmt: skip
    """Delete the book's own snipers that have ended (positions.SPENT_STATUSES: they buy and sell nothing more), and,
    given the wallets the plan keeps a sniper for (`wanted`, first six characters), its stopped ("idle") snipers of any
    other wallet (19 Nov: 8 such tasks were left on the key, one since 9 Nov, a slow leak toward OKTech's 200; a wallet
    that comes back gets a new sniper in a second, its buy counter at zero), the
    oldest first and at most PRUNE_PER_RUN a run; how many went. Only one the run before already saw ended
    (ENDED_KEY), only while the wallet holds nothing a sniper of ours may hold (a wallet that could not be read counts
    as holding; a stray and the owner's own coin are none, `_owners_coins`; beside a coin read as the owner's, never a
    sniper with no fee record, `unrecorded`, which may be the one that bought it) and the tape
    is not behind (`tape_behind`: it could not show a buy of ours that is seconds old). Never a sniper that is not the
    book's by its name, one that still runs or waits, or one OKTech marks failed (that one is kept for someone to look
    at). Housekeeping: written down, never sent to the owner. A sniper OKTech will not delete is passed over
    (PRUNE_REFUSALS of them end the run's clean-up); no answer in PRUNE_SECS, or a failure that is not about the one
    sniper, ends it at once, and the next run goes on with the rest."""
    dropped: set[str] = set()  # stopped snipers of wallets the plan no longer copies
    for s in snipers:
        m = BOOK_NAME_RE.match(str(s.get("name") or ""))
        if s.get("id") and m and wanted is not None and str(s.get("status")) == "idle" and m["w6"] not in wanted:
            dropped.add(str(s["id"]))
    ended = sorted(
        {
            str(s["id"])
            for s in snipers
            if s.get("id") and BOOK_NAME_RE.match(str(s.get("name") or "")) and str(s.get("status")) in SPENT_STATUSES
        }
        | dropped
    )
    try:
        seen = {str(i) for i in (store.coverage(ENDED_KEY) or {}).get("ids") or []}
        store.set_coverage(ENDED_KEY, {"ids": ended, "ts": int(now or 0)})
    except Exception:  # noqa: BLE001 - what the run before saw is not known: nothing is deleted this run
        return 0
    due = [sid for sid in ended if sid in seen]
    if not due or tape_behind:
        return 0
    got = await _wallet_now(svc, wallet, strays, store)
    if got is None or got[0] or _tape_holds(store, wallet, float(now or 0)):
        return 0
    theirs = bool(got[1])
    if theirs:  # beside a coin read as the owner's, a sniper with no fee record may be the one that bought it
        due = [sid for sid in due if sid not in unrecorded]
        if not due:
            return 0
    done, refused, until, gone_dropped = 0, [], time.monotonic() + PRUNE_SECS, 0
    for sid in due[:PRUNE_PER_RUN]:
        try:
            await asyncio.wait_for(svc.oktech_task("delete", sid), max(0.01, until - time.monotonic()))
            done += 1
            gone_dropped += sid in dropped
        except Exception as exc:  # noqa: BLE001 - refused, or no answer in time
            refused.append(f"{type(exc).__name__}: {str(exc)[:120]}".rstrip(": "))
            if not _one_sniper_refused(exc) or len(refused) >= PRUNE_REFUSALS:
                break
    line = (f"[book] deleted {done} of its ended snipers on OKTech ({len(ended) - done} left): each had ended by the "
            "run before and the wallet holds nothing" + (" of ours" if theirs else ""))  # fmt: skip
    if gone_dropped:
        line += f"; {gone_dropped} of them stopped, of a wallet it no longer copies"
    if refused:
        line += f"; {len(refused)} would not go ({refused[0]})"
    if done or not notes.has_today("[book] deleted 0 of its ended snipers", now):
        notes.write(line, "info")
    return done


async def _retire(
    svc,
    wallet: str,
    notifier: Notifier,
    notes: NoteSink,
    a,
    store=None,
    now: float | None = None,
    strays: set[str] | frozenset = frozenset(),
    unrecorded: set[str] | frozenset = frozenset(),
    *,
    cfg: Config | None = None,
    read_at: float | None = None,
) -> bool:
    """Stop and delete a sniper that made its relied-on buy, once the wallet holds nothing it may hold; True when it is
    gone. The holdings are read before the stop and again after it (with the tape): a coin bought in between gets its
    sniper started again and nothing is deleted (a stopped sniper sells nothing, so its coin would be stranded). That
    start is tried RESTART_TRIES times; when it fails the owner is told so, with the coin's /sell line, and the next run
    starts the sniper while the wallet holds a coin (RESTART_KEY), the book still copies its wallet and no stop holds
    (the plan's rule: running, it also buys). A start only OKTech's list vouches for is told as started, and stays on
    that record until a run finds the sniper running. The owner's own coins are none of its coins, each reading weighed
    on its own amounts (`_owners_coins`), unless the bot holds no fee record of it (`unrecorded`). Both readings are
    followed by the look at the chain a plan's stop makes (`_buy_coming`: a buy into a coin the tape does not follow
    is in neither): before the stop it makes the retire wait, after it the sniper is started again; the first reading
    comes SECOND_READ_SECS after the run's own (`read_at`), the second as long after the stop."""
    w6, sid = (a.wallet or "")[:6], a.sniper_id
    now = float(now if now is not None else 0)
    blind = sid in unrecorded  # no fee record of it: a coin read as the owner's may be its own

    await _settle(read_at)
    got = await _wallet_read(svc, wallet, strays, store)
    coins = _may_hold(got, blind)
    if coins is None or coins or _tape_holds(store, wallet, now):
        notes.write(f"[book] retire {w6} ({sid}) waits: the wallet holds a coin again (or could not be read)", "info")
        return False
    coming = await _buy_coming(svc, cfg, wallet, got[2], now)
    if coming is not None:
        notes.write(f"[book] retire {w6} ({sid}) waits: {coming['why']}", "info")
        return False
    with contextlib.suppress(Exception):  # an idle task may refuse a stop; the delete is what counts
        await svc.oktech_task("stop", sid)
    # a buy the sniper sent just before its stop lands a moment after it: read at once, the wallet and the chain showed
    # nothing yet and the sniper was deleted with its coin on the way (third round of the 22 Nov audit)
    await asyncio.sleep(SECOND_READ_SECS)
    got = await _wallet_read(svc, wallet, strays, store)
    coins = _may_hold(got, blind)
    held = coins is None or bool(coins) or _tape_holds(store, wallet, now)
    coming = None if held else await _buy_coming(svc, cfg, wallet, got[2], now)
    if held or coming is not None:
        mints = [str(c["mint"]) for c in coins or [] if c.get("mint")] or list((coming or {}).get("coins") or [])
        if store is not None:
            _mark_restart(store, sid, now, mints, pending=True)
        failed = await _start_again(svc, sid)
        listed = failed is not None and await _listed_buying(svc, sid)
        if failed is None or listed:
            # a start OKTech answered leaves nothing to start. One only its list vouches for stays on record: had the
            # list lagged behind the stop (or the sniper read "starting" and never came up) it would stay stopped beside
            # its coin with no run to start it again; the next run starts it then, and drops the record once OKTech
            # lists it running (`_restarts`)
            if store is not None and not listed:
                _mark_restart(store, sid, now, mints, pending=False)
            notifier.send(notes.write(f"[book] retire {w6} ({sid}) undone: a coin appeared while it stopped; started again "
                                      "so it can sell it", "decision"))  # fmt: skip
            return False
        coin = f" ({', '.join(m[:8] for m in mints)})" if mints else ""
        sell = f" Sell it now: /sell {mints[0]}" if len(mints) == 1 else ""
        # the plan starts it again only while the book still copies its wallet and no stop holds (running, it also
        # buys for that wallet): the line promises no more than that (review of 22 Nov)
        notifier.send(notes.write(f"[book] retire {w6} ({sid}) undone: a coin appeared while it stopped{coin}, and its "
                                  f"start after the stop failed ({failed}): nothing sells that coin while it stays "
                                  f"stopped; the next run tries to start it again, unless the book no longer copies "
                                  f"{w6} by then or a stop holds (then /sell, or a start in OKTech, sells it).{sell}",
                                  "decision"))  # fmt: skip
        return False
    try:
        await svc.oktech_task("delete", sid)
    except Exception as exc:  # noqa: BLE001
        line = (f"[book] retire {w6} ({sid}) failed: it could not be deleted ({type(exc).__name__}: {str(exc)[:120]}); "
                "no replacement this run")  # fmt: skip
        if now and notes.has_today(f"[book] retire {w6} ({sid}) failed", now):
            notes.write(line, "info")
        else:
            notifier.send(notes.write(line, "decision"))
        return False
    notifier.send(notes.write(f"[book] retire {w6} {a.arm or ''} ({sid}) — {a.reason}", "decision"))
    return True
