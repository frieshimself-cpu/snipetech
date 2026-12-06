"""With [book] source "copylist" the book books the daily copy list (book/copylist.py): one sniper per listed trader,
each on the copy list's own arm at [book] copylist_fill_sol exactly (the fee rule never resizes it), with the list's
floor and the copy list's exit, ranked without the verdicts' bar and capped by copylist_max_traders. The stops, the
kill path, holders, retire and one sniper an actor work as in verdict mode, and verdict mode never hands out the copy
list's arm."""

import math

import pytest

from snipetech.book.copylist import book_rows, trader_links
from snipetech.book.policy import COPYLIST_EXIT, FIXED_EXIT, ONE_SNIPER, BookInputs, fill_for, plan_book
from snipetech.config import BookConfig
from tests.synth import addr

NOW = 1_796_428_800  # 5 Dec 2026 00:00 UTC
W1, W2, W3 = addr("copylist-w1"), addr("copylist-w2"), addr("copylist-w3")
A, B, X, L = addr("copylist-a"), addr("copylist-b"), addr("copylist-x"), addr("copylist-l")
HELD = [{"mint": "M1", "amount": 5.0}]  # a coin in the wallet


def _listing(*entries):
    """A day's copy list, each entry (wallet, copies, mean, trader)."""
    listed = [{"wallet": w, "copies": c, "mean": m, "trader": t} for w, c, m, t in entries]
    return {"day": "2026-12-05", "listed": listed}


THREE = _listing((W1, 30, 0.30, "T1"), (W2, 25, 0.20, "T2"), (W3, 20, 0.12, "T3"))  # three traders, a wallet each


def _cfg(**over):
    return BookConfig(source="copylist", **over)


def _inp(listing=THREE, **over):
    """The book's inputs with a listing's rows and its traders' links (book_rows, trader_links). The wallet was read,
    holds nothing and can pay a 0.2 SOL curve buy beside the wrapped SOL OKTech keeps."""
    base = {"equity_sol": 10.0, "day_realised_sol": 0.0, "day_risk_used_sol": 0.0,
            "qualified": book_rows(listing, 0.95), "actors": trader_links(listing), "live": {}, "bid_model": {},
            "snipers": [], "holdings": [], "now": NOW, "holdings_known": True,
            "native_sol": 1.0, "wsol": 0.3}  # fmt: skip
    base.update(over)
    return BookInputs(**base)


def _sniper(wallet, sid, arm="copylist", status="running"):
    return {"id": sid, "name": f"snipetech copy book {wallet[:6]} arm:{arm}", "status": status}


def _creates(plan):
    return [a for a in plan.actions if a.kind == "create"]


def test_copylist_creates_one_sniper_per_row():
    plan = plan_book(_inp(), _cfg())
    creates = _creates(plan)
    assert [a.wallet for a in creates] == [W1, W2, W3]  # best score first
    for k, a in enumerate(creates, 1):
        assert a.arm == "copylist" and a.fill_sol == pytest.approx(0.2) and a.min_sol == pytest.approx(0.95)
        assert a.exit == COPYLIST_EXIT and a.reason == f"ranked #{k} on the copy list"
    # the exit the copy list's paper scored, sent as it is: all sold 10 s after the buy, a 35 % stop behind the timer
    exit_ = (COPYLIST_EXIT.name, COPYLIST_EXIT.params, COPYLIST_EXIT.source)
    assert exit_ == ("hold10-stop35", {"max_hold_secs": 10.0, "stop_loss": 0.35, "copy_exit": False}, "copylist")
    assert plan.kill_reason is None and plan.wanted == {W1[:6], W2[:6], W3[:6]}
    assert plan.notes == []  # no word on the verdict arms (none is assigned): their fee rule is not the copy list's
    own = _creates(plan_book(_inp(), _cfg(exit_mode="per_wallet")))  # the verdicts' own exits on: not for the list
    assert len(own) == 3 and all(a.exit == COPYLIST_EXIT for a in own)


