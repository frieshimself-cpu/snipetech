"""`book run` with [book] source "copylist": the run reads today's copy list (else yesterday's) in place of the
verdicts, books its traders through the plan, sends each create with the copy list's own bid and exit (or not at all),
and tells the owner in one message a run. Verdict mode keeps its own reading and one message a line."""

import asyncio
import math
from datetime import date, timedelta

import pytest

from snipetech.book.copylist import COPYLIST_EXIT_PARAMS
from snipetech.book.policy import ONE_SNIPER
from snipetech.book.run import run_book
from snipetech.copylist import store as copylist_store
from snipetech.operator.notify import Notifier
from snipetech.operator.paths import OperatorPaths
from tests.synth import addr
from tests.test_book_run import L1, L2, NOW, FakeSvc, _env

TODAY, YESTERDAY = date(2026, 11, 6), date(2026, 11, 5)  # NOW is 10:00 UTC on 6 Nov
DAY_START = 1_793_923_200  # 00:00 UTC on 6 Nov
A1, A2, A3 = addr("copyrun-a1"), addr("copyrun-a2"), addr("copyrun-a3")
TWO = ((A1, 30, 0.30, "T1"), (A2, 25, 0.20, "T2"))  # two traders, a wallet each
THREE = (*TWO, (A3, 20, 0.12, "T3"))
SPEC_END = ":book:0.95:hold10-stop35"  # the list's floor (copylist_min_leader_sol) and the copy list's exit


RULE_7D10 = {"name": "7d10", "window": 7, "nmin": 20, "mmin": 0.1}


def _list(cfg, day, *entries, found=None, extra=None):
    """The copy list of `day` where `copylist list` writes it, each entry (wallet, copies, mean, trader), chosen by the
    rule 7d10 from the seven days before it (`found`: the days it names instead; `extra`: keys over the file's)."""
    listed = [{"wallet": w, "copies": c, "mean": m, "trader": t} for w, c, m, t in entries]
    days = [(day - timedelta(days=i)).isoformat() for i in range(7, 0, -1)] if found is None else found
    listing = {"day": day.isoformat(), "rule": RULE_7D10, "window_days": {"found": days, "missing": [], "partial": []},
               "listed": listed} | (extra or {})  # fmt: skip
    copylist_store.write_json(copylist_store.root(cfg), "list", day, listing)


def _raw(cfg, day, text):
    """A list file of `day` holding `text` as it is; None puts a directory where the file should be."""
    path = copylist_store.root(cfg) / f"list_{day.isoformat()}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if text is None:
        path.mkdir()
    else:
        path.write_text(text)


def _copylist(tmp_path, **book):
    """The book of test_book_run (on; L1 and L2 qualified by verdicts), trading the copy list."""
    return _env(tmp_path, enabled=True, source="copylist", **book)


def _sniper(wallet, sid, status="running", arm="copylist"):
    return {"id": sid, "name": f"snipetech copy book {wallet[:6]} arm:{arm}", "status": status}


def _run(svc, cfg, sent, now=NOW, balances=(10.0, 0.0, []), post=None):
    post = post or (lambda u, d: sent.append(d["text"]))
    return asyncio.run(run_book(svc, cfg, now, notifier=Notifier("T", 7, post=post), balances=lambda w: balances))


def _notes(tmp_path):
    return OperatorPaths(tmp_path / "data").notes.read_text()


def _creates(svc):
    return [c for c in svc.calls if c[0] == "create"]


def _specs(svc):
    return [c[1] for c in _creates(svc)]


class RecordingSvc(FakeSvc):
    """The fake service, keeping the keyword arguments of each create as the book sent them."""

    async def oktech_copylist(self, specs, wallet, **kw):
        self.sent_kw = [*getattr(self, "sent_kw", []), dict(kw)]
        return await super().oktech_copylist(specs, wallet, **kw)


class BuildingSvc(FakeSvc):
    """The book's own call built by the real builder, as `oktech_copylist` would send it to OKTech (a dry build:
    nothing is made anywhere)."""

    def __init__(self, store, cfg):
        super().__init__(store, cfg=cfg)
        self.built: dict[str, dict] = {}

    async def oktech_copylist(self, specs, wallet, create=False, **kw):
        from snipetech.service import Service

        rep = await Service(self.cfg, store=self.store).oktech_copylist(specs, wallet, create=False, **kw)
        for spec, sn in zip(specs, rep["snipers"], strict=True):
            self.built[spec.split(":")[0]] = sn["config"]
        return await super().oktech_copylist(specs, wallet, create=create, **kw)


def test_run_reads_todays_list_and_creates(tmp_path):
    """Today's list holds two traders: the live book makes a sniper for each through `oktech_copylist`, on the list's
    floor, with the copy list's exit sent as exit_params under its name, the copy list's fill and arm, and the arm's bid
    exactly (no floor the fee policy could raise). The verdicts are not read: their wallets get nothing, and the run
    records the list's day and no stale verdict."""
    st, cfg = _copylist(tmp_path)
    st.upsert_candidate("L3" + "z" * 30, "tape", {}, NOW - 3600)  # a verdict of the old lab: stale in verdict mode
    st.put_verdict({"wallet": "L3" + "z" * 30, "computed_at": NOW - 3600, "status": "qualified", "score": 0.05,
                    "next_review": NOW + 86400, "n_tape": 30})  # fmt: skip
    _list(cfg, TODAY, *TWO)
    svc, sent = RecordingSvc(st), []
    try:
        assert _run(svc, cfg, sent)["dry"] is False
        assert _specs(svc) == [(f"{A1}{SPEC_END}",), (f"{A2}{SPEC_END}",)]
        for c in _creates(svc):  # ("create", specs, wallet, buy_sol, max_buys, priority, tip, send_count, tag)
            assert c[1][0].endswith(SPEC_END) and c[3] == pytest.approx(0.2) and c[8] == "arm:copylist"
            assert c[5] == pytest.approx(0.001) and c[6] == pytest.approx(0.009)
        assert svc.exits == [("hold10-stop35", {"exit_params": COPYLIST_EXIT_PARAMS})] * 2
        assert all(kw.get("fee_floor") is None for kw in svc.sent_kw)
        assert not any(L1 in s[0] or L2 in s[0] for s in _specs(svc))
        rec = st.coverage("book:last_run")
        assert rec["list_day"] == "2026-11-06" and rec["stale"] == 0
    finally:
        st.close()


def test_a_copylist_sniper_is_built_with_the_copy_lists_exit_and_bid(tmp_path):
    """What OKTech would be sent for the book's own call, by the real builder: 0.2 SOL a buy on the trader's buys of
    0.95 SOL or more, priority 0.001 + tip 0.009, all sold 10 s after the buy with a 35 % stop, and no copy exit."""
    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, *TWO)
    svc = BuildingSvc(st, cfg)
    try:
        _run(svc, cfg, [])
        assert set(svc.built) == {A1, A2}
        for c in svc.built.values():
            assert c["priorityFee"] == pytest.approx(0.001) and c["tipAmount"] == pytest.approx(0.009)
            assert c["buyAmount"] == pytest.approx(0.2) and c["ctbotWallets"][0]["minSol"] == pytest.approx(0.95)
            assert c["ctbotCopyExit"]["enabled"] is False
            assert c["autoSell"]["sellAfterSeconds"] == pytest.approx(10.0)
            assert c["autoSell"]["stopLoss"]["stages"] == [{"percentLoss": 35.0, "sellPercent": 100}]
    finally:
        st.close()


