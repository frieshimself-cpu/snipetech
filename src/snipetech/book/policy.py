"""The book's policy as a pure function. Inputs in, a plan of actions out, every action with its reason.
Order: stops first (equity floor, day stop, daily risk, the owner's wallet-wide guard), then the diff between the wanted
set and the snipers that exist. The book's own stops are the owner's /risk values where the owner set them (BookStops,
book/switch.book_stops): a stop the owner switched off never halts the book.
It never stops a sniper while the wallet holds a coin one of ours may hold, and never creates or starts under a stop.
The coins that are no sniper's (a stray, the owner's own hand-bought coin) are left out of `holdings` by the runner
(book/run.py), as /stop leaves them out.
With [book] source "copylist" the wanted wallets are the daily copy list's, a wallet per trader (book/copylist.py), each
on the copy list's own arm, fill and exit and without the verdicts' bar; the stops and the rest are the same."""

from __future__ import annotations

import json
import math
import re
import time
from dataclasses import dataclass, field, replace

from ..analysis.actors import group_actors
from ..analysis.lab import EXIT_MIN_TEST
from ..config import BookConfig
from ..exits_menu import EXIT_MENU_VERSION, exit_family
from ..fees import sent_bid
from ..oktech import validate_exit
from ..positions import SPENT_STATUSES, WRAP_TOPUP, curve_buy_beside_topup, curve_plain_need, is_active
from ..qualify.non_coin import reason as non_coin_reason
from .copylist import COPYLIST_ARM, COPYLIST_EXIT_NAME, COPYLIST_EXIT_PARAMS, COPYLIST_SOURCE

# the book creates its snipers through list_copy_sniper with label "book" and tag "arm:<arm>", so OKTech shows
# "snipetech copy book <wallet6> arm:<arm>"; measure.arm_for reads the same tag
BOOK_NAME_RE = re.compile(r"^snipetech copy book (?P<w6>\S+) arm:(?P<arm>[A-Za-z0-9_-]+)")


@dataclass(frozen=True)
class ExitChoice:
    """The exit a new book sniper gets. `params` None means the preset by name: lab, the very call the book always
    made. `source`: "fixed" ([book] exit_mode fixed), "lab" (per_wallet, lab kept, `reason` says why), "wallet" (the
    wallet's own exit, `params` in the lab's form, `reason` with the held-out numbers that chose it) or "copylist" (the
    copy list's own exit, [book] source copylist: COPYLIST_EXIT)."""

    name: str
    params: dict | None
    source: str
    reason: str


FIXED_EXIT = ExitChoice("lab", None, "fixed", "lab for every wallet ([book] exit_mode fixed)")
# every copy list sniper's exit ([book] source copylist): the plain 10 s sale the copy list's paper scored, with the
# stop-loss oktech.validate_exit asks of a timed exit (book/copylist.py)
COPYLIST_EXIT = ExitChoice(
    COPYLIST_EXIT_NAME,
    dict(COPYLIST_EXIT_PARAMS),
    "copylist",
    "the copy list's: sold 10 s after the buy, not when the leader sells, with a 35 % stop behind the timer",
)


def copylist_exit() -> ExitChoice:
    """COPYLIST_EXIT with params of its own, as exit_for gives each wallet its own: a create's exit shares no dict with
    another create's or with COPYLIST_EXIT."""
    return replace(COPYLIST_EXIT, params=dict(COPYLIST_EXIT.params or {}))


def _plan_dict(copy_plan: dict | str | None) -> dict | None:
    if isinstance(copy_plan, str):
        try:
            copy_plan = json.loads(copy_plan)
        except ValueError:
            return None
    return copy_plan if isinstance(copy_plan, dict) else None


def _sol(x) -> str:
    return f"{float(x):+.3g}"


def exit_for(copy_plan: dict | str | None, cfg: BookConfig) -> ExitChoice:
    """The exit a wallet's next new sniper gets. With [book] exit_mode "fixed" (the default, and any other word): lab.
    With "per_wallet": the wallet's own exit from its verdict's copy plan only when the lab kept it on unseen moments
    of today's exit menu, its family is in [book] verified_exits and oktech.validate_exit finds nothing unsafe in it;
    otherwise lab, sent by name, with the reason in plain words. Only new snipers get it: a running one is never
    stopped because its verdict's exit changed."""
    if cfg.exit_mode != "per_wallet":
        return FIXED_EXIT
    plan = _plan_dict(copy_plan) or {}
    name, n, gain = plan.get("exit_name"), plan.get("exit_test_n"), plan.get("exit_gain_sol")

    def lab(why: str) -> ExitChoice:
        return ExitChoice("lab", None, "lab", why)

    if plan.get("exit_source") is None:
        return lab("no exit choice in its verdict")
    if plan["exit_source"] != "wallet" or not name or name == "lab":
        if plan.get("exit_candidate"):
            nums = f" ({_sol(gain)} SOL a trade, n {n})" if gain is not None else ""
            return lab(f"{plan['exit_candidate']} did not beat lab on its unseen trades{nums}")
        if n is not None and int(n) < EXIT_MIN_TEST:
            return lab(f"too few unseen trades ({int(n)}) to choose another exit")
        return lab("lab did best for it")
    if plan.get("exit_menu") != EXIT_MENU_VERSION:
        return lab(f"its exit {name} was chosen on another exit menu ({plan.get('exit_menu')})")
    if exit_family(name) not in set(cfg.verified_exits or ()):
        return lab(f"{name} has not been seen working live yet")
    params = plan.get("exit_params") if isinstance(plan.get("exit_params"), dict) else None
    problems = validate_exit(params)
    if problems or params is None:
        return lab(f"{name} cannot be sent: {'; '.join(problems)}")
    lower = plan.get("exit_gain_lower")
    why = f"its own: {_sol(gain or 0)} SOL a trade over lab on {n} unseen trades" + (
        f", at least {_sol(lower)}" if lower is not None else ""
    )
    return ExitChoice(str(name), dict(params), "wallet", why)