def test_copylist_fill_is_not_resized_by_the_fee_rule():
    """0.2 SOL at the copy list's 0.01 SOL bid is 5 % in fees. The book's 3 % rule would buy 0.333 SOL; the paper scored
    0.2 SOL and the owner's standing yes caps a test buy at 0.2 SOL. The fill is copylist_fill_sol exactly: the rule
    never resizes it, and [book] fill_min_sol never raises it."""
    cfg = _cfg(max_fee_share=0.03, copylist_fill_sol=0.2)
    assert fill_for(cfg.bid_arms["copylist"], cfg) == pytest.approx(0.3333, abs=1e-4)  # the rule's size for the arm
    creates = _creates(plan_book(_inp(), cfg))
    assert len(creates) == 3 and all(a.arm == "copylist" and a.fill_sol == pytest.approx(0.2) for a in creates)
    small = _creates(plan_book(_inp(), _cfg(copylist_fill_sol=0.15)))  # under fill_min_sol (0.2)
    assert len(small) == 3 and all(a.fill_sol == pytest.approx(0.15) for a in small)


def test_copylist_caps_traders_not_wallets():
    """[book] max_wallets caps the verdicts' book; the copy list's is capped by copylist_max_traders."""
    plan = plan_book(_inp(), _cfg(copylist_max_traders=2, max_wallets=1))
    assert [a.wallet for a in _creates(plan)] == [W1, W2]  # the two highest scores


def test_a_live_mean_is_ranked_on_the_lists_scale():
    """The list's mean is SOL per 1 SOL copy (its paper at 1 SOL); a wallet's live mean is SOL per buy at the copy
    list's fill. The live row holds no sizes, so its mean is divided by the fill before the two are ranked together:
    W2's ten live copies made 0.08 SOL each at 0.2 SOL, 0.40 per 1 SOL, above W1's listed 0.30 (and 0.08 itself is
    below it). Verdict mode ranks the live mean as it is."""
    live = {W2: {"wallet": W2, "n": 10, "mean_sol": 0.08, "lower_sol": 0.01, "status": "live"}}
    plan = plan_book(_inp(live=live), _cfg(copylist_max_traders=1))
    assert [a.wallet for a in _creates(plan)] == [W2]
    assert plan.ranked[0]["score"] == pytest.approx(0.40) and plan.ranked[0]["basis"] == "live"
    verdicts = plan_book(_inp(live=live), BookConfig(min_score=0.0))
    assert {r["wallet"]: r["score"] for r in verdicts.ranked}[W2] == pytest.approx(0.08)


def test_copylist_ignores_the_verdict_bar():
    """The list's own rule chose its wallets, so [book] min_score, the verdicts' bar, does not apply to them: not to a
    score of 0.12 under a bar of 0.5, nor to one the list scores below zero."""
    low = _listing((W1, 30, 0.12, "T1"), (W2, 25, 0.12, "T2"), (W3, 20, -0.01, "T3"))
    creates = _creates(plan_book(_inp(low), _cfg(min_score=0.5)))
    assert len(creates) == 3 and {a.wallet for a in creates} == {W1, W2, W3}


@pytest.mark.parametrize("fill", [0.0, -0.2, math.nan, math.inf, None])
def test_copylist_zero_fill_creates_nothing(fill):
    """A copy list fill of 0 or less, or one that is not a finite number, makes no sniper: each listed trader is a
    skip that says so, and no other size stands in for it."""
    plan = plan_book(_inp(), _cfg(copylist_fill_sol=fill))
    assert not _creates(plan)
    skips = {a.wallet: a.reason for a in plan.actions if a.kind == "skip"}
    assert skips == {W1: "no copy list fill is set", W2: "no copy list fill is set", W3: "no copy list fill is set"}


def test_an_unset_fill_stops_a_flat_copylist_sniper_and_says_why():
    """With the copy list's fill unset a listed wallet's running sniper is stopped as in verdict mode, only while the
    wallet holds nothing, and its stop says why: the fill, not a fall out of the ranking. Verdict mode's own stop for a
    wallet no arm can pay for keeps its words."""
    running = [_sniper(W1, "s1")]
    flat = plan_book(_inp(snipers=running), _cfg(copylist_fill_sol=0))
    stop = next(a for a in flat.actions if a.sniper_id == "s1")
    assert stop.kind == "stop" and "no copy list fill is set" in stop.reason
    held = plan_book(_inp(snipers=running, holdings=HELD), _cfg(copylist_fill_sol=0))
    assert next(a for a in held.actions if a.sniper_id == "s1").kind == "keep"
    no_arm = BookConfig(fill_max_sol=0.05, copylist_fill_sol=0)  # verdict mode: control's fee needs a 0.2 SOL fill
    verdict = plan_book(_inp(snipers=[_sniper(W1, "s1", arm="control")]), no_arm)
    vstop = next(a for a in verdict.actions if a.sniper_id == "s1")
    assert vstop.kind == "stop" and "copy list" not in vstop.reason