def test_the_copy_lists_floor_never_follows_min_copy_sol(tmp_path):
    """[book] min_copy_sol is the strategist's to tune (0.1 to 2.0) and raises the verdict book's floors. The copy
    list's floor is the owner's 0.95 exactly ([book] copylist_min_leader_sol, the one its paper scored): with
    min_copy_sol at 1.5 a copylist create still copies the trader's buys of 0.95 SOL or more (its spec, the minSol
    the builder makes, the owner's line), and so does the dry line. A verdict create still takes min_copy_sol."""
    st, cfg = _copylist(tmp_path / "live", min_copy_sol=1.5)
    _list(cfg, TODAY, *TWO)
    svc = BuildingSvc(st, cfg)
    try:
        _run(svc, cfg, [])
        assert _specs(svc) == [(f"{A1}{SPEC_END}",), (f"{A2}{SPEC_END}",)]
        assert [c["ctbotWallets"][0]["minSol"] for c in svc.built.values()] == [0.95, 0.95]
        assert f"[book] create {A1[:6]} copylist 0.2 SOL on its buys of 0.95 SOL or more" in _notes(tmp_path / "live")
    finally:
        st.close()
    st, cfg = _copylist(tmp_path / "dry", min_copy_sol=1.5)
    _list(cfg, TODAY, *TWO)
    quiet = Notifier("T", 7, post=lambda u, d: None)
    try:
        asyncio.run(run_book(FakeSvc(st), cfg, NOW, notifier=quiet, dry=True, balances=lambda w: (10.0, 0.0, [])))
        dry = f"[book dry] would create {A1[:6]} copylist (0.2 SOL on its buys of 0.95 SOL or more)"
        assert dry in _notes(tmp_path / "dry")
    finally:
        st.close()
    st, cfg = _env(tmp_path / "verdicts", enabled=True, min_copy_sol=1.5)
    svc = FakeSvc(st)
    try:
        _run(svc, cfg, [])
        assert _specs(svc) == [(f"{L1}:book:1.5:lab",), (f"{L2}:book:1.5:lab",)]
    finally:
        st.close()


# every key of [autotune] bounds at the far end of its bounds, as the strategist's overlay (autotune.toml) writes it
TUNED = """
[book]
fill_max_sol = 0.1
min_score = 0.01
explore_share = 0.3
live_kill_n = 15
min_copy_sol = 2.0

[book.bid_arms.control]
tip = 0.005

[qualify]
max_gap3_pct = 30
min_n_tape = 40
landing_pos = "+9"
"""


def test_no_key_the_strategist_tunes_changes_what_a_copylist_create_sends(tmp_path):
    """The strategist may change by itself the keys of [autotune] bounds: six of [book], three of [qualify]. Each at the
    far end of its bounds, through the overlay as Config.load applies it, changes nothing a copylist create sends (the
    same specs, the same arguments and the same configs built for OKTech as with the owner's values) and nothing its
    dry line says."""
    from snipetech.config import _apply_overlay, _get_leaf, overlay_path_for

    class Both(BuildingSvc, RecordingSvc):
        """The book's call built by the real builder, its keyword arguments kept."""

    def book(path, tuned):
        st, cfg = _copylist(path)
        if tuned:
            overlay_path_for(cfg).write_text(TUNED)
            _apply_overlay(cfg)
            assert {k: _get_leaf(cfg, k) for k in cfg.autotune.bounds} == {
                "book.fill_max_sol": 0.1, "book.min_score": 0.01, "book.explore_share": 0.3,
                "book.bid_arms.control.tip": 0.005, "book.live_kill_n": 15, "book.min_copy_sol": 2.0,
                "qualify.max_gap3_pct": 30, "qualify.min_n_tape": 40, "qualify.landing_pos": "+9",
            }  # fmt: skip
        _list(cfg, TODAY, *TWO)
        return st, cfg

    seen = {}
    for case in ("owner", "tuned"):
        st, cfg = book(tmp_path / case / "live", case == "tuned")
        svc = Both(st, cfg)
        try:
            _run(svc, cfg, [])
        finally:
            st.close()
        st, cfg = book(tmp_path / case / "dry", case == "tuned")
        quiet = Notifier("T", 7, post=lambda u, d: None)
        try:
            asyncio.run(run_book(FakeSvc(st), cfg, NOW, notifier=quiet, dry=True, balances=lambda w: (10.0, 0.0, [])))
        finally:
            st.close()
        dry = [line for line in _notes(tmp_path / case / "dry").splitlines() if "[book dry] would create" in line]
        seen[case] = (_specs(svc), svc.sent_kw, svc.built, dry)
    assert len(seen["owner"][0]) == len(seen["owner"][3]) == 2 and seen["tuned"] == seen["owner"]


@pytest.mark.parametrize("floor", [0.0, math.nan, -0.5, 0.0004])
def test_an_unset_copylist_floor_sends_nothing_and_names_the_floor(tmp_path, floor):
    """[book] copylist_min_leader_sol at 0, or not a positive number, or one OKTech's minSol (three decimals) makes 0,
    books nobody: a floor of 0 would go out as OKTech minSol 0 and copy every dust buy, which the copy list's paper never scored, and min_copy_sol (the strategist's)
    never stands in. No create goes out; the running sniper of a listed trader is stopped while the wallet holds
    nothing, in a line that names the floor. Verdict mode never reads that floor: it makes its snipers as always."""
    st, cfg = _copylist(tmp_path / "list", copylist_min_leader_sol=floor)
    _list(cfg, TODAY, *TWO)
    svc = FakeSvc(st, snipers=[_sniper(A1, "s1")])
    try:
        _run(svc, cfg, [])
        assert not _creates(svc) and ("stop", "s1") in svc.calls
        notes = _notes(tmp_path / "list")
        assert f"[book] stop {A1[:6]} copylist (s1) — no copy list floor is set" in notes
        assert "no copy list fill" not in notes
    finally:
        st.close()
    st, cfg = _env(tmp_path / "verdicts", enabled=True, copylist_min_leader_sol=floor)
    svc = FakeSvc(st)
    try:
        _run(svc, cfg, [])
        assert _specs(svc) == [(f"{L1}:book:0.3:lab",), (f"{L2}:book:0.3:lab",)]
    finally:
        st.close()


def test_book_line_names_the_copy_list_setting_that_is_not_set(tmp_path):
    """/book on names the setting that keeps the copy list's book from making any sniper: its floor, its fill, or
    both. Never the fill when it is the floor that is missing."""
    from snipetech.book.switch import book_line

    st, cfg = _copylist(tmp_path)
    st.close()
    paths = OperatorPaths(tmp_path / "data")
    floor, fill, both = "no copy list floor is set", "no copy list fill is set", "no copy list fill or floor is set"
    cases = [
        ({"copylist_min_leader_sol": 0.0}, floor),
        ({"copylist_min_leader_sol": math.nan}, floor),
        ({"copylist_min_leader_sol": 0.0004}, floor),  # OKTech's minSol keeps three decimals: 0
        ({"copylist_fill_sol": 0.0}, fill),
        ({"copylist_fill_sol": 0.0, "copylist_min_leader_sol": -1.0}, both),
    ]
    for over, words in cases:
        cfg.book.copylist_fill_sol, cfg.book.copylist_min_leader_sol = 0.2, 0.95
        for key, value in over.items():
            setattr(cfg.book, key, value)
        assert book_line(cfg, paths).startswith(f"it trades the daily copy list, but {words}, so it makes no sniper")


