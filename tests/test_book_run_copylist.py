"""`book run` with [book] source "copylist": the run reads today's copy list (else yesterday's) in place of the
verdicts, books its traders through the plan, sends each create with the copy list's own bid and exit (or not at all),
and tells the owner in one message a run. Verdict mode keeps its own reading and one message a line."""

import asyncio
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
A1, A2 = addr("copyrun-a1"), addr("copyrun-a2")
TWO = ((A1, 30, 0.30, "T1"), (A2, 25, 0.20, "T2"))  # two traders, a wallet each
SPEC_END = ":book:0.95:hold10-stop35"  # the list's floor (copylist_min_leader_sol) and the copy list's exit


def _list(cfg, day, *entries):
    """The copy list of `day` where `copylist list` writes it, each entry (wallet, copies, mean, trader)."""
    listed = [{"wallet": w, "copies": c, "mean": m, "trader": t} for w, c, m, t in entries]
    copylist_store.write_json(copylist_store.root(cfg), "list", day, {"day": day.isoformat(), "listed": listed})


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


# -- the exit: the copy list's, or no sniper ---------------------------------------------------------------------


def test_a_copylist_exit_that_cannot_be_sent_skips_the_create_and_sends_no_other(tmp_path, monkeypatch):
    """The copy list's exit gets the full config's last check, as a wallet's own exit does. When it cannot be sent
    (here the safety bound on a stop-loss tightened to 30 %) its create is skipped, with a note once a day: lab, or any
    other exit, is never sent in its place."""
    from snipetech import oktech

    monkeypatch.setattr(oktech, "EXIT_MAX_STOP_LOSS", 0.30)
    st, cfg = _copylist(tmp_path)
    _list(cfg, TODAY, *TWO)
    svc = FakeSvc(st)
    try:
        _run(svc, cfg, [])
        assert not [c for c in svc.calls if c[0] in ("create", "start")]
        _run(FakeSvc(st), cfg, [], now=NOW + 300)
        notes = _notes(tmp_path)
        for w in (A1, A2):
            assert notes.count(f"[book] create {w[:6]} skipped: hold10-stop35 cannot be sent: ") == 1
        assert "wider than -30%" in notes and "no other exit is sent in its place" in notes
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
        assert f"[book] create {A1[:6]} skipped" in _notes(tmp_path)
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