@dataclass(frozen=True)
class BookStops:
    """The book's own book-wide stops as they apply: the equity floor, the day stop and the daily cap of SOL bought,
    each None when off, and whose the floor and the day stop are ("config": the config file's [book] value; "owner": the
    owner's /risk, operator/RISK). The server's config file pins every default and changing one needs SSH, which the
    owner does not do (7 Nov), so the owner's word in operator/RISK wins, value by value. The daily cap halts the book
    for the day (it does not size a fill), so it follows the day stop's off: it is None only while the owner's day stop
    is off, never because the owner set the day stop to a number."""

    floor_sol: float | None
    day_stop_sol: float | None
    daily_risk_sol: float | None
    floor_from: str = "config"
    day_from: str = "config"

    @classmethod
    def pinned(cls, b: BookConfig) -> BookStops:
        """The config's [book] values, as the book always applied them."""
        return cls(float(b.equity_floor_sol), float(b.day_stop_sol), float(b.daily_risk_sol))


@dataclass
class BookInputs:
    equity_sol: float | None
    day_realised_sol: float
    day_risk_used_sol: float
    qualified: list[dict]  # latest verdicts with status qualified
    live: dict[str, dict]  # wallet_live rows by wallet
    bid_model: dict[str, dict]  # bid_model rows by arm
    snipers: list[dict]  # OKTech tasks: id, name, status
    holdings: list[dict]  # the coins a sniper of ours may hold: the runner leaves out strays and the owner's own coins
    now: float
    stopped: bool = False  # the owner's /stop flag is set: kill mode until /resume
    switched_on: bool = True  # the owner's switch ([book] enabled or /book on); off = stop the book's own snipers
    holders: set[str] | None = None  # leaders (first 6 chars) whose buys the held coins copied; None = not traceable
    other_copies: set[str] = field(default_factory=set)  # leaders an active sniper that is not the book's copies
    buys_by_sniper: dict[str, int] = field(default_factory=dict)  # book sniper id -> buys it has made (from the tape)
    # wallets paused on their live losses in earlier runs (coverage book:paused): reason, ts, lab_version and the [book]
    # source that wrote it (none: verdict mode's); a record pauses only in its own source (pause_applies)
    paused: dict[str, dict] = field(default_factory=dict)
    # the tape shows a buy of ours not yet seen sold (it is ahead of the wallet read by seconds): counts as holding
    tape_holding: bool = False
    holdings_known: bool = False  # the wallet's holdings were read this run: retiring a sniper needs them, and none
    # the owner's wallet-wide guard holds (operator/risk_guard.py: the day 1 SOL down or the wallet under 10 SOL): a
    # kill like the book's own stops, so nothing is created or started, and with the wallet holding nothing every book
    # sniper stops; while it holds a coin of ours (holders None: not traceable) every book sniper is kept, as under the
    # book's own stops, and each can still buy up to max_buys_per_sniper
    guard: bool = False
    # the book's own floor, day stop and daily cap as they apply (book/switch.book_stops: the owner's /risk values where
    # set); None: the config's [book] values
    stops: BookStops | None = None
    # what can pay a buy, as this run read it: the wallet's plain SOL and its wrapped SOL (None: not read, which says
    # nothing). The equity above also holds the coins' value and is for the floor alone
    native_sol: float | None = None
    wsol: float | None = None
    # which wallets buy together, as qualify kept it (qualify/one_actor.actor_links): wallet -> the wallets its record
    # ties it to (its companions, the wallets it was chosen over, the one it yields to), by full address, for the
    # qualified wallets and the leaders of our own snipers. Wallets tied together are one actor (analysis/actors.py)
    # and get one sniper. {}: nothing known, every wallet is booked by itself as before 13 Nov
    actors: dict[str, list[str]] = field(default_factory=dict)
    # which wallets are twins, as qualify kept it (qualify/one_actor.twin_links): wallet -> the wallets that trade its
    # signal a minute apart (analysis/twins.py), for the same wallets as `actors`. A wallet gets no sniper while a twin
    # of it has one. Kept apart from `actors` and tied two by two (actor_members). {}: no twins known
    twins: dict[str, list[str]] = field(default_factory=dict)
    # qualified wallets that traded a non-coin (a dollar coin, wrapped SOL) on the tape in the last week, each with
    # what it traded in words (qualify/non_coin.non_coin_traders). OKTech's copy mode follows a wallet into such a swap
    # and cannot be told not to (14 Nov: 50 failed sends), so such a wallet gets no sniper and the one it has is
    # stopped like any wallet that left the ranking (never while our wallet holds a coin). {}: none known
    non_coin: dict[str, str] = field(default_factory=dict)
    # book snipers a retire stopped while a coin came into the wallet and that could not be started again (run._retire,
    # run.RESTART_KEY): a stopped sniper sells nothing, so each is started while the wallet holds a coin
    restart: set[str] = field(default_factory=set)
    # book snipers that may have bought a coin the runner left out of `holdings` as the owner's own: that coin is told
    # by the fees of the snipers on record (measure/ours.owner_coins), and these have no fee on record here (run.py, as
    # /stop's operator/commands._unrecorded). Each is kept like a holder: never stopped, never retired
    may_hold: set[str] = field(default_factory=set)
    # copylist mode (run._copylist_inputs): the wallets the copy list traded names (None: not known, or verdict mode).
    # A sniper no longer wanted whose wallet it does not name is NOT_LISTED, never "dropped out of the ranking"
    listed: frozenset[str] | None = None
    # copylist mode: wallets the run left out of the rows, each with why in the owner's words (the owner's drop takes
    # its whole trader out: copylist.dropped_traders); their snipers' stops, and keeps for a coin, say it
    left_out: dict[str, str] = field(default_factory=dict)