def test_run_with_no_list_wants_nobody(tmp_path):
    """No list for today or yesterday: the book wants nobody. It makes no sniper (nor for the verdicts' wallets), stops
    its sniper that holds nothing, records no list day, and a note says why, once a day."""
    st, cfg = _copylist(tmp_path)
    svc, sent = FakeSvc(st, snipers=[_sniper(A1, "s1")]), []
    try:
        _run(svc, cfg, sent)
        assert ("stop", "s1") in svc.calls and not [c for c in svc.calls if c[0] in ("create", "start")]
        assert st.coverage("book:last_run")["list_day"] is None
        _run(FakeSvc(st, snipers=[_sniper(A1, "s1", status="idle")]), cfg, sent, now=NOW + 300)
        assert _notes(tmp_path).count("[book] no copy list for today or yesterday: no trader is wanted") == 1
    finally:
        st.close()


@pytest.mark.parametrize(
    "text, why",
    [
        pytest.param("not json", "JSONDecodeError", id="not-json"),
        pytest.param("null", "no list of wallets", id="null"),
        pytest.param('{"day": "2026-11-06", "listed": "no"}', "no list of wallets", id="no-list-of-wallets"),
        pytest.param(
            '{"day": "2026-11-06", "listed": [{"copies": 3, "mean": 0.1, "trader": "T1"}]}',
            "a listed entry has no wallet",
            id="entry-without-wallet",
        ),
    ],
)
def test_run_with_a_broken_list_wants_nobody(tmp_path, text, why):
    """Today's file cannot be read: nothing is traded, not even yesterday's good list (an older list is never read past
    a broken newer one). The sniper that holds nothing is stopped, and a note says which list cannot be read and why,
    once a day."""
    st, cfg = _copylist(tmp_path)
    _list(cfg, YESTERDAY, *TWO)
    _raw(cfg, TODAY, text)
    svc, sent = FakeSvc(st, snipers=[_sniper(A1, "s1")]), []
    try:
        _run(svc, cfg, sent)
        assert ("stop", "s1") in svc.calls and not [c for c in svc.calls if c[0] in ("create", "start")]
        assert st.coverage("book:last_run")["list_day"] is None
        _run(FakeSvc(st), cfg, sent, now=NOW + 300)
        notes = _notes(tmp_path)
        assert notes.count("[book] the copy list of 2026-11-06 cannot be read: ") == 1 and why in notes
        assert "no copy list for today or yesterday" not in notes
    finally:
        st.close()


def test_run_reads_yesterdays_list_after_midnight(tmp_path):
    """Five minutes after midnight today's list is not written yet: yesterday's is read and traded."""
    st, cfg = _copylist(tmp_path)
    now = DAY_START + 300
    st.set_coverage("measure:last_ts", {"ts": now - 60})
    _list(cfg, YESTERDAY, *TWO)
    svc = FakeSvc(st)
    try:
        _run(svc, cfg, [], now=now)
        assert _specs(svc) == [(f"{A1}{SPEC_END}",), (f"{A2}{SPEC_END}",)]
        assert st.coverage("book:last_run")["list_day"] == "2026-11-05"
    finally:
        st.close()


def test_run_sends_one_message(tmp_path):
    """Forty traders would mean about 80 Telegram lines in a first run: in copylist mode the owner gets one message a
    run. Two creates and two starts make one message holding the four lines."""
    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, *TWO)
    svc, sent = FakeSvc(st), []
    try:
        _run(svc, cfg, sent)
        assert len(sent) == 1
        lines = sent[0].split("\n")
        assert len(lines) == 4
        for kind in ("create", "start"):
            assert [w[:6] for w in (A1, A2) for x in lines if f"[book] {kind} {w[:6]}" in x] == [A1[:6], A2[:6]]
    finally:
        st.close()


TWENTY = tuple((addr(f"cap-{i:02d}"), 30, 0.50 - i * 0.01, f"T{i}") for i in range(20))  # best mean first


def test_a_run_makes_at_most_18_snipers_best_first(tmp_path):
    """OKTech takes 20 creates a minute a key, and the machine ends the book's unit after four minutes. A first run on
    a list of 20 traders makes the 18 best by list mean and starts them; a line of the run's (in its one message, or
    past its cut in the notes) says 2 wait for the next run, which makes them."""
    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, *TWENTY)
    svc, sent = FakeSvc(st), []
    try:
        _run(svc, cfg, sent)
        assert _specs(svc) == [(f"{w}{SPEC_END}",) for w, *_ in TWENTY[:18]]
        assert len([c for c in svc.calls if c[0] == "start"]) == 18 and len(sent) == 1
        line = "[decision] [book] 2 more sniper(s) wait for the next run: a run makes at most 18 (OKTech takes 20"
        assert line in _notes(tmp_path)
        made = [_sniper(w, f"s{k}") for k, (w, *_) in enumerate(TWENTY[:18])]
        nxt = FakeSvc(st, snipers=made)
        _run(nxt, cfg, [], now=NOW + 300)
        assert _specs(nxt) == [(f"{w}{SPEC_END}",) for w, *_ in TWENTY[18:]]
    finally:
        st.close()


def test_a_run_stops_making_snipers_once_its_time_for_them_is_spent(tmp_path, monkeypatch):
    """Creates also have a time budget, counted from the run's first create: past it no create is begun (one already
    sent is never cut off) and the rest wait for the next run, best first."""
    from snipetech.book import run as R

    monkeypatch.setattr(R, "CREATE_SECS", 0.0)
    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, *THREE)
    svc, sent = FakeSvc(st), []
    try:
        _run(svc, cfg, sent)
        assert _specs(svc) == [(f"{A1}{SPEC_END}",)]
        assert "[book] 2 more sniper(s) wait for the next run: the run's 0 s for making snipers is spent" in sent[0]
    finally:
        st.close()


def test_verdict_run_still_sends_each_line(tmp_path):
    """The same plan in verdict mode (two creates, two starts) sends one message a line, as always; a copy list on
    disk changes nothing there."""
    st, cfg = _env(tmp_path, enabled=True)
    _list(cfg, TODAY, *TWO)
    svc, sent = FakeSvc(st), []
    try:
        _run(svc, cfg, sent)
        assert _specs(svc) == [(f"{L1}:book:0.3:lab",), (f"{L2}:book:0.3:lab",)]
        assert len(sent) == 4 and all("\n" not in t and "[book]" in t for t in sent)
        assert "list_day" not in st.coverage("book:last_run")
    finally:
        st.close()


def test_book_line_names_the_copy_list(tmp_path):
    """/book on says in plain words what the book does: in copylist mode it trades the copy list, a sniper per listed
    trader, on the trader's buys of 0.95 SOL or more, 0.2 SOL a buy at the copy list's 0.01 SOL bid, sold 10 s after
    the buy with a 35 % stop, with the stops and the relied-on, spare and never-strand words it always had. Verdict
    mode's line keeps its words."""
    from snipetech.book.switch import book_line

    st, cfg = _copylist(tmp_path)
    st.close()
    paths = OperatorPaths(tmp_path / "data")
    line = book_line(cfg, paths)
    assert "copy list" in line and "0.95" in line and "10 s" in line
    assert "one sniper per listed trader" in line and "0.2 SOL a buy at a 0.01 SOL bid" in line
    assert "sold 10 s after the buy with a 35 % stop behind the timer" in line and "score at least" not in line
    assert "at most 2 SOL a day at risk; it stops below 3 SOL equity, after a 1 SOL day loss" in line
    assert (
        "Each sniper is relied on for one buy, keeps two spares, and is replaced once the wallet holds nothing" in line
    )
    assert "A stop never strands a coin" in line and "up to 3 more buys first" in line
    cfg.book.source = "verdicts"
    assert book_line(cfg, paths) == (
        "it copies only wallets that clear every gate and score at least 0.005 SOL a trade, 0.2-1 SOL a fill, at most "
        "2 SOL a day at risk; it stops below 3 SOL equity, after a 1 SOL day loss, or while the owner's wallet-wide "
        "guard holds (/risk). Each sniper is relied on for one buy, keeps two spares, and is replaced once the wallet "
        "holds nothing. A stop never strands a coin: while the wallet holds one, every book sniper keeps running until "
        "it is sold, and each can make up to 3 more buys first"
    )