NO_FLOOR = "no copy list floor is set"  # the owner's words for a copy list floor that is not a positive number


@pytest.mark.parametrize("floor", [0.0, -0.5, math.nan, math.inf, None, 0.0004])
def test_an_unset_floor_books_nobody_and_says_so(floor):
    """A copy list floor ([book] copylist_min_leader_sol) of 0 or less, or one that is not a finite number, books
    nobody, as an unset fill does: a floor of 0 would copy every dust buy, which the copy list's paper never scored, and
    no other floor stands in for it. So does one that OKTech's minSol, kept to three decimals, would make 0 (0.0004). Each listed trader is a skip that names the floor, not the fill, and so do a flat
    sniper's stop and a holder's keep."""
    rows = book_rows(THREE, floor)  # the run builds the rows on the same floor
    plan = plan_book(_inp(qualified=rows), _cfg(copylist_min_leader_sol=floor))
    assert not _creates(plan)
    assert {a.wallet: a.reason for a in plan.actions if a.kind == "skip"} == dict.fromkeys((W1, W2, W3), NO_FLOOR)
    running = [_sniper(W1, "s1")]
    flat = plan_book(_inp(qualified=rows, snipers=running), _cfg(copylist_min_leader_sol=floor))
    assert [(a.kind, a.reason) for a in flat.actions if a.sniper_id == "s1"] == [("stop", NO_FLOOR)]
    held = plan_book(_inp(qualified=rows, snipers=running, holdings=HELD), _cfg(copylist_min_leader_sol=floor))
    keep = next(a for a in held.actions if a.sniper_id == "s1")
    assert keep.kind == "keep" and keep.reason.startswith(f"{NO_FLOOR}, but the wallet holds a coin")


def test_neither_fill_nor_floor_set_names_both_and_verdict_mode_never_reads_the_floor():
    """With neither the copy list's fill nor its floor set, the words name both. Verdict mode never reads the copy
    list's floor: its plan is the same whatever that floor is."""
    plan = plan_book(_inp(qualified=book_rows(THREE, 0)), _cfg(copylist_fill_sol=0, copylist_min_leader_sol=0))
    assert not _creates(plan)
    assert {a.reason for a in plan.actions if a.kind == "skip"} == {"no copy list fill or floor is set"}
    verdict = plan_book(_inp(), BookConfig())
    assert len(_creates(verdict)) == 3
    for floor in (0.0, -0.5, math.nan, None):
        assert plan_book(_inp(), BookConfig(copylist_min_leader_sol=floor)).actions == verdict.actions


def test_same_trader_waits_for_its_running_sniper():
    """A trader's chosen wallet changes from one day's list to the next (A yesterday; B today, with more copies) while
    yesterday's sniper of A still runs. The trader keeps one sniper: B gets none while A's runs, A's is stopped only
    once the wallet holds nothing, and B gets its own in the run after A's has stopped."""
    today = _listing((A, 20, 0.25, "T"), (B, 30, 0.20, "T"))
    assert [r["wallet"] for r in book_rows(today, 0.95)] == [B] and trader_links(today) == {A: [B], B: [A]}
    running = [_sniper(A, "sa")]
    flat = plan_book(_inp(today, snipers=running), _cfg())
    assert not any(a.kind == "create" and a.wallet == B for a in flat.actions)
    assert ONE_SNIPER in next(a.reason for a in flat.actions if a.kind == "skip" and a.wallet == B)
    assert any(a.kind == "stop" and a.sniper_id == "sa" for a in flat.actions)
    held = plan_book(_inp(today, snipers=running, holdings=HELD), _cfg())
    assert any(a.kind == "keep" and a.sniper_id == "sa" for a in held.actions)
    assert not any(a.kind == "create" and a.wallet == B for a in held.actions)
    after = plan_book(_inp(today, snipers=[_sniper(A, "sa", status="idle")]), _cfg())
    assert [(a.kind, a.wallet, a.arm) for a in after.actions] == [("create", B, "copylist")]