GUARD_KILL = "wallet-wide guard"  # the kill reason while the owner's guard holds (its own line says why)


OVERLAP_REASON = "another sniper on this OKTech wallet already copies it: one buy per signal per wallet"
ONE_SNIPER = "one signal, one sniper"  # why no sniper is added for a second wallet of an actor


def actor_members(actors: dict[str, list[str]], wallets: list[str],
                  twins: dict[str, list[str]] | None = None) -> dict[str, frozenset[str]]:  # fmt: skip
    """Each of `wallets` with every wallet of its actor (itself among them), from what qualify kept (`actors`,
    BookInputs.actors). Wallets are one actor when either one's record names the other, or both name a third
    (analysis.actors.group_actors: up to ACTOR_MAX wallets an actor). A wallet nothing ties to another is absent.
    `twins` (BookInputs.twins) are added after that, two by two: a wallet and each twin either one's record names.
    They never go through the grouping, where a tie more can push an actor past ACTOR_MAX and undo a join: with them
    a wallet has every member it had without them, and its twins."""
    wanted = set(wallets)
    out: dict[str, frozenset[str]] = {}
    if actors:
        for g in group_actors([*wallets, *actors], actors):
            if len(g.members) > 1:
                out.update({w: g.members for w in g.wallets})
    out = {w: m for w, m in out.items() if w in wanted}
    for a, others in (twins or {}).items():
        for b in others:
            for w, twin in ((a, b), (b, a)):
                if w in wanted and w != twin:
                    out[w] = out.get(w, frozenset({w})) | {twin}
    return out


RETIRE_REASON = "made its buy and holds nothing: replaced so its spare buys are never needed"
RESTART_REASON = "its retire stopped it as a coin came in and the start after failed: started so it can sell the coin"
SPENT_REASON = "spent; a new sniper replaces it"


def switched_reason(copylist: bool) -> str:
    """Why a stopped sniper made under the other [book] source is replaced while the wallet holds nothing: it is never
    started again on that source's arm, fill and exit (review of 5 Dec). Worded for the source the book trades now."""
    if copylist:
        return (
            "stopped, and made before the switch to the copy list: replaced on the list's terms, never started on "
            "its old ones"
        )
    return "stopped, and made for the copy list: replaced on the verdicts' terms, never started on the list's"


# 17-19 Nov: the wallet was empty and the owner's floor off. The book made a sniper for each ranked wallet about every
# ten minutes; each ended within minutes without a buy (OKTech: "finished") and the next run made another: 165 snipers
# in two days, two messages to the owner for each, until OKTech refused ("TASK_LIMIT: This key already has 200
# snipers"). A sniper is made only while the wallet, once the sniper runs, can pay one curve buy of its fill
# (positions.curve_buy_beside_topup): a curve buy is paid in plain SOL with its costs beside it, and OKTech keeps 1.1
# times the buy wrapped, from plain SOL, while a sniper runs (22 Nov audit: the agents' snapshot rule, which also
# counted a PumpSwap buy from wrapped SOL, made a sniper whose every curve copy failed beside that top-up). The value
# of a coin pays nothing (the first version of this rule read the equity, and with the wallet's worth in an unsold coin
# the loop went on: the review of 19 Nov). A balance that was not read says nothing, and a sniper that exists is left
# as it is.
CANNOT_PAY = "the wallet cannot pay"
WAITS_FOR_MONEY = "waits until the wallet can pay its buy"  # a wallet of the same actor as one that cannot be paid for


def relied_buys(cfg: BookConfig) -> int:
    """The buys the book relies on per sniper: retire_after_buys, but never the buy that uses up OKTech's cap (DTAU
    and 4siK were that buy, and OKTech managed no exit for either), so at most max_buys_per_sniper - 1, at least 1."""
    return max(1, min(int(cfg.retire_after_buys), int(cfg.max_buys_per_sniper) - 1))


def copied_leaders(rec: dict) -> set[str]:
    """The wallets a sniper copies, from our own record of it (OKTech's task documents carry no config): the payload's
    ctbotWallets, or the source of a copy sniper whose payload does not say."""
    payload = rec.get("payload") or {}
    out = {str(w["address"]) for w in payload.get("ctbotWallets") or [] if isinstance(w, dict) and w.get("address")}
    if not out and rec.get("kind") in ("copy", "vcopy") and rec.get("source"):
        out.add(str(rec["source"]))
    return out


@dataclass
class Action:
    kind: str  # create | start | stop | retire (stop, delete, replace) | keep | skip | kill
    wallet: str | None
    arm: str | None
    fill_sol: float | None
    sniper_id: str | None
    reason: str
    min_sol: float | None = None  # create: the wallet's own floor from its verdict's copy plan (SOL); None = the book's
    exit: ExitChoice | None = None  # create: the exit the new sniper gets (exit_for); a running sniper keeps its own