# -- one trader, one sniper, across two days' lists (links only from the list traded and yesterday's) --------------


def test_a_trader_whose_wallet_changed_overnight_keeps_one_sniper(tmp_path):
    """Yesterday's list chose A for trader T; today's chooses B and does not list A at all. A's sniper from yesterday
    still runs. The trader keeps one sniper: while the wallet holds a coin A is kept and B gets none; once it holds
    nothing A is stopped and B still gets none in that run (one signal, one sniper), and gets its own in the next."""
    a, b = addr("overnight-a"), addr("overnight-b")
    for case in ("held", "flat"):
        st, cfg = _copylist(tmp_path / case)
        _list(cfg, YESTERDAY, (a, 30, 0.25, "T"))
        _list(cfg, TODAY, (b, 40, 0.20, "T"))
        coin = [{"mint": "M", "amount": 3.0, "value_sol": 0.1}] if case == "held" else []
        svc = FakeSvc(st, snipers=[_sniper(a, "sa")], held=coin)
        try:
            _run(svc, cfg, [])
            assert not _creates(svc), case
            notes = _notes(tmp_path / case)
            assert f"[book] {b[:6]} gets no sniper of its own" in notes and ONE_SNIPER in notes, case
            if case == "held":
                assert not [c for c in svc.calls if c[1] == "sa"]  # kept: a stopped sniper strands its coin
                continue
            assert ("stop", "sa") in svc.calls
            after = FakeSvc(st, snipers=[_sniper(a, "sa", status="idle")])
            _run(after, cfg, [], now=NOW + 300)
            assert _specs(after) == [(f"{b}{SPEC_END}",)]
        finally:
            st.close()


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("not json", id="not-json"),
        pytest.param("[1]", id="not-a-dict"),
        pytest.param('{"day": "2026-11-05", "listed": "no"}', id="no-list-of-wallets"),
        pytest.param('{"day": "2026-11-05", "listed": [{"copies": 3, "trader": "T1"}]}', id="entry-without-wallet"),
        pytest.param(None, id="unreadable"),
    ],
)
def test_a_broken_yesterdays_list_never_stops_todays(tmp_path, text):
    """Yesterday's file only adds ties between a trader's wallets. One that cannot be read, is not a list, or holds an
    entry without a wallet adds none and says nothing, and today's list trades as it would alone."""
    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, *TWO)
    _raw(cfg, YESTERDAY, text)
    svc = FakeSvc(st)
    try:
        _run(svc, cfg, [])
        assert _specs(svc) == [(f"{A1}{SPEC_END}",), (f"{A2}{SPEC_END}",)]
        notes = _notes(tmp_path)
        assert "2026-11-05" not in notes and "cannot be read" not in notes
    finally:
        st.close()


@pytest.mark.parametrize("traded", [TODAY, YESTERDAY], ids=["today-traded", "yesterday-traded"])
def test_links_never_come_from_an_older_list(tmp_path, traded):
    """The ties come from the list traded and, when that is today's, from yesterday's: the day before yesterday's file
    is never read. A trader's wallet found only there is no tie, so its sniper is stopped like any the list does not
    name, and the trader's wallet on the list gets its sniper in the same run."""
    a, b = addr("older-a"), addr("older-b")
    st, cfg = _copylist(tmp_path)
    _list(cfg, YESTERDAY - timedelta(days=1), (a, 30, 0.25, "T"))
    _list(cfg, traded, (b, 40, 0.20, "T"))
    svc = FakeSvc(st, snipers=[_sniper(a, "sa")])
    try:
        _run(svc, cfg, [])
        assert ("stop", "sa") in svc.calls and _specs(svc) == [(f"{b}{SPEC_END}",)]
    finally:
        st.close()


def test_the_copy_lists_traders_are_its_only_ties(tmp_path):
    """In copylist mode the ties are the copy list's traders alone: qualify's records (a wallet's companions, its
    packs) are the verdicts' and never join two of the list's traders. Two traders get two snipers."""
    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, *TWO)
    st.put_score("qualify", A2, {"verdict": {}, "actor": {"mates": [A1], "pack_with": [A1]}})
    st.put_score("qualify", A1, {"verdict": {}, "actor": {"mates": [A2], "pack_with": [A2]}})
    svc = FakeSvc(st)
    try:
        _run(svc, cfg, [])
        assert _specs(svc) == [(f"{A1}{SPEC_END}",), (f"{A2}{SPEC_END}",)]
    finally:
        st.close()


def test_the_lists_wallets_are_checked_for_non_coin_trades(tmp_path, monkeypatch):
    """The list's wallets are checked for trades into a non-coin as the verdicts' are: a listed wallet that swaps into
    a dollar coin is not copied (a copy sniper would follow it there)."""
    from snipetech.book import run as R

    asked = []
    monkeypatch.setattr(R, "non_coin_traders", lambda store, wallets, now: asked.append(wallets) or {A1: "USDC"})
    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, *TWO)
    svc = FakeSvc(st)
    try:
        _run(svc, cfg, [])
        assert asked == [[A1, A2]] and _specs(svc) == [(f"{A2}{SPEC_END}",)]
    finally:
        st.close()


# -- the owner's drop takes its whole trader out; discovery's own bans do not -------------------------------------


def _drop(st, wallet):
    """`wallet` dropped by the owner: the record `book drop` writes beside its ban, the one copylist mode reads."""
    from snipetech.book.state import record_owner_drop

    record_owner_drop(st, wallet, NOW - 3600)


def _stop_line(wallet, sid, why):
    return f"[book] stop {wallet[:6]} copylist ({sid}) — {why}"


MATE = ", a wallet of this trader, was dropped by the owner"  # after the dropped wallet's first six characters


@pytest.mark.parametrize("case", ["no-sniper", "flat", "holding"])
def test_an_owner_dropped_wallet_takes_its_whole_trader_out(tmp_path, case):
    """Trader T lists A and B, and the owner dropped A: no sniper is made for A, and none for B in its stead. Their
    running snipers are stopped while the wallet holds nothing, each line saying why (A was dropped by the owner; B is
    a wallet of A's trader), and kept while it holds a coin (a stopped sniper strands its coin). Trader U, with no
    dropped wallet, gets its sniper as it would alone."""
    a, b, c = addr("ban-a"), addr("ban-b"), addr("ban-c")
    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, (a, 40, 0.30, "T"), (b, 30, 0.25, "T"), (c, 20, 0.20, "U"))
    _drop(st, a)
    snipers = [] if case == "no-sniper" else [_sniper(a, "sa"), _sniper(b, "sb")]
    coin = [{"mint": "M", "amount": 3.0, "value_sol": 0.1}] if case == "holding" else []
    svc = FakeSvc(st, snipers=snipers, held=coin)
    try:
        _run(svc, cfg, [])
        assert _specs(svc) == [(f"{c}{SPEC_END}",)]
        stops = [x for x in svc.calls if x[0] == "stop"]
        if case != "flat":
            assert stops == []
            return
        assert stops == [("stop", "sa"), ("stop", "sb")]
        notes = _notes(tmp_path)
        assert _stop_line(a, "sa", "dropped by the owner") in notes
        assert _stop_line(b, "sb", f"{a[:6]}{MATE}") in notes
    finally:
        st.close()