def test_switch_from_verdicts():
    """The owner switches [book] source to copylist while verdict snipers run and the wallet holds nothing. The verdict
    wallet the list does not hold is stopped; the listed one keeps its control sniper until that one is spent, and is
    then replaced on the copy list's arm."""
    listing = _listing((L, 30, 0.20, "TL"))
    snipers = [_sniper(X, "sx", arm="control"), _sniper(L, "sl", arm="control")]
    plan = plan_book(_inp(listing, snipers=snipers), _cfg())
    by = {a.sniper_id: a for a in plan.actions if a.sniper_id}
    assert by["sx"].kind == "stop"
    assert by["sl"].kind == "keep" and "arm changes to copylist when this one is spent" in by["sl"].reason
    assert not _creates(plan)
    spent = plan_book(_inp(listing, snipers=snipers, buys_by_sniper={"sl": 1}), _cfg())
    assert any(a.kind == "retire" and a.sniper_id == "sl" for a in spent.actions)
    (new,) = _creates(spent)
    assert (new.wallet, new.arm, new.exit) == (L, "copylist", COPYLIST_EXIT) and new.fill_sol == pytest.approx(0.2)


def test_copylist_kill_path_as_verdicts():
    """Under a stop the copy list's book does what the verdicts' does: the kill, a stop for every active book sniper
    while the wallet holds nothing (a keep while it holds a coin), nothing for a stopped one or one that is not the
    book's, and never a create or a start."""
    hand = {"id": "h1", "name": "snipetech copy mine", "status": "running"}  # not the book's
    snipers = [_sniper(W1, "s1"), _sniper(W2, "s2", status="starting"), _sniper(X, "sx", arm="control"),
               _sniper(W3, "s3", status="idle"), hand]  # fmt: skip
    flat = _inp(equity_sol=2.0, snipers=snipers)  # under the 3 SOL floor
    plan = plan_book(flat, _cfg())
    assert plan.kill_reason == "equity below floor"
    want = [("kill", None), ("stop", "s1"), ("stop", "s2"), ("stop", "sx")]
    assert [(a.kind, a.sniper_id) for a in plan.actions] == want
    held = _inp(equity_sol=2.0, snipers=snipers, holdings=HELD)
    assert {a.sniper_id for a in plan_book(held, _cfg()).actions if a.kind == "keep"} == {"s1", "s2", "sx"}
    for inp in (flat, held):
        assert plan_book(inp, _cfg()).actions == plan_book(inp, BookConfig()).actions


def test_each_copylist_create_has_its_own_exit_params():
    """A create's exit params are a dict of its own, as exit_for gives a wallet's own exit: a sender that adds to one
    changes no other create and not COPYLIST_EXIT."""
    first, second, _ = _creates(plan_book(_inp(), _cfg()))
    assert first.exit == second.exit == COPYLIST_EXIT
    assert first.exit.params is not second.exit.params and first.exit.params is not COPYLIST_EXIT.params


def test_copylist_lines_say_why_a_sniper_is_no_longer_wanted():
    """The owner reads these lines. In copylist mode a sniper the book no longer wants for a reason of the copy list's
    own (its fill unset, its trader listed through another wallet now) says that reason, in its stop and in the keep of
    one kept for a coin. Verdict mode's lines keep their words."""
    held = plan_book(_inp(snipers=[_sniper(W1, "s1")], holdings=HELD), _cfg(copylist_fill_sol=0))
    keep = next(a for a in held.actions if a.sniper_id == "s1")
    assert keep.kind == "keep" and keep.reason.startswith("no copy list fill is set, but the wallet holds a coin")
    assert keep.reason.endswith("never stop a holder")
    today = _listing((A, 20, 0.25, "T"), (B, 30, 0.20, "T"))  # the list names B for trader T now
    for holdings, kind in (([], "stop"), (HELD, "keep")):
        plan = plan_book(_inp(today, snipers=[_sniper(A, "sa")], holdings=holdings), _cfg())
        line = next(a for a in plan.actions if a.sniper_id == "sa")
        assert line.kind == kind and line.reason.startswith(f"the copy list now names {B[:6]} for its trader")
    verdict = plan_book(_inp(today, snipers=[_sniper(A, "sa", arm="control")]), BookConfig())
    assert "copy list" not in next(a for a in verdict.actions if a.sniper_id == "sa").reason