@dataclass
class BookPlan:
    actions: list[Action] = field(default_factory=list)
    kill_reason: str | None = None
    ranked: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    paused: dict[str, str] = field(default_factory=dict)  # wallets live-paused this run: kept paused by the runner
    # the wallets (first six characters) the plan keeps a sniper for: a stopped book sniper of any other wallet is
    # no longer wanted, and the runner's clean-up may delete it (run._prune_ended)
    wanted: set[str] = field(default_factory=set)


def _lab_version(q: dict) -> int | None:
    plan = q.get("copy_plan")
    v = plan.get("lab_version") if isinstance(plan, dict) else None
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def pause_applies(rec: dict | None, copylist: bool) -> bool:
    """A live pause record (coverage book:paused) counts only in the [book] source that wrote it, its `source` (none:
    verdict mode's). The version it was paused under is a lab's (2) in verdict mode and a list's day (20261205) in
    copylist mode, and the two never compare. Recent live losses pause a wallet in both (live_pause_reason)."""
    return bool(rec) and (rec.get("source") == COPYLIST_SOURCE) == copylist


def still_paused(q: dict, rec: dict | None, copylist: bool = False) -> bool:
    """A wallet paused earlier stays paused until a verdict from a newer lab than the one it was paused under (in
    copylist mode, a newer day's list); a record the other [book] source wrote does not pause it (pause_applies)."""
    if not pause_applies(rec, copylist):
        return False
    now_v, then_v = _lab_version(q), rec.get("lab_version")
    return not (now_v is not None and (then_v is None or now_v > int(then_v)))


def arm_fee_sol(arm: dict) -> float:
    return float(arm.get("priority") or 0.0) + float(arm.get("tip") or 0.0)


def arm_bid(arm: dict) -> dict[str, float]:
    """The buy bid a new sniper on this arm is sent, as the fee policy's floor: the arm's whole fee (priority + tip as
    written in [book] bid_arms) with the priority at OKTech's minimum and the rest in the tip (fees.sent_bid). OKTech
    charges a task's buy priority again on every sell and on every failed duplicate sell, and a tip once (12 Nov). The
    control arm (0.001 + 0.002) is unchanged; the paid arm (0.02 + 0.02) goes out as 0.001 + 0.039. The fee the 3 %
    rule sizes on (arm_fee_sol) is the same SOL."""
    priority, tip = sent_bid(arm.get("priority"), arm.get("tip"))
    return {"buy_priority": priority, "buy_tip": tip}


def fill_for(arm: dict, cfg: BookConfig) -> float | None:
    """The smallest fill that keeps the arm's fee at or under max_fee_share, inside [fill_min, fill_max]; None when impossible."""
    need = arm_fee_sol(arm) / cfg.max_fee_share if cfg.max_fee_share > 0 else cfg.fill_min_sol
    fill = max(cfg.fill_min_sol, need)
    if fill > cfg.fill_max_sol + 1e-12:
        return None
    return round(min(fill, cfg.fill_max_sol), 6)


def arm_retired(arm: dict) -> bool:
    """A retired arm stays in the config only so measure can tell its old fills by their fee; the book never uses it."""
    v = arm.get("retired", False)
    return v.strip().lower() in ("1", "true", "yes", "on") if isinstance(v, str) else bool(v)


def usable_arms(cfg: BookConfig) -> dict[str, float]:
    return {
        name: f
        for name, arm in cfg.bid_arms.items()
        if name != COPYLIST_ARM and not arm_retired(arm) and (f := fill_for(arm, cfg)) is not None
    }


NO_COPYLIST_FILL = "no copy list fill is set"  # [book] copylist_fill_sol is not a positive number: no sniper is made
NO_COPYLIST_FLOOR = "no copy list floor is set"  # [book] copylist_min_leader_sol is not a positive number: the same
NOT_LISTED = "not on the copy list"  # in copylist mode, the stop of a sniper whose wallet the list does not name