@pytest.mark.parametrize("link", ["trader-id", "shared-wallet"])
def test_an_owner_drop_takes_out_a_mate_linked_through_yesterdays_list(tmp_path, link):
    """The owner dropped A, which is on yesterday's list only, and today's B is one trader with it through that list
    alone: by the trader id they shared, or through a wallet M listed beside A yesterday and beside B today. Neither B
    nor M gets a sniper, B's running sniper is stopped while the wallet holds nothing with a line naming A, and trader
    U gets its sniper."""
    a, b, c, m = addr("banx-a"), addr("banx-b"), addr("banx-c"), addr("banx-m")
    st, cfg = _copylist(tmp_path)
    if link == "trader-id":
        _list(cfg, YESTERDAY, (a, 30, 0.25, "T"))
        _list(cfg, TODAY, (b, 40, 0.20, "T"), (c, 20, 0.20, "U"))
    else:
        _list(cfg, YESTERDAY, (a, 30, 0.25, "T1"), (m, 20, 0.22, "T1"))
        _list(cfg, TODAY, (m, 10, 0.21, "T7"), (b, 40, 0.20, "T7"), (c, 20, 0.20, "U"))
    _drop(st, a)
    svc = FakeSvc(st, snipers=[_sniper(b, "sb")])
    try:
        _run(svc, cfg, [])
        assert _specs(svc) == [(f"{c}{SPEC_END}",)] and ("stop", "sb") in svc.calls
        assert _stop_line(b, "sb", f"{a[:6]}{MATE}") in _notes(tmp_path)
    finally:
        st.close()


def test_a_wallet_only_discovery_banned_is_still_copied(tmp_path):
    """Discovery bans wallets by itself (platform wallets, labelled ones, wallets a source flags as a bot or an
    exchange), and the copy list's paper scored the list with them in it. In copylist mode only the owner's drops count:
    a listed wallet banned by discovery alone gets its sniper as the list says, and so does its trader."""
    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, *TWO)
    st.upsert_candidate(A1, "solanatracker", {"is_bot": True}, NOW - 3600, status="banned")  # as discovery bans it
    svc = FakeSvc(st)
    try:
        _run(svc, cfg, [])
        assert _specs(svc) == [(f"{A1}{SPEC_END}",), (f"{A2}{SPEC_END}",)]
    finally:
        st.close()


def test_book_drop_writes_the_ban_and_the_owners_drop(tmp_path, capsys):
    """`snipetech book drop <wallet>` bans the wallet as always (verdict mode reads that) and adds it to the owner's own
    drops with the time, beside those already there: the record copylist mode reads. The next copylist run makes no
    sniper for the dropped wallet nor for its trader's other wallet."""
    import time

    from snipetech import cli
    from snipetech.book.state import OWNER_DROPS_KEY, owner_drops
    from snipetech.store import Store

    b = addr("drop-b")
    st, cfg = _copylist(tmp_path)
    st.close()
    db = cfg.storage.db_path
    for w in (A1, A2):
        assert cli.main(["--db", db, "book", "drop", w]) == 0
        assert w[:6] in capsys.readouterr().out
    st = Store(db)
    try:
        assert {c["wallet"] for c in st.candidates(status="banned")} == {A1, A2}
        assert owner_drops(st) == {A1, A2}
        assert all(abs(ts - time.time()) < 600 for ts in st.coverage(OWNER_DROPS_KEY).values())
        _list(cfg, TODAY, (A1, 40, 0.30, "T1"), (b, 30, 0.25, "T1"), (A3, 20, 0.12, "T3"))
        svc = FakeSvc(st)
        _run(svc, cfg, [])
        assert _specs(svc) == [(f"{A3}{SPEC_END}",)]
    finally:
        st.close()


DROPPED = "…: dropped. The book never copies it again, whatever its verdict says; its sniper is stopped by the book's "
DROPPED += "next pass once it holds nothing."


def test_book_drop_says_the_traders_other_wallets_leave_the_copy_list_with_it(tmp_path, capsys):
    """In copylist mode the drop's reply says that the wallet's trader leaves the list with it: no other wallet of that
    trader is copied in its place (copylist.dropped_traders). Verdict mode's reply is the one it always was."""
    from snipetech import cli

    st, cfg = _copylist(tmp_path)
    st.close()
    listed, verdicts = tmp_path / "copylist.toml", tmp_path / "verdicts.toml"
    listed.write_text('[book]\nsource = "copylist"\n')
    verdicts.write_text("")
    assert cli.main(["--config", str(listed), "--db", cfg.storage.db_path, "book", "drop", A1]) == 0
    said = capsys.readouterr().out
    assert said.startswith(f"{A1[:6]}{DROPPED} ") and "its trader's other wallets leave the copy list with it" in said
    assert cli.main(["--config", str(verdicts), "--db", cfg.storage.db_path, "book", "drop", A2]) == 0
    assert capsys.readouterr().out == f"{A2[:6]}{DROPPED}\n"


def test_a_wallet_the_list_does_not_name_is_not_on_the_copy_list(tmp_path):
    """The stop of a sniper whose wallet the copy list does not name says so, not that it dropped out of a ranking."""
    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, *TWO)
    gone = addr("copyrun-gone")
    svc = FakeSvc(st, snipers=[_sniper(gone, "sg")])
    try:
        _run(svc, cfg, [])
        assert ("stop", "sg") in svc.calls and _stop_line(gone, "sg", "not on the copy list") in _notes(tmp_path)
    finally:
        st.close()


# -- the exit: the copy list's, or no sniper ---------------------------------------------------------------------


NOT_MADE = "[book] the copy list's snipers are not made: "  # the run's one line when its exit cannot go out


def test_a_copylist_exit_that_cannot_be_sent_skips_the_create_and_sends_no_other(tmp_path, monkeypatch):
    """The copy list's exit gets the full config's last check, as a wallet's own exit does. When it cannot be sent
    (here the safety bound on a stop-loss tightened to 30 %) every create is skipped: lab, or any other exit, is never
    sent in its place. It is the same exit for every create, so three skipped creates make one line, once a day, in
    the run's one message."""
    from snipetech import oktech

    monkeypatch.setattr(oktech, "EXIT_MAX_STOP_LOSS", 0.30)
    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, *THREE)
    svc, sent = FakeSvc(st), []
    try:
        _run(svc, cfg, sent)
        assert not [c for c in svc.calls if c[0] in ("create", "start")]
        _run(FakeSvc(st), cfg, sent, now=NOW + 300)
        notes = _notes(tmp_path)
        assert notes.count(f"{NOT_MADE}hold10-stop35 cannot be sent: ") == 1 and notes.count("not made") == 1
        assert "wider than -30%" in notes and "no other exit is sent in its place (3 skipped)" in notes
        assert len(sent) == 1 and sent[0].count("not made") == 1 and "\n" not in sent[0]
    finally:
        st.close()