def test_a_stop_says_why_in_the_copy_lists_words():
    """The owner reads each stop. In copylist mode a sniper whose wallet the copy list does not name is "not on the
    copy list"; a listed wallet the trader cap leaves out keeps "dropped out of the ranking"; a listed wallet the run
    left out of the rows (one the owner dropped, a wallet of its trader) says why (it is on the list), in its stop and
    in the keep of one kept for a coin. Verdict mode's stop keeps its words."""
    left_out = {A: "dropped by the owner", B: f"{A[:6]}, a wallet of this trader, was dropped by the owner"}
    over = {"listed": frozenset({W1, W2, W3, A, B}), "left_out": left_out}
    snipers = [_sniper(X, "sx"), _sniper(W3, "s3"), _sniper(A, "sa"), _sniper(B, "sb")]
    flat = plan_book(_inp(snipers=snipers, **over), _cfg(copylist_max_traders=2))
    stops = {a.sniper_id: a.reason for a in flat.actions if a.kind == "stop"}
    assert stops == {"sx": "not on the copy list", "s3": "dropped out of the ranking", "sa": left_out[A],
                     "sb": left_out[B]}  # fmt: skip
    held = plan_book(_inp(snipers=snipers, holdings=HELD, **over), _cfg(copylist_max_traders=2))
    assert {a.sniper_id: a.reason.split(", but ")[0] for a in held.actions if a.kind == "keep"} == stops
    verdict = plan_book(_inp(snipers=[_sniper(X, "sx", arm="control")], **over), BookConfig())
    assert [a.reason for a in verdict.actions if a.sniper_id == "sx"] == ["dropped out of the ranking"]


def test_a_stopped_sniper_of_the_other_source_is_replaced_never_started_while_flat():
    """After the owner switches [book] source, a stopped sniper that has made no buy is never started again on the
    other source's arm while the wallet holds nothing: it is replaced (stopped and deleted, as a retire does) and made
    again on this source's terms in the same plan. While the wallet holds a coin, may hold one, or could not be read,
    it is started as before: it may be the one that sells the coin."""
    listing = _listing((L, 30, 0.20, "TL"))
    for cfg, arm, made_on in ((_cfg(), "control", "copylist"), (BookConfig(), "copylist", "control")):
        idle = [_sniper(L, "sl", arm=arm, status="idle")]
        flat = plan_book(_inp(listing, snipers=idle), cfg)
        want = [("retire", "sl", arm), ("create", None, made_on)]
        assert [(a.kind, a.sniper_id, a.arm) for a in flat.actions] == want, cfg.source
        assert "never started" in flat.actions[0].reason  # the owner reads it: not a retire's "made its buy"
        for over in ({"holdings": HELD}, {"holdings_known": False}, {"may_hold": {"sl"}}):
            again = plan_book(_inp(listing, snipers=idle, **over), cfg)
            assert [(a.kind, a.sniper_id, a.arm) for a in again.actions] == [("start", "sl", arm)], (cfg.source, over)


# a live pause record (coverage book:paused) as the runner keeps it; one without a source is verdict mode's
PAUSE = {"reason": "live paused", "ts": NOW - 86400}
COPYLIST_PAUSE = PAUSE | {"lab_version": 20261205, "source": "copylist"}  # paused under the list of 5 Dec
VERDICT_PAUSE = PAUSE | {"lab_version": 2}  # paused under lab version 2
HIGH_VERDICT_PAUSE = PAUSE | {"lab_version": 30000101}  # no lab writes it: the source rule apart from the version's


def _on_list(day):
    return book_rows(_listing((W1, 30, 0.30, "T1")) | {"day": day}, 0.95)