def _positive(value: object) -> bool:
    """A positive finite number (a copy list setting that is set)."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(v) and v > 0


def copylist_unset(cfg: BookConfig) -> str | None:
    """Why copylist mode books nobody, in the owner's words, or None: the copy list's fill ([book] copylist_fill_sol)
    or its floor ([book] copylist_min_leader_sol, the smallest buy of a trader's it copies) is 0 or less or not a
    finite number, or the floor is one OKTech's minSol, kept to three decimals (oktech.py), makes 0. Nothing stands in
    for either: a floor of 0 would copy every dust buy, which the copy list's paper never scored, and [book]
    min_copy_sol is the strategist's."""
    fill = _positive(cfg.copylist_fill_sol)
    floor = _positive(cfg.copylist_min_leader_sol) and round(float(cfg.copylist_min_leader_sol), 3) > 0
    if fill and floor:
        return None
    return NO_COPYLIST_FLOOR if fill else NO_COPYLIST_FILL if floor else "no copy list fill or floor is set"


def copylist_arms(cfg: BookConfig) -> dict[str, float]:
    """Copylist mode's arm table: the copy list's arm at [book] copylist_fill_sol exactly, the size its paper scored
    (the fee-share rule would make 0.2 SOL at its 0.01 SOL bid a 0.33 SOL buy). Empty while that fill or the list's
    floor is not set (copylist_unset): then no sniper is made."""
    return {} if copylist_unset(cfg) else {COPYLIST_ARM: float(cfg.copylist_fill_sol)}


def best_arm(bid_model: dict[str, dict], cfg: BookConfig, min_n: int = 30) -> str:
    """The arm that buys the best position once it has min_n fills; control until then."""
    usable = usable_arms(cfg)
    candidates = [(float(m.get("p75_pos")), name) for name, m in bid_model.items()
                  if name in usable and (m.get("n") or 0) >= min_n and m.get("p75_pos") is not None]  # fmt: skip
    if not candidates:
        return "control" if "control" in usable else (next(iter(usable)) if usable else "control")
    return min(candidates)[1]


def plan_floor(copy_plan: dict | str | None) -> float | None:
    """The smallest buy of the leader's to copy, from its verdict's copy plan (min_leader_sol, SOL): it lets a wallet's
    opening buys through and keeps its top-ups out. None for a verdict from before copy plans, or a value that is not
    a positive number."""
    if isinstance(copy_plan, str):
        try:
            copy_plan = json.loads(copy_plan)
        except ValueError:
            return None
    if not isinstance(copy_plan, dict):
        return None
    try:
        v = float(copy_plan.get("min_leader_sol"))
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and v > 0 else None


def live_pause_reason(lv: dict | None, cfg: BookConfig) -> str | None:
    """Why a wallet is paused on its live results, or None. After live_kill_n live trips, a wallet whose one-sided upper
    bound (2 x mean - lower) is below zero has lost even on the kindest reading of its copies: it is not copied,
    whatever its paper score, until those trips leave the measure window."""
    if not lv or lv.get("mean_sol") is None or int(lv.get("n") or 0) < cfg.live_kill_n:
        return None
    mean = float(lv["mean_sol"])
    lower = float(lv["lower_sol"]) if lv.get("lower_sol") is not None else mean
    upper = mean + abs(mean - lower)  # = 2 x mean - lower; a row with lower above mean never widens it downwards
    if upper >= 0:
        return None
    return f"live paused: n {int(lv['n'])}, mean {mean:.3f}, upper {upper:.3f}"


def rank_wallets(qualified: list[dict], live: dict[str, dict], cfg: BookConfig,
                 live_per: float | None = None) -> list[dict]:  # fmt: skip
    """Qualified wallets by live mean (after live_n fills) else paper score; paused on live results or below min_score
    dropped; top max_wallets. `live_per`: the SOL of each live buy, when the paper score is SOL per 1 SOL copy (the
    copy list's mean): the live mean is divided by it, so both are on one scale. The live row holds no sizes (store
    wallet_live: n, mean, lower bound), so the mean is divided by the fill, not each trip by its own buy."""
    rows = []
    for q in qualified:
        w = q.get("wallet")
        if not w:
            continue
        lv = live.get(w) or {}
        if live_pause_reason(lv, cfg):
            continue
        if (lv.get("n") or 0) >= cfg.live_n and lv.get("mean_sol") is not None:
            score, basis = float(lv["mean_sol"]) / (live_per or 1.0), "live"
        else:
            score, basis = float(q.get("score") or 0.0), "paper"
        if score < cfg.min_score:
            continue
        rows.append({"wallet": w, "score": score, "basis": basis, "copy_plan": q.get("copy_plan")})
    rows.sort(key=lambda r: (-r["score"], r["wallet"]))
    return rows[: max(0, int(cfg.max_wallets))]


def assign_arms(ranked: list[dict], bid_model: dict[str, dict], cfg: BookConfig) -> dict[str, str]:
    """Deterministic: the best arm for most wallets, the alternative for the last ceil(explore_share × n) of the ranking."""
    usable = usable_arms(cfg)
    if not usable:
        return {}
    best = best_arm(bid_model, cfg)
    if best not in usable:
        best = next(iter(usable))
    others = [a for a in usable if a != best]
    n_explore = math.ceil(cfg.explore_share * len(ranked)) if others and cfg.explore_share > 0 else 0
    out = {}
    for i, r in enumerate(ranked):
        out[r["wallet"]] = others[0] if i >= len(ranked) - n_explore else best
    return out


def _book_snipers(snipers: list[dict]) -> list[dict]:
    out = []
    for s in snipers:
        m = BOOK_NAME_RE.match(str(s.get("name") or ""))
        if m:
            out.append({**s, "w6": m.group("w6"), "arm": m.group("arm")})
    return out


# OKTech task statuses that still buy: a stopped task reads idle (docs/oktech-audit-2026-11-06.md), a stopping one is
# on its way there, and finished, failed and the rest are done
BUYING_STATUSES = frozenset({"running", "starting"})


def buying_book_wallets(snipers: list[dict]) -> set[str]:
    """The wallets the book's own snipers that can still buy copy, by the six characters their names carry (the book's
    own key for a sniper's wallet): those OKTech reports running or starting. A sniper the owner made by hand is not the
    book's, and a stopped one keeps its local row until it is deleted (review of 7 Nov), so neither is counted."""
    return {s["w6"] for s in _book_snipers(snipers) if str(s.get("status")) in BUYING_STATUSES}


def plan_book(inp: BookInputs, cfg: BookConfig) -> BookPlan:
    plan = BookPlan()
    # [book] source copylist: the rows are the copy list's (book/copylist.py), ranked without the verdicts' bar, and
    # every wanted wallet is on the copy list's arm, fill and exit. The rest of the plan is the verdict mode's
    copylist = cfg.source == COPYLIST_SOURCE
    usable = copylist_arms(cfg) if copylist else usable_arms(cfg)
    for name, arm in cfg.bid_arms.items():
        if copylist or name == COPYLIST_ARM:  # notes on the verdict arms: verdict mode's, never of the copy list's
            continue
        if arm_retired(arm):
            plan.notes.append(f"{name} arm retired: never assigned (kept only so old fills keep their arm)")
        elif name not in usable:
            need = arm_fee_sol(arm) / cfg.max_fee_share if cfg.max_fee_share > 0 else 0
            plan.notes.append(f"{name} arm skipped: its fee {arm_fee_sol(arm):g} SOL needs a {need:.2f} SOL fill to stay under "
                              f"{cfg.max_fee_share:.0%}; fill_max_sol is {cfg.fill_max_sol:g}")  # fmt: skip
    holding = bool(inp.holdings) or inp.tape_holding
    mine = _book_snipers(inp.snipers)

    def holds(s: dict) -> bool:
        """This sniper may be managing the wallet's coin: the coin's buy copied its leader, or the coin cannot be traced
        to a leader (then every book sniper counts as a holder: never strand a coin); or it may have bought the coin
        read as the owner's own (`may_hold`)."""
        return (holding and (inp.holders is None or s["w6"] in inp.holders)) or s["id"] in inp.may_hold

    # why a holder is kept, in the owner's words (the runner's kill line counts the lines ending "never stop a holder")
    a_coin = "the wallet holds a coin" if holding else (
        "the wallet holds a coin that may be its own (no record here of the fees it pays)")  # fmt: skip

    # stops: a stop that is off (the owner's /risk, 7 Nov ~12:10 UTC) never halts the book, and with the floor off the
    # equity is not needed (an unknown one says nothing about a floor there is not)
    st = inp.stops or BookStops.pinned(cfg)
    if inp.stopped:
        plan.kill_reason = "owner /stop"
    elif st.floor_sol is not None and inp.equity_sol is None:
        plan.kill_reason = "equity unknown"
    elif st.floor_sol is not None and inp.equity_sol < st.floor_sol:
        plan.kill_reason = "equity below floor"
    elif st.day_stop_sol is not None and inp.day_realised_sol <= -st.day_stop_sol:
        plan.kill_reason = "day stop"
    elif st.daily_risk_sol is not None and inp.day_risk_used_sol >= st.daily_risk_sol:
        plan.kill_reason = "daily risk used"
    elif inp.guard:  # after the book's own stops, so each keeps the reason it always had
        plan.kill_reason = GUARD_KILL
    elif not inp.switched_on and any(is_active(s.get("status")) for s in mine):
        plan.kill_reason = "book off"  # a running copy sniper keeps buying to its cap until it is stopped
    if plan.kill_reason:
        plan.actions.append(Action("kill", None, None, None, None, plan.kill_reason))
        for s in mine:
            if is_active(s.get("status")):
                if holds(s):
                    plan.actions.append(
                        Action(
                            "keep",
                            s["w6"],
                            s["arm"],
                            None,
                            s["id"],
                            f"{plan.kill_reason}, but {a_coin}: never stop a holder",
                        )
                    )
                else:
                    plan.actions.append(Action("stop", s["w6"], s["arm"], None, s["id"], plan.kill_reason))
        return plan
    dropped: dict[str, str] = {}  # wallet[:6] -> why its sniper is no longer wanted, when it is more than the ranking
    # copylist mode: wallet[:6] -> the copy list's own reason its sniper is no longer wanted (left out by the run, the
    # fill unset, its trader booked through another wallet now), in the stop and in the keep of one kept for a coin
    listed_why: dict[str, str] = {w[:6]: why for w, why in inp.left_out.items()} if copylist else {}
    # copylist mode: the wallets the list names; a sniper no longer wanted whose wallet is not among them is NOT_LISTED
    named = {w[:6] for w in inp.listed} if copylist and inp.listed is not None else None
    kept_paused: set[str] = set()
    # wallets refused for a non-coin whose sniper is still active: ranked like any other, so no other wallet moves up
    # into a place that sniper still fills (a refusal must never add a sniper), and never booked
    refused: set[str] = set()
    active_w6 = {s["w6"] for s in mine if is_active(s.get("status"))}
    for q in inp.qualified:
        w = q.get("wallet")
        if w and inp.non_coin.get(w):  # before any pause: it is not a wallet a copy sniper can follow at all
            why = non_coin_reason(inp.non_coin[w])
            plan.actions.append(Action("skip", w, None, None, None, why))
            plan.notes.append(f"{w[:6]} is not copied: it trades {inp.non_coin[w]}")
            dropped[w[:6]] = why
            if lp := live_pause_reason(inp.live.get(w), cfg):
                plan.paused[w] = lp  # its live losses are remembered as for any wallet (it may trade coins only again)
            if w[:6] in active_w6:
                refused.add(w)  # its sniper still runs (a coin is held): it keeps its place, so the cap counts it
            else:
                kept_paused.add(w)
            continue
        why = live_pause_reason(inp.live.get(w) if w else None, cfg)
        if w and not why and still_paused(q, inp.paused.get(w), copylist):
            rec = inp.paused[w]
            since = time.strftime("%d %b", time.gmtime(float(rec.get("ts") or inp.now)))
            lifts = "the next day's list lifts it" if copylist else "a newer lab's verdict lifts it"
            why = f"paused since {since}: {rec.get('reason') or 'live losses'}; {lifts}"
            plan.actions.append(Action("skip", w, None, None, None, why))
            dropped[w[:6]] = why
            kept_paused.add(w)
            continue
        if w and why:
            plan.paused[w] = why
            plan.actions.append(Action("skip", w, None, None, None, why))
            lv = inp.live[w]  # paused means its mean is below zero: the note says the loss as a plain number
            plan.notes.append(
                f"{w[:6]} paused: its {int(lv['n'])} live copies lost {-float(lv['mean_sol']):.3f} SOL each on average; "
                "not copied until those results are older than the measure window, whatever its paper score"
            )
            dropped[w[:6]] = why
    # copylist mode: the list's own rule chose its wallets, so no verdict bar; the cap counts traders (a wallet each)
    rank_cfg = replace(cfg, max_wallets=cfg.copylist_max_traders, min_score=-math.inf) if copylist else cfg
    # and its means are SOL per 1 SOL copy: a live mean, made at the copy list's fill, is put on that scale
    per = float(cfg.copylist_fill_sol) if copylist and _positive(cfg.copylist_fill_sol) else None
    plan.ranked = rank_wallets([q for q in inp.qualified if q.get("wallet") not in kept_paused], inp.live, rank_cfg,
                               live_per=per)  # fmt: skip
    bookable = []
    for r in plan.ranked:
        if r["wallet"] in refused:
            continue  # said above; its sniper is stopped below once the wallet holds nothing
        if r["wallet"] in inp.other_copies:  # its signals already buy through that sniper; a second adds failed sells
            plan.actions.append(Action("skip", r["wallet"], None, None, None, OVERLAP_REASON))
            plan.notes.append(f"{r['wallet'][:6]} is left to another sniper that already copies it from this OKTech "
                              "wallet: OKTech buys once per signal per wallet")  # fmt: skip
            dropped[r["wallet"][:6]] = OVERLAP_REASON
        else:
            bookable.append(r)
    unset = copylist_unset(cfg) if copylist else None  # the copy list's fill or floor not set, in the owner's words
    if copylist:  # every wanted wallet on the copy list's arm, none while its fill or floor is not set
        arms = {r["wallet"]: COPYLIST_ARM for r in bookable} if usable else {}
        if unset:  # then a sniper of one is stopped below (never one that holds a coin), and the stop says why
            listed_why |= {r["wallet"][:6]: unset for r in bookable}
    else:
        arms = assign_arms(bookable, inp.bid_model, cfg)
    wanted = {r["wallet"][:6]: (r["wallet"], arms.get(r["wallet"])) for r in bookable}
    plan.wanted = {w6 for w6, (_, arm) in wanted.items() if arm is not None}
    seen_w6: set[str] = set()
    # One sniper an actor (idea I66, 13 Nov): no sniper is made, and no stopped one started, for a wallet while another
    # wallet of its actor has one. Only ever a refusal to add: every sniper that exists is kept, replaced and stopped
    # below exactly as before. "Has one": a book sniper that still buys or manages a coin (one this run stops or
    # retires included: either can fail), one this plan keeps or starts for a ranked wallet, a sniper that is not the
    # book's, or one this plan makes. A stopped sniper of a wallet the book no longer wants counts for nothing.
    members = actor_members(inp.actors, [r["wallet"] for r in bookable], inp.twins)
    if copylist:  # a listed wallet whose trader the list now books through another wallet: its lines name that one
        for booked, ms in actor_members(inp.actors, [r["wallet"] for r in bookable]).items():
            for m in ms:
                if m[:6] != booked[:6]:
                    listed_why.setdefault(m[:6], f"the copy list now names {booked[:6]} for its trader")
    armed_w6 = {s["w6"] for s in mine if is_active(s.get("status"))}
    added_w6: set[str] = set()
    waiting_w6: set[str] = set()  # ranked, no sniper yet: the wallet cannot pay its fill. It keeps its actor's place

    def actor_sniper(wallet: str) -> str | None:
        """Another wallet of `wallet`'s actor that has a sniper (see above), or None."""
        for m in sorted(members.get(wallet, ())):
            if m[:6] == wallet[:6]:
                continue
            if m[:6] in armed_w6 or m[:6] in seen_w6 or m[:6] in added_w6 or m in inp.other_copies:
                return m
        return None

    def same_actor(wallet: str, other: str, what: str) -> str:
        plan.notes.append(f"{wallet[:6]} buys with {other[:6]} (the same actor), which has a sniper: {what}. "
                          f"One signal, one sniper")  # fmt: skip
        return f"same actor as {other[:6]}, which has a sniper: {ONE_SNIPER}; {what}"

    # holder attribution is off (run_book passes holders=None): a sniper is retired only while the wallet holds nothing
    # one of ours may hold, and never one that may have bought the coin read as the owner's (`may_hold`)
    flat = inp.holdings_known and not holding
    relied = relied_buys(cfg)
    for s in mine:
        w6, status = s["w6"], str(s.get("status"))
        if w6 in wanted and wanted[w6][1] is not None:
            wallet, arm = wanted[w6]
            spent = inp.buys_by_sniper.get(s["id"], 0) >= relied
            switched = (s["arm"] == COPYLIST_ARM) != copylist  # made under the other [book] source
            if status in ("running", "starting", "idle") and flat and spent and s["id"] not in inp.may_hold:
                # not seen: the same plan creates its replacement. An idle one is replaced too, never restarted with
                # a part-used cap (a retire whose delete failed leaves it idle)
                plan.actions.append(Action("retire", wallet, s["arm"], None, s["id"], RETIRE_REASON))
            elif status == "idle" and spent:
                if s["id"] in inp.restart and (holding or s["id"] in inp.may_hold):
                    # its retire was undone by a coin it may hold, and the start after failed (22 Nov audit): a
                    # stopped sniper strands its coin, so it runs again until the wallet holds nothing, then is retired
                    plan.actions.append(Action("start", wallet, s["arm"], None, s["id"], RESTART_REASON))
                else:
                    # never restarted with a part-used cap, and no second sniper for its wallet while it waits
                    plan.actions.append(Action("keep", wallet, s["arm"], None, s["id"],
                                               "made its buy: stays stopped until the wallet holds nothing, then replaced"))  # fmt: skip
                seen_w6.add(w6)
            elif status in ("running", "starting") and s["arm"] == arm:
                plan.actions.append(Action("keep", wallet, arm, None, s["id"], f"ranked and {status} on its arm"))
                seen_w6.add(w6)
            elif status in ("running", "starting") and s["arm"] != arm:
                plan.actions.append(
                    Action(
                        "keep", wallet, s["arm"], None, s["id"], f"ranked; arm changes to {arm} when this one is spent"
                    )
                )
                seen_w6.add(w6)
            elif status == "stopping":
                plan.actions.append(
                    Action("keep", wallet, s["arm"], None, s["id"], "stopping; replaced once it has stopped")
                )
                seen_w6.add(w6)
            elif status == "failed":
                # OKTech could not start it; recreating it every run would loop. Someone has to look at it.
                plan.actions.append(
                    Action(
                        "skip",
                        wallet,
                        s["arm"],
                        None,
                        s["id"],
                        "failed on OKTech: not recreated until someone looks at it",
                    )
                )
                plan.notes.append(
                    f"{wallet[:6]} sniper {s['id']} failed on OKTech; the book leaves it and does not recreate it"
                )
                seen_w6.add(w6)
            elif status in SPENT_STATUSES:
                plan.actions.append(Action("skip", wallet, s["arm"], None, s["id"], SPENT_REASON))
            elif status == "idle" and switched and flat and s["id"] not in inp.may_hold:
                # with nothing held it has no coin to sell: replaced on this source's arm, fill and exit (not seen: the
                # same plan makes the new one), never started on the other's. Holding a coin it is started as below
                plan.actions.append(Action("retire", wallet, s["arm"], None, s["id"], switched_reason(copylist)))
            elif status == "idle":
                # with nothing held a stopped sniper has no coin to sell: it is not started beside its actor's sniper.
                # With a coin held (or holdings unread) it may be the one that has to sell it: started as always
                other = actor_sniper(wallet) if flat else None
                if other is not None:
                    why = same_actor(wallet, other, "its stopped sniper is not started")
                    plan.actions.append(Action("skip", wallet, s["arm"], None, s["id"], why))
                else:
                    plan.actions.append(Action("start", wallet, s["arm"], None, s["id"], "ranked and idle"))
                seen_w6.add(w6)
        else:
            gone = NOT_LISTED if named is not None and w6 not in named else "dropped out of the ranking"
            if status == "stopping":
                plan.actions.append(Action("keep", w6, s["arm"], None, s["id"], "already stopping"))
            elif is_active(status):
                if holds(s):
                    plan.actions.append(
                        Action(
                            "keep",
                            w6,
                            s["arm"],
                            None,
                            s["id"],
                            f"{listed_why.get(w6, gone)}, but {a_coin}: never stop a holder",
                        )
                    )
                else:
                    why = listed_why.get(w6) or dropped.get(w6, gone)
                    plan.actions.append(Action("stop", w6, s["arm"], None, s["id"], why))
    plans = {r["wallet"]: r.get("copy_plan") for r in bookable}
    for w6, (wallet, arm) in wanted.items():
        if w6 in seen_w6:
            continue
        if arm is None:  # copylist mode: only while its fill or floor is not set (unset says which)
            why = unset or "no bid arm can keep its fee under the limit"
            plan.actions.append(Action("skip", wallet, None, None, None, why))
            continue
        other = actor_sniper(wallet)
        if other is not None:  # never a second sniper on one signal, whatever the verdicts say
            why = same_actor(wallet, other, "no sniper is added")
            plan.actions.append(Action("skip", wallet, None, None, None, why))
            continue
        waits = next((m for m in sorted(members.get(wallet, ())) if m[:6] != w6 and m[:6] in waiting_w6), None)
        if waits is not None:  # the better wallet of its actor waits for money: this one is not made in its stead
            plan.actions.append(Action("skip", wallet, None, None, None,
                                       f"same actor as {waits[:6]}, which {WAITS_FOR_MONEY}: "
                                       f"{ONE_SNIPER}; no sniper is made in its stead"))  # fmt: skip
            continue
        fill = usable[arm]
        if curve_buy_beside_topup(inp.native_sol, inp.wsol, fill) is False:
            waiting_w6.add(w6)
            plan.actions.append(Action("skip", wallet, None, fill, None,
                                       f"{CANNOT_PAY} a {fill:g} SOL buy: no sniper is made until it can"))  # fmt: skip
            if not any(CANNOT_PAY in n for n in plan.notes):
                need = curve_plain_need(float(inp.wsol or 0), fill)
                plan.notes.append(f"{CANNOT_PAY} a {fill:g} SOL buy ({inp.native_sol:.4f} SOL and {inp.wsol:.4f} "
                                  f"wrapped SOL): a curve copy is paid in plain SOL, and OKTech keeps "
                                  f"{WRAP_TOPUP * fill:.3g} SOL wrapped from it while a sniper runs, so one copy needs "
                                  f"{need:.4f} SOL of plain SOL here; no sniper is made until it can")  # fmt: skip
            continue
        added_w6.add(w6)
        # a new sniper gets the wallet's own floor and exit (in copylist mode the list's floor and the copy list's
        # exit); a running one keeps those it was made with (no churn)
        place = f"ranked #{[r['wallet'] for r in plan.ranked].index(wallet) + 1}"
        plan.actions.append(
            Action(
                "create",
                wallet,
                arm,
                usable[arm],
                None,
                f"{place} on the copy list" if copylist else place,
                min_sol=plan_floor(plans.get(wallet)),
                exit=copylist_exit() if copylist else exit_for(plans.get(wallet), cfg),
            )
        )
    return plan