def test_the_copy_lists_arm_goes_out_with_the_copy_lists_exit_or_not_at_all(tmp_path, monkeypatch):
    """A create on the copy list's arm that the plan gave another exit (none does today) is skipped: the copy list's
    arm is never sent with lab."""
    from snipetech.book import policy

    monkeypatch.setattr(policy, "copylist_exit", lambda: policy.FIXED_EXIT)
    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, *TWO)
    svc = FakeSvc(st)
    try:
        _run(svc, cfg, [])
        assert not _creates(svc)
        assert f"{NOT_MADE}the copy list's arm and its exit hold10-stop35 go out together" in _notes(tmp_path)
    finally:
        st.close()


# -- the owner's one message a run ---------------------------------------------------------------------------------


def test_a_run_message_is_one_message_cut_at_3500_characters():
    """The run's lines go out as one message when the run ends, cut at 3,500 characters on a whole line with how many
    more lines the notes hold. Nothing kept: nothing sent."""
    from snipetech.book.run import RunMessage

    sent = []
    msg = RunMessage(Notifier("T", 7, post=lambda u, d: sent.append(d["text"])))
    assert msg.flush() is False and sent == []
    for t in ("[book] create a", "[book] start a"):
        msg.send(t)
    assert sent == []  # held until the end of the run
    assert msg.flush() is True and sent == ["[book] create a\n[book] start a"]
    lines = [f"[book] line {i:03d} " + "x" * 84 for i in range(60)]  # 60 lines of 100 characters
    for t in lines:
        msg.send(t)
    msg.flush()
    text = sent[-1]
    head, tail = text.rsplit("\n", 1)
    assert len(text) <= 3500 and head.split("\n") == lines[:34]  # 34 lines and the tail fit in 3,500; 35 do not
    assert tail == "… (26 more lines in the notes)"
    assert msg.flush() is False and len(sent) == 2  # what was sent is gone


CUT_OFF = "[book] this run was cut off before it ended"


def test_a_run_cancelled_on_its_way_still_sends_its_message(tmp_path):
    """`book run` turns SIGTERM (the machine ends the book's unit after four minutes) into a cancel of the run. The
    run's one message still goes out: what the run did, and a line saying it was cut off."""

    class Hangs(FakeSvc):
        hanging = False

        async def oktech_copylist(self, specs, wallet, **kw):
            if _creates(self):  # OKTech never answers the second create
                self.hanging = True
                await asyncio.Event().wait()
            return await super().oktech_copylist(specs, wallet, **kw)

    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, *TWO)
    svc, sent = Hangs(st), []
    post = Notifier("T", 7, post=lambda u, d: sent.append(d["text"]))

    async def go():
        task = asyncio.ensure_future(run_book(svc, cfg, NOW, notifier=post, balances=lambda w: (10.0, 0.0, [])))
        for _ in range(500):
            await asyncio.sleep(0.01)
            if svc.hanging:
                break
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    try:
        asyncio.run(go())
        assert svc.hanging and len(sent) == 1
        assert f"[book] create {A1[:6]} copylist" in sent[0] and CUT_OFF in sent[0]
        assert CUT_OFF in _notes(tmp_path)
    finally:
        st.close()


def test_book_run_turns_sigterm_into_a_cancel_of_the_run(tmp_path, monkeypatch, capsys):
    """SIGTERM while `book run` runs cancels the run (the watch command's way), so the run's `finally` still sends the
    owner's message; the command prints that the run was cut off and exits 1."""
    import json
    import os
    import signal

    from snipetech import cli
    from snipetech.book import run as R

    async def hangs(svc, cfg, now, **kw):
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.sleep(30)
        raise AssertionError("SIGTERM did not end the run")

    def no_handler(signum, frame):
        raise RuntimeError("book run installed no SIGTERM handler")

    st, cfg = _copylist(tmp_path)
    st.close()
    monkeypatch.setattr(R, "run_book", hangs)
    old = signal.signal(signal.SIGTERM, no_handler)
    try:
        code = cli.main(["--db", cfg.storage.db_path, "book", "run"])
    finally:
        signal.signal(signal.SIGTERM, old)
    out = json.loads(capsys.readouterr().out)
    assert code == 1 and "cut off" in out["cut_off"]


def test_a_once_a_day_line_is_told_once_the_run_message_is_taken(tmp_path):
    """A line every run would send again (a create OKTech refuses) is told once a day, and counts as told only once
    Telegram has taken the run's one message: with Telegram down at the end of a run it goes out with the next run's
    message, and then not again that day."""

    class Full(FakeSvc):
        async def oktech_copylist(self, specs, wallet, **kw):
            raise RuntimeError("TASK_LIMIT: This key already has 200 snipers.")

    def down(url, data):
        raise OSError("telegram did not answer")

    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, *TWO)
    sent = []
    try:
        _run(Full(st), cfg, sent, post=down)
        assert sent == []
        _run(Full(st), cfg, sent, now=NOW + 300)
        assert len(sent) == 1 and sent[0].count("failed") == 2  # told now, both in one message
        _run(Full(st), cfg, sent, now=NOW + 600)
        assert len(sent) == 1  # and once
    finally:
        st.close()


def test_the_last_run_line_names_the_copy_list_not_a_bar(tmp_path):
    """/book status says what the last run saw. In copylist mode no bar applies: the line names the copy list's
    traders and the list's day, or that there was no list to trade."""
    from snipetech.book.state import last_run_line

    st, cfg = _copylist(tmp_path)
    try:
        _run(FakeSvc(st), cfg, [])
        line = last_run_line(st, NOW)
        assert "no copy list to trade" in line and "bar" not in line
        _list(cfg, TODAY, *TWO)
        _run(FakeSvc(st), cfg, [], now=NOW + 300)
        line = last_run_line(st, NOW + 300)
        assert "2 trader(s) from the copy list of 2026-11-06, live: create 2" in line and "bar" not in line
    finally:
        st.close()


# -- the copy list's test ends itself ([book] copylist_stop_after_buys) -------------------------------------------------

TEST_ENDED = "[book] the copy list's test ended itself: "
CANNOT_END = "[book] the copy list's test cannot end itself: "
SWITCHED = NOW - 7200  # the owner switched the book on two hours ago (`book on`)


def _switched_on(cfg, at=SWITCHED):
    from snipetech.book.switch import book_switch

    book_switch(OperatorPaths(_data_dir(cfg)), True, by="test", now=at)


def _data_dir(cfg):
    from pathlib import Path

    return Path(cfg.storage.db_path).resolve().parent


def _ours_on_record(st):
    """A copy list sniper made before the test (removed since): the fees ours pay are on record, 0.001 + 0.009."""
    st.add_oktech_sniper({"id": "old1", "external_id": "old1", "kind": "copy", "source": A3,
                          "name": f"snipetech copy book {A3[:6]} arm:copylist", "config_hash": "h",
                          "payload": {"priorityFee": 0.001, "tipAmount": 0.009, "ctbotWallets": [{"address": A3}]},
                          "created_at": SWITCHED - 86400})  # fmt: skip
    st.remove_oktech_sniper("old1")