def _by_lab(version):
    return [{"wallet": W1, "status": "qualified", "score": 0.30, "copy_plan": {"min_leader_sol": 0.6,
                                                                             "lab_version": version}}]  # fmt: skip


@pytest.mark.parametrize(
    "source, rec, rows, paused",
    [
        pytest.param("verdicts", COPYLIST_PAUSE, _by_lab(2), False, id="copylist-record-in-verdict-mode"),
        pytest.param("copylist", VERDICT_PAUSE, _on_list("2026-12-05"), False, id="verdict-record-in-copylist-mode"),
        pytest.param("copylist", HIGH_VERDICT_PAUSE, _on_list("2026-12-05"), False, id="verdict-record-above-the-day"),
        pytest.param("copylist", COPYLIST_PAUSE, _on_list("2026-12-05"), True, id="copylist-record-on-its-list-day"),
        pytest.param("copylist", COPYLIST_PAUSE, _on_list("2026-12-06"), False, id="copylist-record-on-the-next-list"),
        pytest.param("verdicts", VERDICT_PAUSE, _by_lab(2), True, id="verdict-record-same-lab"),
        pytest.param("verdicts", VERDICT_PAUSE | {"source": "verdicts"}, _by_lab(2), True, id="verdict-record-named"),
        pytest.param("verdicts", VERDICT_PAUSE, _by_lab(3), False, id="verdict-record-newer-lab"),
    ],
)
def test_a_pause_record_counts_only_in_the_source_that_wrote_it(source, rec, rows, paused):
    """A wallet paused on its live losses stays out until a newer lab's verdict, or in copylist mode a newer day's
    list: the record holds the version it was paused under, a lab version (2) or a list's day (20261205). The two never
    compare, so a record pauses only in the book source that wrote it. Recent live losses pause in both."""
    plan = plan_book(_inp(qualified=rows, actors={}, paused={W1: rec}), BookConfig(source=source))
    skips = [a.reason for a in plan.actions if a.kind == "skip" and a.wallet == W1]
    assert (len(skips) == 1 and skips[0].startswith("paused since")) == paused
    assert any(a.kind == "create" and a.wallet == W1 for a in plan.actions) == (not paused)


@pytest.mark.parametrize(
    "source, rec, rows, lifts",
    [
        pytest.param("copylist", COPYLIST_PAUSE, _on_list("2026-12-05"), "the next day's list lifts it", id="copylist"),
        pytest.param("verdicts", VERDICT_PAUSE, _by_lab(2), "a newer lab's verdict lifts it", id="verdicts"),
    ],
)
def test_a_remembered_pause_says_what_lifts_it_in_the_books_source(source, rec, rows, lifts):
    """The line of a remembered pause says what lifts it: in copylist mode the next day's list (no lab verdict is read
    there), in verdict mode a newer lab's verdict, as before."""
    plan = plan_book(_inp(qualified=rows, actors={}, paused={W1: rec}), BookConfig(source=source))
    skips = [a.reason for a in plan.actions if a.kind == "skip" and a.wallet == W1]
    assert skips == [f"paused since 04 Dec: live paused; {lifts}"]


@pytest.mark.parametrize("source", ["verdicts", "Copylist", "copy list", ""])
def test_verdict_mode_never_uses_the_copylist_arm(source):
    """Any [book] source but "copylist" is verdict mode: the copy list's arm is never handed out, even when its fills
    land best and exploration is on, no note mentions it, and the copy list's fill and exit are never used."""
    cfg = BookConfig(source=source, explore_share=0.5, copylist_fill_sol=0.15)
    model = {"copylist": {"n": 100, "p75_pos": 0.0}, "control": {"n": 40, "p75_pos": 4.0}}
    plan = plan_book(_inp(bid_model=model), cfg)
    creates = _creates(plan)
    assert [a.wallet for a in creates] == [W1, W2, W3] and {a.arm for a in creates} == {"control"}
    assert all(a.fill_sol == pytest.approx(0.2) and a.exit == FIXED_EXIT for a in creates)  # control's fill; lab
    assert [a.reason for a in creates] == ["ranked #1", "ranked #2", "ranked #3"]
    assert not any("copylist" in n for n in plan.notes)