def _tape_buys(st, *buys):
    """Buys of the sniper wallet on the tape, each (signature, seconds before now, priority, tip) in lamports, each in
    a coin of its own; and a trade of someone else's seconds ago, so the tape is not behind."""
    from snipetech.models import Trade
    from tests.test_book_run import W

    def trade(sig, ts, user, prio, tip, k):
        return Trade(sig=sig, ev=0, slot=500_000 + k, pos=1, ts=int(ts), mint=addr(f"test-coin-{sig}"), venue="curve",
                     user=user, is_buy=True, quote=2 * 10**8, base=10**12, fee=0, fee_bps=125, q_after=10**10,
                     b_after=10**15, priority=prio, tip=tip)  # fmt: skip

    rows = [trade(sig, NOW - ago, W, prio, tip, k) for k, (sig, ago, prio, tip) in enumerate(buys)]
    st.add_trades([*rows, trade("fresh", NOW - 5, addr("someone else"), 0, 0, len(rows))])


UNTIPPED, TIPPED, HAND = (1_000_000, 0), (1_000_000, 9_000_000), (5_000_000, 16_000_000)


@pytest.mark.parametrize(
    "buys, ended",
    [
        # OKTech sends a buy now and then without its tip: it counts like a tipped one
        pytest.param([UNTIPPED, UNTIPPED, TIPPED], True, id="three-buys-end-it"),
        # the owner's own buy at other fees is no buy of the test's, nor one from before the switch (below)
        pytest.param([UNTIPPED, TIPPED, HAND], False, id="two-buys-and-a-hand-buy-do-not"),
    ],
)
def test_the_copy_lists_test_ends_itself_after_its_buys_since_the_switch(tmp_path, buys, ended):
    """[book] copylist_stop_after_buys = 3: once the bot's buys on the tape since the book was switched on reach 3, the
    run switches the book off and goes on as a run of a book that is off (the running sniper that holds nothing is
    stopped, nothing is made or started), and the owner is told once. Below it the book stays on and trades."""
    from snipetech.book.switch import book_live

    st, cfg = _env(tmp_path, enabled=False, source="copylist", copylist_stop_after_buys=3)
    _switched_on(cfg)
    _ours_on_record(st)
    _list(cfg, TODAY, *TWO)
    _tape_buys(st, ("before", 7300, *TIPPED), *((f"b{k}", 3600 - k * 60, *fee) for k, fee in enumerate(buys)))
    svc, sent = FakeSvc(st, snipers=[_sniper(A1, "s1")]), []
    paths = OperatorPaths(_data_dir(cfg))
    try:
        preview = asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: None), dry=True,
                                       balances=lambda w: (10.0, 0.0, [])))  # fmt: skip
        assert preview["dry"] is True and book_live(cfg, paths) and svc.calls == []  # a dry preview never ends it
        out = _run(svc, cfg, sent)
        told = [line for line in "\n".join(sent).splitlines() if TEST_ENDED in line]
        if ended:
            assert not book_live(cfg, paths) and out["kill_reason"] == "book off"
            assert svc.calls == [("stop", "s1")] and not _creates(svc)
            assert len(told) == 1 and "3 buys" in told[0] and "copylist_stop_after_buys" in told[0]
            again = []
            _run(svc, cfg, again)  # the book is off now: nothing more to end, and nothing said again
            assert not [line for line in again if TEST_ENDED in line]
        else:
            assert book_live(cfg, paths) and out["dry"] is False and not told
            assert ("stop", "s1") not in svc.calls and {s[0].split(":")[0] for s in _specs(svc)} == {A2}
    finally:
        st.close()


def test_the_copy_lists_test_end_keeps_the_sniper_beside_a_coin(tmp_path):
    """The test ends while the wallet holds a coin: the book is off and makes nothing, and the running sniper keeps
    running until the coin is sold (a stopped sniper sells nothing)."""
    from snipetech.book.switch import book_live

    st, cfg = _env(tmp_path, enabled=False, source="copylist", copylist_stop_after_buys=3)
    _switched_on(cfg)
    _ours_on_record(st)
    _list(cfg, TODAY, *TWO)
    _tape_buys(st, *((f"b{k}", 3600 - k * 60, *TIPPED) for k in range(3)))
    held = [{"mint": addr("test-coin-b2"), "amount": 3.0, "value_sol": 0.1}]
    svc, sent = FakeSvc(st, snipers=[_sniper(A1, "s1")], held=held), []
    try:
        out = _run(svc, cfg, sent, balances=(10.0, 0.0, held))
        assert not book_live(cfg, OperatorPaths(_data_dir(cfg))) and out["kill_reason"] == "book off"
        assert svc.calls == [] and any(TEST_ENDED in line for line in sent)
    finally:
        st.close()


def test_a_book_on_through_its_config_cannot_end_its_test_and_says_so(tmp_path):
    """[book] enabled = true keeps the book on whatever its switch says: the test cannot end itself, and the owner is
    told so once a day; the book trades on."""
    st, cfg = _copylist(tmp_path, copylist_stop_after_buys=3)
    _switched_on(cfg)
    _ours_on_record(st)
    _list(cfg, TODAY, *TWO)
    _tape_buys(st, *((f"b{k}", 3600 - k * 60, *TIPPED) for k in range(4)))
    svc, sent = FakeSvc(st), []
    try:
        out = _run(svc, cfg, sent)
        assert out["dry"] is False and len(_creates(svc)) == 2
        said = [line for line in "\n".join(sent).splitlines() if CANNOT_END in line]
        assert len(said) == 1 and "enabled = true" in said[0] and not any(TEST_ENDED in s for s in sent)
        again = []
        _run(FakeSvc(st), cfg, again, now=NOW + 300)
        assert not any(CANNOT_END in s for s in again)  # once a day
    finally:
        st.close()


def test_the_switch_says_when_the_book_was_switched_on(tmp_path):
    """The time `book on` wrote in the switch file; a file written by hand (no time in it) gives its own time; no file
    gives none."""
    import os

    from snipetech.book.switch import book_flag, book_switch, book_switched_at

    paths = OperatorPaths(tmp_path / "data")
    assert book_switched_at(paths) is None
    book_switch(paths, True, by="owner", now=NOW - 60)
    assert book_switched_at(paths) == NOW - 60
    book_flag(paths).write_text("on")
    os.utime(book_flag(paths), (NOW - 30, NOW - 30))
    assert book_switched_at(paths) == NOW - 30


# -- only a list chosen from a whole window is traded ([book] copylist_min_window_days) --------------------------------

NOT_TRADED = "[book] the copy list of 2026-11-06 is not traded: "


@pytest.mark.parametrize(
    "found, extra, why",
    [
        pytest.param(5, None, "it was chosen from 5 of 7 days", id="five-of-seven-days"),
        pytest.param(7, {"rule": None}, "it does not say which days it was chosen from", id="no-window"),
        pytest.param(7, {"window_days": None}, "it does not say which days it was chosen from", id="no-days"),
    ],
)
def test_a_list_chosen_from_part_of_its_window_is_not_traded(tmp_path, found, extra, why):
    """Today's list was chosen from 5 of its rule's 7 days (or does not say): no trader is wanted, so nothing is made
    and the running sniper that holds nothing is stopped; the owner is told once a day which list and why."""
    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, *TWO, found=[(TODAY - timedelta(days=i)).isoformat() for i in range(found, 0, -1)], extra=extra)
    svc, sent = FakeSvc(st, snipers=[_sniper(A1, "s1")]), []
    try:
        out = _run(svc, cfg, sent)
        assert not _creates(svc) and ("stop", "s1") in svc.calls
        said = [line for line in "\n".join(sent).splitlines() if NOT_TRADED in line]
        assert len(said) == 1 and why in said[0] and "no trader is wanted" in said[0]
        assert st.coverage("book:last_run")["list_day"] is None and out["dry"] is False
        again = []
        _run(FakeSvc(st), cfg, again, now=NOW + 300)
        assert not any(NOT_TRADED in s for s in again)  # once a day
    finally:
        st.close()


def test_the_owners_shorter_window_trades_a_list_of_fewer_days(tmp_path):
    """[book] copylist_min_window_days = 5: a list chosen from 5 of its rule's 7 days is traded."""
    st, cfg = _copylist(tmp_path, copylist_min_window_days=5)
    _list(cfg, TODAY, *TWO, found=[(TODAY - timedelta(days=i)).isoformat() for i in range(5, 0, -1)])
    svc = FakeSvc(st)
    try:
        _run(svc, cfg, [])
        assert len(_creates(svc)) == 2
    finally:
        st.close()


# -- overnight: today's list is written at 00:47 UTC before yesterday's day is built (about two hours later) ------------

STANDS_IN = "[book] yesterday's copy list (2026-11-05) stands in for today's: "
SIX_DAYS = [(TODAY - timedelta(days=i)).isoformat() for i in range(7, 1, -1)]  # yesterday not built yet


def test_yesterdays_whole_list_stands_in_while_todays_is_short(tmp_path):
    """Today's list was chosen from 6 of 7 days (yesterday's day is not built yet): yesterday's list, chosen from a
    whole window, is traded with its own rows, as before today's was written; a note says so once a day and is never
    sent to the owner (the copier keeps trading). Once today's list is rewritten whole, it is traded."""
    st, cfg = _copylist(tmp_path)
    _list(cfg, YESTERDAY, *TWO)
    _list(cfg, TODAY, (A3, 20, 0.12, "T3"), found=SIX_DAYS)
    svc, sent = FakeSvc(st), []
    try:
        _run(svc, cfg, sent)
        assert _specs(svc) == [(f"{A1}{SPEC_END}",), (f"{A2}{SPEC_END}",)]
        assert st.coverage("book:last_run")["list_day"] == "2026-11-05"
        notes = _notes(tmp_path)
        said = [line for line in notes.splitlines() if STANDS_IN in line]
        assert len(said) == 1 and "today's is not traded yet (it was chosen from 6 of 7 days)" in said[0]
        assert not any(STANDS_IN in s for s in sent) and NOT_TRADED not in notes
        _run(FakeSvc(st), cfg, [], now=NOW + 300)
        assert _notes(tmp_path).count(STANDS_IN) == 1  # once a day
        _list(cfg, TODAY, (A3, 20, 0.12, "T3"))  # yesterday's day built: today's list rewritten from all seven
        svc = FakeSvc(st)
        _run(svc, cfg, [], now=NOW + 600)
        assert _specs(svc) == [(f"{A3}{SPEC_END}",)]
        assert st.coverage("book:last_run")["list_day"] == "2026-11-06"
    finally:
        st.close()


@pytest.mark.parametrize(
    "yesterday",
    [
        pytest.param({"found": [(YESTERDAY - timedelta(days=i)).isoformat() for i in range(5, 0, -1)]}, id="short"),
        pytest.param({"extra": {"day": "2026-11-04"}}, id="another-days-list"),
        pytest.param(None, id="cannot-be-read"),
    ],
)
def test_a_short_list_of_today_has_no_stand_in_but_a_whole_list_of_yesterday(tmp_path, yesterday):
    """Today's list is short and yesterday's is short too, holds another day's list, or cannot be read: no trader is
    wanted, as before (the running sniper that holds nothing is stopped), and the owner is told why today's list is
    not traded."""
    st, cfg = _copylist(tmp_path)
    if yesterday is None:
        _raw(cfg, YESTERDAY, "{")
    else:
        _list(cfg, YESTERDAY, *TWO, **yesterday)
    _list(cfg, TODAY, *TWO, found=SIX_DAYS)
    svc, sent = FakeSvc(st, snipers=[_sniper(A1, "s1")]), []
    try:
        _run(svc, cfg, sent)
        assert not _creates(svc) and ("stop", "s1") in svc.calls
        said = [line for line in "\n".join(sent).splitlines() if NOT_TRADED in line]
        assert len(said) == 1 and "chosen from 6 of 7 days" in said[0] and "no trader is wanted" in said[0]
        assert "stands in for today's" not in _notes(tmp_path)
        assert st.coverage("book:last_run")["list_day"] is None
    finally:
        st.close()


# -- OKTech's wallet is ours: checked by its name before anything is made, started, retired or stopped ----------------

NOT_CHECKED = "[book] OKTech's buying wallet cannot be checked: "


@pytest.mark.parametrize(
    "wallets, why",
    [
        pytest.param(("OTHER",), "OKTech has no wallet named SNIPER", id="no-wallet-of-that-name"),
        pytest.param(None, "OKTech's answer names no wallets", id="an-answer-without-wallets"),
    ],
)
def test_a_run_that_cannot_find_oktechs_wallet_makes_starts_and_stops_nothing(tmp_path, wallets, why):
    """Today's list wants A1 (its sniper idle: a start is due), A2 and A3 (creates are due); a sniper the list no longer
    wants holds nothing (a stop is due). OKTech lists no wallet under the name the book's creates give, or names none:
    the run makes, starts, retires and stops nothing (every sniper is kept as it is), and the owner is told once a day.
    The check is by name: no answer of OKTech's on record gives a wallet's address."""
    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, *THREE)
    snipers = [_sniper(A1, "s1", status="idle"), _sniper(addr("not-listed"), "s9")]
    svc, sent = FakeSvc(st, snipers=snipers, wallets=wallets), []
    try:
        _run(svc, cfg, sent)
        assert svc.calls == []
        said = [line for line in "\n".join(sent).splitlines() if NOT_CHECKED in line]
        assert len(said) == 1 and why in said[0]
        again = []
        _run(FakeSvc(st, snipers=snipers, wallets=wallets), cfg, again, now=NOW + 300)
        assert not any(NOT_CHECKED in s for s in again)  # once a day
    finally:
        st.close()


@pytest.mark.parametrize("named, listed", [("", ("SNIPER", "another")), ("MINE", ("MINE",))])
def test_a_run_finds_oktechs_wallet_by_the_name_its_creates_give(tmp_path, named, listed):
    """[oktech] wallet names the wallet the creates buy from (empty: SNIPER); OKTech listing it is all the check asks."""
    st, cfg = _copylist(tmp_path)
    cfg.oktech.wallet = named
    _list(cfg, TODAY, *TWO)
    svc = FakeSvc(st, wallets=listed)
    try:
        _run(svc, cfg, [])
        assert [c[2] for c in _creates(svc)] == [named or "SNIPER"] * 2
    finally:
        st.close()


def test_a_list_file_holding_another_days_list_is_not_traded(tmp_path):
    """Today's file holds yesterday's list (its `day` says so): broken, so no trader is wanted and the owner is told
    once a day that the file cannot be read."""
    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, *TWO, extra={"day": YESTERDAY.isoformat()})
    svc, sent = FakeSvc(st, snipers=[_sniper(A1, "s1")]), []
    try:
        _run(svc, cfg, sent)
        assert not _creates(svc) and ("stop", "s1") in svc.calls
        broken = "[book] the copy list of 2026-11-06 cannot be read"
        said = [line for line in "\n".join(sent).splitlines() if broken in line]
        assert len(said) == 1 and "2026-11-05" in said[0]
    finally:
        st.close()
