"""The book runner: dry mode writes what it would do and calls nothing; live mode executes stop → create → start with a
Telegram line each; below the equity floor it is dry whatever the config says; the CLI refuses --live when disabled."""

import asyncio
import time

import pytest

from snipetech.book.run import run_book
from snipetech.book.state import day_accounting, record_run
from snipetech.cli import build_parser
from snipetech.config import Config
from snipetech.operator.notify import Notifier
from snipetech.operator.paths import OperatorPaths
from snipetech.store import Store

NOW = 1_793_923_200 + 10 * 3600  # 10:00 UTC on 6 Nov
W = "6VFrZ15Vi3cfZCL2MxiSrFBMdqphamoCmh8bc1UJF6at"
L1, L2 = "L1" + "x" * 30, "L2" + "y" * 30


class FakeSvc:
    def __init__(self, store, snipers=None, held=None, fail=(), held_later=None, cfg=None, wallets=("SNIPER",)):
        self.store, self._snipers, self._held, self.calls = store, snipers or [], held or [], []
        self._fail, self._held_later, self._reads = set(fail), held_later, 0  # held_later: what later reads see
        self.cfg = cfg or Config()
        self._wallets = wallets  # OKTech's wallets, by name as its answer gives them (None: an answer naming none)

    async def oktech_status(self):
        named = {"wallets": list(self._wallets)} if self._wallets is not None else {}
        return {"snipers": list(self._snipers)} | named

    async def open_positions(self, address, ignore=()):
        self._reads += 1
        held = self._held_later if self._held_later is not None and self._reads > 1 else self._held
        return [h for h in held if h.get("mint") not in set(ignore or ())]  # as positions.filter_positions does

    async def oktech_task(self, action, task_id):
        self.calls.append((action, task_id))
        if (action, task_id) in self._fail:
            raise RuntimeError(f"{action} refused")
        return {"ok": True}

    async def oktech_copylist(self, specs, wallet, create=False, buy_sol=0.05, max_buys=5, exit_name="lab", priority_fee=None, tip=None,
                              send_count=None, tag="", compute_units=None, salt="", **kw):  # fmt: skip
        # the arm reaches the create as the fee policy's floor (fee_floor); the call records it where the bid was
        floor = kw.pop("fee_floor", None) or {}
        priority_fee = floor.get("buy_priority", priority_fee)
        tip = floor.get("buy_tip", tip)
        self.calls.append(("create", tuple(specs), wallet, buy_sol, max_buys, priority_fee, tip, send_count, tag))
        self.salts = getattr(self, "salts", []) + [salt]
        self.exits = getattr(self, "exits", []) + [(exit_name, kw)]  # the exit asked for, and any exit_params
        return {
            "snipers": [
                {
                    "id": s.split(":")[0],
                    "oktech_id": f"new-{len(self.calls)}-{i}",
                    "status": "idle",
                    "name": f"snipetech copy book {s[:6]} {tag}",
                }
                for i, s in enumerate(specs)
            ]
        }


def _env(tmp_path, **book):
    data = tmp_path / "data"
    OperatorPaths(data).ensure()
    st = Store(data / "snipetech.db")
    # the measure stage ran a minute ago: the owner's wallet-wide guard reads the fills it writes, and a stage that has
    # stopped while the wallet trades on the tape is a day the guard cannot tell (operator/risk_guard.py)
    st.set_coverage("measure:last_ts", {"ts": int(NOW) - 60})
    cfg = Config()
    cfg.storage.db_path = str(data / "snipetech.db")
    cfg.operator.wallet = W
    cfg.oktech.wallet = "SNIPER"
    for k, v in book.items():
        setattr(cfg.book, k, v)
    for w, score in ((L1, 0.03), (L2, 0.02)):
        st.upsert_candidate(w, "tape", {}, NOW - 3600)
        st.put_verdict({"wallet": w, "computed_at": NOW - 3600, "status": "qualified", "score": score, "next_review": NOW + 86400,
                        "n_tape": 30, "copy_plan": {"min_leader_sol": 0.3, "exit_name": "lab"}})  # fmt: skip
    return st, cfg


def test_day_accounting_and_record_run(tmp_path):
    st, cfg = _env(tmp_path)
    try:
        st.put_fill({"sig": "B1", "ts": NOW - 3600, "wallet": W, "side": "buy", "sol": 0.2})
        st.put_fill({"sig": "S1", "ts": NOW - 1800, "wallet": W, "side": "sell", "sol": 0.15, "pnl_sol": -0.052})
        st.put_fill({"sig": "OLD", "ts": NOW - 20 * 3600, "wallet": W, "side": "buy", "sol": 0.5})  # yesterday
        acc = day_accounting(st, W, NOW, equity_now=3.5)
        assert (
            acc["day"] == "2026-11-06"
            and acc["realised_sol"] == -0.052
            and acc["risk_used_sol"] == 0.2
            and acc["equity_at_day_start"] == 3.5
        )
        acc2 = day_accounting(st, W, NOW + 60, equity_now=3.1)
        assert acc2["equity_at_day_start"] == 3.5  # fixed for the day
        record_run(st, {"kill_reason": None, "actions": [{"kind": "create"}, {"kind": "keep"}]}, dry=True, now=NOW)
        last = st.coverage("book:last_run")
        assert last["dry"] is True and last["actions"] == {"create": 1, "keep": 1} and last["ts"] == NOW
    finally:
        st.close()


def test_a_book_that_is_off_stops_its_own_snipers(tmp_path):
    """/book off: the routine run stops the book's snipers that hold nothing (safety, not new money) and creates
    nothing; an explicit dry preview never acts."""
    st, cfg = _env(tmp_path)  # enabled=false, no BOOK_ON flag
    svc = FakeSvc(st, snipers=[{"id": "s9", "name": "snipetech copy book OLDWAL arm:control", "status": "running"}])
    try:
        preview = asyncio.run(run_book(svc, cfg, NOW, dry=True, balances=lambda w: (10.0, 0.0, [])))
        assert svc.calls == [] and preview["dry"] is True
        out = asyncio.run(run_book(svc, cfg, NOW, balances=lambda w: (10.0, 0.0, [])))
        assert out["kill_reason"] == "book off" and svc.calls == [("stop", "s9")]
    finally:
        st.close()


def test_while_a_coin_is_held_the_book_stops_none_of_its_snipers(tmp_path):
    """A measured fill can name the wrong leader (a co-buying leader, a failed leader attempt, an older closed position
    in the same coin), so the book never narrows "who holds the coin" from fills: while the wallet holds any coin, it
    keeps every book sniper and tells the owner, since each can still buy up to its cap."""
    st, cfg = _env(tmp_path, enabled=True)
    st.put_fill({"sig": "b1", "ts": NOW - 60, "slot": 1, "wallet": W, "wallet_copied": L1, "mint": "M", "side": "buy",
                 "sol": 0.2, "tokens": 1000.0})  # fmt: skip
    snipers = [{"id": "k1", "name": f"snipetech copy book {L1[:6]} arm:control", "status": "running"},
               {"id": "k2", "name": f"snipetech copy book {L2[:6]} arm:control", "status": "running"}]  # fmt: skip
    svc = FakeSvc(st, snipers=snipers, held=[{"mint": "M", "amount": 3.0, "value_sol": 0.1}])
    sent = []
    try:
        out = asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: sent.append(d["text"])),
                                   balances=lambda w: (1.0, 0.0, [{"mint": "M"}])))  # fmt: skip
        assert out["kill_reason"] == "equity below floor" and svc.calls == []
        assert len(sent) == 1 and "2 book sniper(s) kept running" in sent[0] and "up to 3" in sent[0]
    finally:
        st.close()


def test_dry_mode_calls_nothing(tmp_path):
    st, cfg = _env(tmp_path)  # enabled=false
    svc = FakeSvc(st, snipers=[])
    sent = []
    try:
        out = asyncio.run(
            run_book(
                svc,
                cfg,
                NOW,
                notifier=Notifier("T", 7, post=lambda u, d: sent.append(d["text"])),
                balances=lambda w: (10.0, 0.0, []),
            )
        )
        assert out["dry"] is True and out["actions"]["create"] == 2 and "stop" not in out["actions"]
        assert svc.calls == [] and sent == []
        notes = (tmp_path / "data" / "operator" / "notes.md").read_text()
        assert "[book dry] would create" in notes
        out2 = asyncio.run(
            run_book(svc, cfg, NOW + 300, balances=lambda w: (10.0, 0.0, []))
        )  # the same plan again: no new note lines
        assert (tmp_path / "data" / "operator" / "notes.md").read_text() == notes and out2["dry"] is True
    finally:
        st.close()


def test_live_mode_executes_in_order_with_telegram_lines(tmp_path):
    st, cfg = _env(tmp_path, enabled=True)
    svc = FakeSvc(st, snipers=[{"id": "s9", "name": "snipetech copy book OLDWAL arm:control", "status": "running"},
                               {"id": "s1", "name": f"snipetech copy book {L1[:6]} arm:control", "status": "idle"}])  # fmt: skip
    sent = []
    try:
        out = asyncio.run(
            run_book(
                svc,
                cfg,
                NOW,
                notifier=Notifier("T", 7, post=lambda u, d: sent.append(d["text"])),
                balances=lambda w: (10.0, 0.0, []),
            )
        )
        assert out["dry"] is False
        kinds = [c[0] for c in svc.calls]
        assert kinds == ["stop", "create", "start", "start"]  # stop s9, create L2, start the new one and the idle s1
        create = next(c for c in svc.calls if c[0] == "create")
        assert create[1] == (f"{L2}:book:0.3:lab",) and create[2] == "SNIPER" and create[3] == 0.2 and create[4] == 3
        assert create[5] == 0.001 and create[6] == 0.002 and create[7] == 1 and create[8] == "arm:control"
        assert len(sent) == 4 and all("[book]" in t for t in sent)
        assert st.coverage("book:last_run")["dry"] is False
    finally:
        st.close()


NOT_CHECKED = "[book] OKTech's buying wallet cannot be checked: "


@pytest.mark.parametrize(
    "wallets, why",
    [
        pytest.param(("OTHER",), "OKTech has no wallet named SNIPER", id="no-wallet-of-that-name"),
        pytest.param(None, "OKTech's answer names no wallets", id="an-answer-without-wallets"),
    ],
)
def test_a_verdict_run_that_cannot_find_oktechs_wallet_makes_starts_and_stops_nothing(tmp_path, wallets, why):
    """The run of test_live_mode_executes_in_order_with_telegram_lines, with OKTech listing no wallet under the name the
    book's creates give ([oktech] wallet, else SNIPER), or naming none: nothing is stopped, made or started (every
    sniper is kept as it is), and the owner is told once a day."""
    st, cfg = _env(tmp_path, enabled=True)
    snipers = [{"id": "s9", "name": "snipetech copy book OLDWAL arm:control", "status": "running"},
               {"id": "s1", "name": f"snipetech copy book {L1[:6]} arm:control", "status": "idle"}]  # fmt: skip
    svc, sent = FakeSvc(st, snipers=snipers, wallets=wallets), []
    note = Notifier("T", 7, post=lambda u, d: sent.append(d["text"]))
    try:
        asyncio.run(run_book(svc, cfg, NOW, notifier=note, balances=lambda w: (10.0, 0.0, [])))
        assert svc.calls == []
        said = [t for t in sent if NOT_CHECKED in t]
        assert len(said) == 1 and why in said[0]
        asyncio.run(run_book(FakeSvc(st, snipers=snipers, wallets=wallets), cfg, NOW + 300, notifier=note,
                             balances=lambda w: (10.0, 0.0, [])))  # fmt: skip
        assert len([t for t in sent if NOT_CHECKED in t]) == 1  # once a day
    finally:
        st.close()


def test_forced_dry_below_floor_and_when_holding(tmp_path):
    st, cfg = _env(tmp_path, enabled=True)
    svc = FakeSvc(
        st,
        snipers=[{"id": "s9", "name": "snipetech copy book OLDWAL arm:control", "status": "running"}],
        held=[{"mint": "M", "amount": 3.0}],
    )
    sent = []
    try:
        out = asyncio.run(
            run_book(
                svc,
                cfg,
                NOW,
                notifier=Notifier("T", 7, post=lambda u, d: sent.append(d["text"])),
                balances=lambda w: (1.0, 0.0, [{"mint": "M"}]),
            )
        )
        assert out["dry"] is True and out["kill_reason"] == "equity below floor" and svc.calls == []
        assert any("floor" in t for t in sent)  # a kill is always announced
    finally:
        st.close()


def test_cli_book_parses_and_refuses_live_when_disabled():
    p = build_parser()
    a = p.parse_args(["book", "run"])
    assert a.cmd == "book" and a.action == "run" and a.live is False
    a = p.parse_args(["book", "run", "--live"])
    assert a.live is True


def test_owner_stop_flag_kills_the_book_even_when_live(tmp_path):
    """/stop writes operator/STOP; a live book must not create or start anything while it exists, and stops its own
    non-holding snipers (the kill path)."""
    st, cfg = _env(tmp_path, enabled=True)
    OperatorPaths(tmp_path / "data").stop_flag.write_text(str(NOW))
    svc = FakeSvc(st, snipers=[{"id": "b1", "name": f"snipetech copy book {L1[:6]} arm:control", "status": "running"}])
    sent = []
    try:
        out = asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: sent.append(d["text"])),
                                   balances=lambda w: (10.0, 0.0, [])))  # fmt: skip
        assert out["kill_reason"] == "owner /stop" and ("stop", "b1") in svc.calls
        assert not any(c[0] in ("create", "start") for c in svc.calls)
    finally:
        st.close()


def test_book_equity_counts_the_coins_held(tmp_path):
    """The book's own buys move SOL into coins; equity = SOL + WSOL + the tape value of the coins held, or the book
    would trip its own floor after a few fills."""
    from snipetech.operator.risk_guard import set_risk

    st, cfg = _env(tmp_path)
    # the owner's floor at the book's 3 SOL: a 3.5 SOL wallet is under the guard's 10 SOL, and this is about the floor
    # itself (since 7 Nov the owner's /risk floor is the book's floor too)
    set_risk(OperatorPaths(tmp_path / "data"), {"floor_sol": 3.0}, "test", NOW)
    svc = FakeSvc(st, held=[{"mint": "M", "amount": 1.0, "value_sol": 2.5, "priced": True}])
    try:
        out = asyncio.run(
            run_book(
                svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: None), balances=lambda w: (1.0, 0.0, [])
            )
        )
        assert out["kill_reason"] is None  # 1.0 + 2.5 = 3.5 SOL, above the 3.0 floor
        st.put_fill({"sig": "BM", "ts": NOW - 600, "wallet": W, "side": "buy", "mint": "M", "sol": 0.2})  # ours
        unpriced = FakeSvc(st, held=[{"mint": "M", "amount": 1.0, "value_sol": None, "priced": False}])
        out2 = asyncio.run(
            run_book(
                unpriced, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: None), balances=lambda w: (1.0, 0.0, [])
            )
        )
        assert out2["kill_reason"] == "equity unknown"  # an unpriced coin: no number to compare with the floor
    finally:
        st.close()


def test_a_banned_wallet_is_never_booked(tmp_path):
    """A wallet banned after it qualified keeps its qualified verdict; the book must not copy it."""
    st, cfg = _env(tmp_path, enabled=True)
    st.set_candidate_status(L1, "banned")
    svc = FakeSvc(st)
    try:
        asyncio.run(
            run_book(
                svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: None), balances=lambda w: (10.0, 0.0, [])
            )
        )
        created = [c for c in svc.calls if c[0] == "create"]
        assert created and all(not any(spec.startswith(L1) for spec in c[1]) for c in created)
    finally:
        st.close()


def test_the_owners_book_switch_makes_the_book_live(tmp_path):
    from snipetech.book.switch import book_switch

    st, cfg = _env(tmp_path)  # [book] enabled is false in the config
    book_switch(OperatorPaths(tmp_path / "data"), True, "test", NOW)
    svc = FakeSvc(st)
    try:
        out = asyncio.run(
            run_book(
                svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: None), balances=lambda w: (10.0, 0.0, [])
            )
        )
        assert out["dry"] is False and any(c[0] == "create" for c in svc.calls)
    finally:
        st.close()


def test_the_book_adds_no_sniper_while_a_runner_drives_the_wallet(tmp_path):
    """The owner's 5 SOL day (21 Nov) runs its own two copy snipers through `oktech cycle` on the book's wallet. A book
    sniper armed beside them buys from the same wallet: the runner reads its buys as its own (a coin held holds its
    re-arms back; a buy with no Cented or Decu buy before it is out of place, and two of them end the day). So while a
    cycler or a guard drives the wallet the book creates, starts and replaces nothing; once the job has ended it does."""
    import json
    import os

    st, cfg = _env(tmp_path, enabled=True)
    paths = OperatorPaths(tmp_path / "data")
    meta = {"id": "20261121-230000-aaaaaa", "argv": ["oktech", "cycle", "--id", "x", "--address", W], "started": NOW - 60,
            "running": True, "pid": os.getpid()}  # fmt: skip
    paths.jobs.mkdir(parents=True, exist_ok=True)
    (paths.jobs / f"{meta['id']}.json").write_text(json.dumps(meta))
    post = lambda u, d: None
    try:
        svc = FakeSvc(st)
        asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=post), balances=lambda w: (10.0, 0.0, [])))
        assert not [c for c in svc.calls if c[0] in ("create", "start")], svc.calls
        (paths.jobs / f"{meta['id']}.exit").write_text("0")  # the run ended
        svc2 = FakeSvc(st)
        asyncio.run(run_book(svc2, cfg, NOW + 300, notifier=Notifier("T", 7, post=post),
                             balances=lambda w: (10.0, 0.0, [])))  # fmt: skip
        assert any(c[0] == "create" for c in svc2.calls)
    finally:
        st.close()


def test_cli_book_switch_parses():
    p = build_parser()
    assert p.parse_args(["book", "on"]).action == "on" and p.parse_args(["book", "off"]).action == "off"
    assert p.parse_args(["book", "status"]).action == "status"


def test_cli_book_off_says_where_the_switch_is_and_whether_it_held(tmp_path, capsys):
    from snipetech import cli

    db = tmp_path / "data" / "snipetech.db"
    assert cli.main(["--db", str(db), "book", "on"]) == 0
    assert cli.main(["--db", str(db), "book", "off"]) == 0
    out = capsys.readouterr().out
    assert str(tmp_path / "data" / "operator" / "BOOK_ON") in out and "stops its snipers that hold nothing" in out


def test_the_owners_bar_decides_which_wallets_the_book_copies(tmp_path):
    """`book bar 0.025` (or /book bar 0.025 in Telegram) copies only wallets scoring at least that; `default` goes back
    to the config's min_score. Only the owner sets it: the strategist's overlay has no access to this file."""
    from snipetech.book.switch import book_bar, effective_min_score

    st, cfg = _env(tmp_path)  # L1 scores 0.03, L2 0.02; the config's bar is 0.005
    paths = OperatorPaths(tmp_path / "data")
    svc = FakeSvc(st)
    try:
        assert effective_min_score(cfg, paths) == 0.005
        book_bar(paths, 0.025, "test", NOW)
        assert effective_min_score(cfg, paths) == 0.025
        out = asyncio.run(run_book(svc, cfg, NOW, dry=True, balances=lambda w: (10.0, 0.0, [])))
        assert out["ranked"] == 1 and out["actions"].get("create") == 1
        book_bar(paths, None, "test", NOW)
        assert effective_min_score(cfg, paths) == 0.005
    finally:
        st.close()


def test_cli_book_bar_parses():
    a = build_parser().parse_args(["book", "bar", "0.001"])
    assert a.action == "bar" and a.value == "0.001"
    assert build_parser().parse_args(["book", "bar"]).value is None


def test_book_status_says_why_it_is_not_buying(tmp_path):
    """The owner asks "is it running?": the last run's line says what the book saw, e.g. no wallet above the bar and
    the best one it has."""
    from snipetech.book.state import last_run_line
    from snipetech.book.switch import book_bar

    st, cfg = _env(tmp_path, enabled=True)  # L1 0.03, L2 0.02
    paths = OperatorPaths(tmp_path / "data")
    svc = FakeSvc(st)
    try:
        assert "has not run yet" in last_run_line(st)
        book_bar(paths, 0.05, "test", NOW)
        asyncio.run(run_book(svc, cfg, NOW, dry=True, balances=lambda w: (10.0, 0.0, [])))
        line = last_run_line(st)
        assert "no qualified wallet scores at least the bar" in line and L1[:6] in line and "0.03" in line
        book_bar(paths, None, "test", NOW)
        asyncio.run(run_book(svc, cfg, NOW + 300, dry=True, balances=lambda w: (10.0, 0.0, [])))
        assert "2 wallet(s) above the bar" in last_run_line(st)
        asyncio.run(run_book(svc, cfg, NOW + 600, dry=True, balances=lambda w: (1.0, 0.0, [])))
        assert "halted: equity below floor" in last_run_line(st)
    finally:
        st.close()


def test_a_book_that_is_off_does_not_page_the_owner_about_its_floor(tmp_path):
    """Off and below the floor with nothing of its own running: a note, not a Telegram message every day."""
    st, cfg = _env(tmp_path)  # off
    sent = []
    try:
        out = asyncio.run(run_book(FakeSvc(st), cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: sent.append(d["text"])),
                                   balances=lambda w: (1.0, 0.0, [])))  # fmt: skip
        assert out["kill_reason"] == "equity below floor" and sent == []
        assert "[book] kill: equity below floor" in (tmp_path / "data" / "operator" / "notes.md").read_text()
    finally:
        st.close()


def test_cli_book_run_live_is_refused_while_the_book_is_off(tmp_path):

    from snipetech import cli

    with pytest.raises(SystemExit, match="refused"):
        cli.main(["--db", str(tmp_path / "data" / "snipetech.db"), "book", "run", "--live"])


def test_an_off_book_note_does_not_swallow_the_live_books_page(tmp_path):
    """Off in the morning below the floor (a note), then /book on: the halt must still reach the owner once."""
    st, cfg = _env(tmp_path)
    sent = []
    note = Notifier("T", 7, post=lambda u, d: sent.append(d["text"]))
    try:
        asyncio.run(run_book(FakeSvc(st), cfg, NOW, notifier=note, balances=lambda w: (1.0, 0.0, [])))
        assert sent == []
        from snipetech.book.switch import book_switch

        book_switch(OperatorPaths(tmp_path / "data"), True, "test", NOW)
        asyncio.run(run_book(FakeSvc(st), cfg, NOW + 300, notifier=note, balances=lambda w: (1.0, 0.0, [])))
        assert len(sent) == 1 and "equity below floor" in sent[0]
    finally:
        st.close()


def test_book_status_says_how_old_the_last_run_is(tmp_path):
    from snipetech.book.state import last_run_line, record_run

    st, cfg = _env(tmp_path)
    try:
        record_run(st, {"actions": [], "kill_reason": "oktech unknown"}, True, NOW - 2 * 3600)
        assert "2 h ago" in last_run_line(st, now=NOW)
    finally:
        st.close()


def test_cli_book_bar_says_where_the_bar_lives(tmp_path, capsys):
    from snipetech import cli

    db = tmp_path / "data" / "snipetech.db"
    assert cli.main(["--db", str(db), "book", "bar", "0.002"]) == 0
    out = capsys.readouterr().out
    assert str(tmp_path / "data" / "operator" / "BOOK_MIN_SCORE") in out and "0.002" in out


L3, L4 = "L3" + "z" * 30, "L4" + "w" * 30


def _record(st, sid, kind, leader, name, created_at=NOW - 3600, removed_at=None):
    """Our local record of a sniper we made: what it copies lives only here (OKTech's tasks carry no config)."""
    payload = {"mode": "ctbot", "ctbotWallets": [{"address": leader}]} if kind != "dev" else {"mode": "normal"}
    st.add_oktech_sniper({"id": sid, "external_id": f"e-{sid}", "kind": kind, "source": leader, "name": name,
                          "config_hash": "h", "payload": payload, "created_at": created_at})  # fmt: skip
    if removed_at is not None:  # remove_oktech_sniper stamps the wall clock; the tests need an exact time
        st._exec("UPDATE oktech_snipers SET removed_at=? WHERE id=?", (removed_at, sid))


def test_other_copies_come_from_active_non_book_copy_snipers(tmp_path):
    """OKTech's task documents carry no config, so what a task copies comes from our own record of it. Only active
    snipers that are not the book's count; a task we did not make is unknown and ignored."""
    from snipetech.book.run import _other_copies

    st, cfg = _env(tmp_path)
    _record(st, "f1", "copy", L1, f"snipetech copy G2oZ {L1[:6]} arm:paid")
    _record(st, "f2", "copy", L2, f"snipetech copy Gfree {L2[:6]}")
    _record(st, "b1", "copy", L3, f"snipetech copy book {L3[:6]} arm:control")
    _record(st, "v1", "vcopy", L4, f"snipetech verdict copy {L4[:6]}")
    _record(st, "d1", "dev", "DEV", "snipetech dev DEVxxx")
    tasks = [{"id": "f1", "name": f"snipetech copy G2oZ {L1[:6]} arm:paid", "status": "running"},
             {"id": "f2", "name": f"snipetech copy Gfree {L2[:6]}", "status": "idle"},  # stopped: buys nothing
             {"id": "b1", "name": f"snipetech copy book {L3[:6]} arm:control", "status": "running"},  # the book's own
             {"id": "v1", "name": f"snipetech verdict copy {L4[:6]}", "status": "starting"},
             {"id": "d1", "name": "snipetech dev DEVxxx", "status": "running"},
             {"id": "x9", "name": "made in the OKTech app", "status": "running"}]  # fmt: skip
    try:
        assert _other_copies(st, tasks) == {L1, L4}
        # the live book leaves L1 to the fee-test sniper that already copies it and books L2 only
        svc = FakeSvc(st, snipers=tasks[:1])
        cfg.book.enabled = True
        asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: None),
                             balances=lambda w: (10.0, 0.0, [])))  # fmt: skip
        created = [c[1] for c in svc.calls if c[0] == "create"]
        assert created == [(f"{L2}:book:0.3:lab",)]
    finally:
        st.close()


def _coin(st, name, ts, slot, leader_slot, my_slot, leader=None, sell_slot=None):
    """One coin on the tape: the leader's buy (if any) and our wallet's buy (and sell) at the given slot offsets."""
    from tests.synth import Market, addr

    m = Market(st, addr(name), addr(f"dev-{name}"), ts, slot)
    if leader:
        m.buy(leader, 3.0, leader_slot)
    m.buy(W, 0.2, my_slot)
    if sell_slot is not None:
        m.sell(W, 1.0, sell_slot)
    m.commit()


def test_buys_by_sniper_counts_our_tape_buys_behind_its_leader_since_creation(tmp_path):
    """Each book sniper's buys come from the tape, not from fills (measure lags by minutes): our wallet's buys since
    the sniper was made (a minute of clock grace) in coins its leader bought before us, plus every buy of ours that no
    copied leader explains (its leader's buy failed or is not on the tape): counting high only replaces a sniper early,
    counting low relies on the buy that uses up OKTech's cap. A buy made just before a replacement existed, while its
    predecessor on the same leader was alive, is the predecessor's."""
    from snipetech.book.run import _buys_by_sniper

    st, _cfg = _env(tmp_path)
    t0, s0 = NOW - 3600, 400_000_000
    n1, n2, n3, n4 = (f"snipetech copy book {leader[:6]} arm:control" for leader in (L1, L2, L3, L4))
    _record(st, "k1", "copy", L1, n1, created_at=t0)
    _record(st, "p1", "copy", L2, n2, created_at=t0 - 7200, removed_at=t0 + 1225)
    _record(st, "k2", "copy", L2, n2, created_at=t0 + 1230)  # p1's replacement
    _record(st, "k4", "copy", L3, n3, created_at=t0)
    _coin(st, "c1", t0 + 600, s0, 0, 3, leader=L1, sell_slot=10)  # k1: behind its leader (the sell is no buy)
    _coin(st, "c2", t0 + 900, s0 + 10_000, 0, 25, leader=L1)  # the leader bought 25 slots earlier: still k1's
    _coin(st, "c4", t0 - 300, s0 - 10_000, 0, 2, leader=L1)  # before k1 was made
    _coin(st, "c5", t0 - 30, s0 - 5_000, 0, 2, leader=L1)  # 30 s before, no sniper of ours on L1 then: clock grace
    _coin(st, "c3", t0 + 1200, s0 + 20_000, 0, 2, leader=L2)  # p1's buy, 30 s before k2 was made
    _coin(st, "c6", t0 + 1500, s0 + 30_000, 0, 1, leader=L2)  # k2's own buy
    _coin(st, "c7", t0 + 1600, s0 + 40_000, 0, 2)  # nobody we copy bought it: counted for every book sniper alive
    # k3: no record of ours, so never counted and never retired; k4: spent; x1: not the book's
    tasks = [{"id": "k1", "name": n1, "status": "running"}, {"id": "k2", "name": n2, "status": "idle"},
             {"id": "k3", "name": n4, "status": "running"}, {"id": "k4", "name": n3, "status": "finished"},
             {"id": "x1", "name": f"snipetech copy G2oZ {L1[:6]} arm:paid", "status": "running"}]  # fmt: skip
    try:
        assert _buys_by_sniper(st, W, tasks) == {"k1": 4, "k2": 2}
    finally:
        st.close()


K1 = f"snipetech copy book {L1[:6]} arm:control"


def _made_its_buy(tmp_path, **svc_kw):
    """L1's book sniper k1 made its relied-on buy (sold since); L2 has no sniper yet."""
    st, cfg = _env(tmp_path, enabled=True)
    _record(st, "k1", "copy", L1, K1, created_at=NOW - 3600)
    _coin(st, "c1", NOW - 3000, 400_000_000, 0, 3, leader=L1, sell_slot=10)
    _fresh_tape(st)
    return st, cfg, FakeSvc(st, snipers=[{"id": "k1", "name": K1, "status": "running"}], cfg=cfg, **svc_kw)


def _fresh_tape(st):
    """Someone else's trade a few seconds ago: the tape is current."""
    from tests.synth import Market, addr

    m = Market(st, addr("heartbeat"), addr("dev-heartbeat"), int(NOW) - 5, 401_000_000)
    m.buy(addr("someone"), 0.1, 0)
    m.commit()


def test_retire_is_stop_then_delete_then_a_create_with_a_fresh_salt(tmp_path):
    """The sniper that made its buy is stopped and deleted (a stopped task reads idle, and restarting it would rely
    on a part-used cap), then replaced in the same run under a salt of this run's second (the 5-minute one would repeat
    the externalId of a sniper replaced within 5 minutes). A failed delete means no replacement this run."""
    st, cfg, svc = _made_its_buy(tmp_path / "a")
    sent = []
    try:
        out = asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: sent.append(d["text"])),
                                   balances=lambda w: (10.0, 0.0, [])))  # fmt: skip
        assert out["dry"] is False and out["actions"]["retire"] == 1
        assert [c[0] for c in svc.calls] == ["stop", "delete", "create", "create", "start", "start"]
        assert svc.calls[:2] == [("stop", "k1"), ("delete", "k1")]
        assert [c[1] for c in svc.calls if c[0] == "create"] == [(f"{L1}:book:0.3:lab",), (f"{L2}:book:0.3:lab",)]
        assert svc.salts == [f"g{int(NOW)}"] * 2
        assert any("[book] retire" in t and "k1" in t and "holds nothing" in t for t in sent)
    finally:
        st.close()
    st, cfg, svc = _made_its_buy(tmp_path / "b", fail={("delete", "k1")})
    sent = []
    try:
        asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: sent.append(d["text"])),
                             balances=lambda w: (10.0, 0.0, [])))  # fmt: skip
        assert ("delete", "k1") in svc.calls
        assert [c[1] for c in svc.calls if c[0] == "create"] == [(f"{L2}:book:0.3:lab",)]  # nothing replaces k1 yet
        assert any("k1" in t and "could not be deleted" in t and "no replacement" in t for t in sent)
    finally:
        st.close()


def test_a_retire_waits_when_a_coin_is_bought_before_it_runs(tmp_path):
    """The holdings are read again just before the retire: a coin bought since the plan keeps the sniper running."""
    st, cfg, svc = _made_its_buy(tmp_path, held_later=[{"mint": "NEW", "amount": 1.0, "value_sol": 0.2}])
    quiet = Notifier("T", 7, post=lambda u, d: None)
    try:
        asyncio.run(run_book(svc, cfg, NOW, notifier=quiet, balances=lambda w: (10.0, 0.0, [])))
        assert not any(c[1] == "k1" for c in svc.calls if c[0] in ("stop", "delete"))
        assert [c[1] for c in svc.calls if c[0] == "create"] == [(f"{L2}:book:0.3:lab",)]
        cfg.book.enabled = False  # off, with k1 already stopped: no kill, a dry plan that only writes what it would do
        dry = FakeSvc(st, snipers=[{"id": "k1", "name": K1, "status": "idle"}])
        asyncio.run(run_book(dry, cfg, NOW + 60, balances=lambda w: (10.0, 0.0, [])))
        assert dry.calls == []
        assert "[book dry] would retire" in (tmp_path / "data" / "operator" / "notes.md").read_text()
    finally:
        st.close()


def test_a_coin_the_owner_ignores_is_not_a_holding_for_the_book(tmp_path):
    """An airdropped token no sniper of ours bought sits in the wallet unpriced. Held, it makes equity unknown and keeps
    every book sniper, so none is ever retired. Once the owner lists it in [operator] ignore_mints, every holdings
    read (the plan's, and the retire's before and after the stop) leaves it out and the spent sniper is retired."""
    spam = {"mint": "Spam" + "z" * 40, "amount": 1000.0, "value_sol": None, "priced": False}
    quiet = Notifier("T", 7, post=lambda u, d: None)
    st, cfg, svc = _made_its_buy(tmp_path / "a", held=[spam])
    try:
        asyncio.run(run_book(svc, cfg, NOW, notifier=quiet, balances=lambda w: (10.0, 0.0, [])))
        assert not any(c[0] in ("stop", "delete") for c in svc.calls)  # the coin counts as held: k1 is kept
    finally:
        st.close()
    st, cfg, svc = _made_its_buy(tmp_path / "b", held=[spam])
    cfg.operator.ignore_mints = [spam["mint"]]
    try:
        out = asyncio.run(run_book(svc, cfg, NOW, notifier=quiet, balances=lambda w: (10.0, 0.0, [])))
        assert out["actions"]["retire"] == 1 and svc.calls[:2] == [("stop", "k1"), ("delete", "k1")]
        assert svc._reads == 3  # the plan's read and the retire's reads before and after the stop, none sees the coin
    finally:
        st.close()


def test_create_sends_the_wallets_own_floor(tmp_path, monkeypatch):
    """The sniper copies only the leader's buys of at least its verdict's min_leader_sol, never below [book]
    min_copy_sol; a copy plan without a floor keeps the book's 0.3. The Telegram line says which buys are copied."""
    st, cfg = _env(tmp_path, enabled=True)
    plans = {L1: {"min_leader_sol": 0.6}, L2: {"exit_name": "lab"}}
    stored = st.latest_verdicts

    def with_plans(status=None):
        return [dict(v, copy_plan=plans.get(v["wallet"])) for v in stored(status)]

    monkeypatch.setattr(st, "latest_verdicts", with_plans)
    svc, sent = FakeSvc(st), []
    try:
        asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: sent.append(d["text"])),
                             balances=lambda w: (10.0, 0.0, [])))  # fmt: skip
        assert [c[1] for c in svc.calls if c[0] == "create"] == [(f"{L1}:book:0.6:lab",), (f"{L2}:book:0.3:lab",)]
        assert any("[book] create" in t and "0.6 SOL or more" in t for t in sent)
        plans[L1] = {"min_leader_sol": 0.1}  # below the book's own minimum: the minimum holds
        svc2, quiet = FakeSvc(st), Notifier("T", 7, post=lambda u, d: None)
        asyncio.run(run_book(svc2, cfg, NOW + 1, notifier=quiet, balances=lambda w: (10.0, 0.0, [])))
        assert next(c[1] for c in svc2.calls if c[0] == "create") == (f"{L1}:book:0.3:lab",)
    finally:
        st.close()


def test_the_create_line_names_the_exit_and_only_per_wallet_mode_sends_a_wallets_own(tmp_path, monkeypatch):
    """[book] exit_mode fixed (the default): every new sniper gets lab by name, the very call the book always made, and
    the Telegram line says so. per_wallet: a wallet whose verdict kept its own exit, of a family the owner verified,
    gets it as exit_params; the line names it with the numbers that chose it. If the copy exit snipers send is no
    longer the one the lab scored, the full config's last check sends lab and says why."""
    from snipetech.analysis.lab import menu_exits

    st, cfg = _env(tmp_path, enabled=True)
    ride = {"min_leader_sol": 0.6, "lab_version": 2, "exit_name": "ride", "exit_params": menu_exits(cfg)["ride"].to_dict(),
            "exit_source": "wallet", "exit_menu": "copy-menu-v1", "exit_candidate": "ride", "exit_test_n": 10,
            "exit_gain_sol": 0.012, "exit_gain_lower": 0.004}  # fmt: skip
    plans = {L1: ride, L2: {"min_leader_sol": 0.3, "exit_name": "lab", "exit_source": "lab"}}
    stored = st.latest_verdicts

    def with_plans(status=None):
        return [dict(v, copy_plan=plans.get(v["wallet"])) for v in stored(status)]

    monkeypatch.setattr(st, "latest_verdicts", with_plans)

    def run(t):
        svc, sent = FakeSvc(st), []
        asyncio.run(run_book(svc, cfg, t, notifier=Notifier("T", 7, post=lambda u, d: sent.append(d["text"])),
                             balances=lambda w: (10.0, 0.0, [])))  # fmt: skip
        return svc, [t for t in sent if "[book] create" in t]

    try:
        svc, lines = run(NOW)  # fixed: lab for both, as before
        assert [c[1] for c in svc.calls if c[0] == "create"] == [(f"{L1}:book:0.6:lab",), (f"{L2}:book:0.3:lab",)]
        assert svc.exits == [("lab", {}), ("lab", {})] and len(lines) == 2 and all("exit lab" in t for t in lines)
        cfg.book.exit_mode = "per_wallet"
        svc, lines = run(NOW + 1)  # ride is not verified yet: lab, and the line says why
        assert svc.exits == [("lab", {}), ("lab", {})]
        assert any("exit lab" in t and "ride has not been seen working live yet" in t for t in lines)
        cfg.book.verified_exits = ["lab", "hold60", "ride"]
        svc, lines = run(NOW + 2)
        assert [c[1] for c in svc.calls if c[0] == "create"] == [(f"{L1}:book:0.6:ride",), (f"{L2}:book:0.3:lab",)]
        assert svc.exits == [("ride", {"exit_params": ride["exit_params"]}), ("lab", {})]
        assert any(f"[book] create {L1[:6]}" in t and "exit ride" in t and "+0.012 SOL a trade" in t for t in lines)
        cfg.oktech.copy_exit_threshold_percent = 20.0  # snipers would now sell on a 20 % sale: not what was scored
        svc, lines = run(NOW + 3)
        assert svc.exits == [("lab", {}), ("lab", {})]
        assert any("exit lab" in t and "copy exit at 50%" in t for t in lines)
    finally:
        st.close()


def test_a_verdict_from_the_old_lab_waits_for_the_fixed_lab(tmp_path):
    """A qualified verdict written before the lab simulated the live sniper (no copy plan) is not copied: that lab
    rated 2YDn at +0.0146 a trade and it lost 5 of 5 live. The run says how many wait for a re-qualify."""
    st, cfg = _env(tmp_path)
    st.upsert_candidate("L3" + "z" * 30, "tape", {}, NOW - 3600)
    st.put_verdict({"wallet": "L3" + "z" * 30, "computed_at": NOW - 3600, "status": "qualified", "score": 0.05,
                    "next_review": NOW + 86400, "n_tape": 30})  # fmt: skip
    svc = FakeSvc(st, snipers=[])
    try:
        out = asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: None),
                                   balances=lambda w: (10.0, 0.0, [])))  # fmt: skip
        assert out["ranked"] == 2  # L1 and L2; the old-lab wallet scores best and is still left out
        assert st.coverage("book:last_run")["stale"] == 1
        from snipetech.book.state import last_run_line

        assert "1 qualified by the old lab" in last_run_line(st, NOW)
    finally:
        st.close()


def test_the_book_watches_for_unsold_coins_unless_the_minute_pass_just_did(tmp_path, monkeypatch):
    """The unmanaged-coin watch runs at the end of every book run (dry, live, or OKTech not answering) unless the
    one-minute pass watched in the last 3 minutes; a failing watch never breaks the book."""
    import snipetech.book.run as R

    st, cfg = _env(tmp_path)
    calls = []
    monkeypatch.setattr(
        R,
        "watch_pass",
        lambda cfg, store, notifier, wallet, holdings, tasks, now, notes=None: calls.append((wallet, tasks)) or [],
    )
    monkeypatch.setattr(R, "watched_within", lambda paths, now, secs=180: False)
    try:
        asyncio.run(run_book(FakeSvc(st, snipers=[]), cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: None),
                             balances=lambda w: (10.0, 0.0, [])))  # fmt: skip
        assert calls == [(W, [])]

        class Down(FakeSvc):
            async def oktech_status(self):
                raise RuntimeError("OKTech down")

        asyncio.run(run_book(Down(st), cfg, NOW + 60, balances=lambda w: (10.0, 0.0, [])))
        assert calls[-1] == (W, None)  # OKTech's tasks unknown: the watch still judges the tape
        monkeypatch.setattr(R, "watched_within", lambda paths, now, secs=180: True)
        asyncio.run(run_book(FakeSvc(st, snipers=[]), cfg, NOW + 120, balances=lambda w: (10.0, 0.0, [])))
        assert len(calls) == 2
        monkeypatch.setattr(R, "watched_within", lambda paths, now, secs=180: False)
        monkeypatch.setattr(R, "watch_pass", lambda *a, **k: 1 / 0)
        out = asyncio.run(run_book(FakeSvc(st, snipers=[]), cfg, NOW + 180, balances=lambda w: (10.0, 0.0, [])))
        assert out["dry"] is True and "watch failed" in (tmp_path / "data" / "operator" / "notes.md").read_text()
    finally:
        st.close()


def test_the_day_stop_counts_the_failed_twin_sells(tmp_path):
    """A sell's failed duplicate sends cost real SOL (about one per sell, 6 Nov): the day's realised result counts them."""
    st, _ = _env(tmp_path)
    try:
        st.put_fill(
            {"sig": "b", "ts": NOW - 60, "slot": 1, "wallet": W, "mint": "M", "side": "buy", "sol": 0.2, "tokens": 1.0}
        )
        st.put_fill({"sig": "s", "ts": NOW - 30, "slot": 2, "wallet": W, "mint": "M", "side": "sell", "sol": 0.19, "tokens": 1.0,
                     "pnl_sol": -0.013, "twin_fee_sol": 0.002005})  # fmt: skip
        assert day_accounting(st, W, NOW)["realised_sol"] == round(-0.013 - 0.002005, 6)
    finally:
        st.close()


def test_the_day_stop_counts_the_duplicates_of_a_sell_measure_could_not_pair(tmp_path):
    """Review of 8 Nov: a landed sell whose buy the tape missed has no pnl_sol (its price is unknown), but its failed
    duplicate sends were paid for: the day's realised result charges them, once."""
    st, _ = _env(tmp_path)
    try:
        st.put_fill({"sig": "s", "ts": NOW - 30, "slot": 2, "wallet": W, "mint": "M", "side": "sell", "sol": 0.19, "tokens": 1.0,
                     "pnl_sol": None, "twin_fee_sol": 0.00401})  # fmt: skip
        assert day_accounting(st, W, NOW)["realised_sol"] == -0.00401
    finally:
        st.close()


def test_tape_holding_sees_a_fresh_unsold_buy(tmp_path):
    """The wallet read lags our newest buy by seconds; the tape has it first. A buy of ours in the last 10 minutes
    that the tape has not seen sold, or any buy of ours in the last minute, counts as holding."""
    from snipetech.book.run import _tape_holding

    st, _ = _env(tmp_path / "a")
    try:
        assert _tape_holding(st, W, NOW) is False
        _coin(st, "old", NOW - 1500, 400_000_000, 0, 1)  # unsold 25 min ago: the wallet read sees it by now
        assert _tape_holding(st, W, NOW) is False
        _coin(st, "sold", NOW - 300, 400_100_000, 0, 1, sell_slot=20)
        assert _tape_holding(st, W, NOW) is False
        _coin(st, "fresh", NOW - 30, 400_200_000, 0, 1)  # 30 s ago, not sold yet
        assert _tape_holding(st, W, NOW) is True
    finally:
        st.close()
    st, _ = _env(tmp_path / "b")
    try:
        _coin(st, "quick", NOW - 40, 400_300_000, 0, 1, sell_slot=10)  # bought and sold within the last minute
        assert _tape_holding(st, W, NOW) is True
    finally:
        st.close()


def test_a_retire_is_undone_when_a_coin_appears_while_it_stops(tmp_path):
    """The holdings are read once more after the stop: a coin bought while the stop was on its way (OKTech can take a
    minute when it rate-limits) gets its sniper started again; nothing is deleted and nothing replaces it this run."""

    class LateCoin(FakeSvc):
        async def open_positions(self, address, ignore=()):
            self._reads += 1
            return [{"mint": "NEW", "amount": 1.0, "value_sol": 0.2}] if self._reads >= 3 else []

    st, cfg, _ = _made_its_buy(tmp_path)
    svc = LateCoin(st, snipers=[{"id": "k1", "name": K1, "status": "running"}], cfg=cfg)
    sent = []
    try:
        asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: sent.append(d["text"])),
                             balances=lambda w: (10.0, 0.0, [])))  # fmt: skip
        assert ("stop", "k1") in svc.calls and ("start", "k1") in svc.calls and ("delete", "k1") not in svc.calls
        assert [c[1] for c in svc.calls if c[0] == "create"] == [(f"{L2}:book:0.3:lab",)]
        assert any("k1" in t and "started again" in t for t in sent)
    finally:
        st.close()


def test_the_wallet_is_read_at_confirmed():
    """The holdings read is never a whole finality window behind our own tape: confirmed, not the node's finalized."""
    from snipetech.service import Service

    calls = []

    class Rpc:
        async def call(self, method, params):
            calls.append((method, params))
            return {"value": []}

    class Fake:
        rpc = Rpc()

    asyncio.run(Service.holdings(Fake(), W))
    reads = [p for m, p in calls if m == "getTokenAccountsByOwner"]
    assert reads and all(p[-1].get("commitment") == "confirmed" for p in reads)


def test_no_new_sniper_while_the_tape_is_behind(tmp_path):
    """Each sniper's buys are counted on the tape: while it is more than two minutes behind, the book creates and
    starts nothing (stops still happen) and says why once a day."""
    st, cfg = _env(tmp_path, enabled=True)
    _coin(st, "c", NOW - 600, 400_000_000, 0, 1, sell_slot=5)  # the newest trade is 10 minutes old
    svc, sent = FakeSvc(st), []
    try:
        asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: sent.append(d["text"])),
                             balances=lambda w: (10.0, 0.0, [])))  # fmt: skip
        assert not [c for c in svc.calls if c[0] in ("create", "start")]
        notes = (tmp_path / "data" / "operator" / "notes.md").read_text()
        assert "tape is" in notes and "behind" in notes
    finally:
        st.close()


def test_two_book_runs_never_overlap(tmp_path):
    """The 5-minute timer and a run started by hand share one lock: the second skips instead of making a second
    sniper for the same leader."""
    from snipetech.book.run import book_lock

    st, cfg = _env(tmp_path, enabled=True)
    svc = FakeSvc(st)
    try:
        with book_lock(tmp_path / "data"):
            out = asyncio.run(run_book(svc, cfg, NOW, balances=lambda w: (10.0, 0.0, [])))
        assert out.get("skipped") and svc.calls == []
    finally:
        st.close()


def test_a_retire_that_cannot_delete_pages_once_a_day(tmp_path):
    st, cfg, svc = _made_its_buy(tmp_path, fail={("delete", "k1")})
    sent = []
    note = Notifier("T", 7, post=lambda u, d: sent.append(d["text"]))
    try:
        for i in range(3):
            asyncio.run(run_book(FakeSvc(st, snipers=[{"id": "k1", "name": K1, "status": "running"}],
                                         fail={("delete", "k1")}, cfg=cfg), cfg, NOW + i * 300, notifier=note,
                                 balances=lambda w: (10.0, 0.0, [])))  # fmt: skip
        assert sum("could not be deleted" in t for t in sent) == 1
    finally:
        st.close()


def test_a_live_pause_is_remembered_across_runs(tmp_path):
    """The runner keeps each live pause (coverage book:paused) so the wallet stays out after its losing trips leave the
    measure window."""
    st, cfg = _env(tmp_path, enabled=True)
    st.put_wallet_live({"wallet": L1, "n": 5, "mean_sol": -0.058, "lower_sol": -0.075, "last_fill": NOW - 60,
                        "status": "live", "updated_at": NOW})  # fmt: skip
    _fresh_tape(st)
    quiet = Notifier("T", 7, post=lambda u, d: None)
    try:
        asyncio.run(run_book(FakeSvc(st), cfg, NOW, notifier=quiet, balances=lambda w: (10.0, 0.0, [])))
        assert L1 in st.coverage("book:paused")
        st._exec("DELETE FROM wallet_live WHERE wallet=?", (L1,))  # the losing trips left the window
        svc = FakeSvc(st)
        asyncio.run(run_book(svc, cfg, NOW + 600, notifier=quiet, balances=lambda w: (10.0, 0.0, [])))
        assert not any(c[0] == "create" and c[1][0].startswith(L1) for c in svc.calls)
    finally:
        st.close()


THEN = int(NOW) - 8 * 86400  # when an earlier pause began


@pytest.mark.parametrize(
    "source, old, want",
    [
        ("copylist", {"lab_version": 2}, ("copylist", int(NOW))),  # verdict mode's record (no source): replaced
        ("verdicts", {"lab_version": 20261105, "source": "copylist"}, ("verdicts", int(NOW))),  # the list's: replaced
        ("verdicts", {"lab_version": 2}, (None, THEN)),  # the same source's: kept, with the time its pause began
    ],
)
def test_a_live_pause_replaces_the_other_book_sources_pause_record(tmp_path, source, old, want):
    """A pause record counts only in the book source that wrote it (a lab version and a list's day never compare), so a
    live pause in one source replaces the other source's record for the wallet, and names its own source. A record of
    the same source is kept as it was."""
    from datetime import date

    from snipetech.copylist import store as copylist_store

    st, cfg = _env(tmp_path, enabled=True, source=source)
    st.set_coverage("book:paused", {L1: {"reason": "live paused", "ts": THEN} | old})
    days = ["2026-10-30", "2026-10-31", *(f"2026-11-0{d}" for d in range(1, 6))]  # the seven days before the list's
    listing = {"day": "2026-11-06", "rule": {"name": "7d10", "window": 7, "nmin": 20, "mmin": 0.1},
               "window_days": {"found": days, "missing": [], "partial": []},
               "listed": [{"wallet": L1, "copies": 30, "mean": 0.2, "trader": "T1"}]}  # fmt: skip
    copylist_store.write_json(copylist_store.root(cfg), "list", date(2026, 11, 6), listing)  # today's list holds L1
    st.put_wallet_live({"wallet": L1, "n": 5, "mean_sol": -0.058, "lower_sol": -0.075, "last_fill": NOW - 60,
                        "status": "live", "updated_at": NOW})  # fmt: skip
    _fresh_tape(st)
    quiet = Notifier("T", 7, post=lambda u, d: None)
    try:
        asyncio.run(run_book(FakeSvc(st), cfg, NOW, notifier=quiet, balances=lambda w: (10.0, 0.0, [])))
        rec = st.coverage("book:paused")[L1]
        assert (rec.get("source"), rec["ts"]) == want
    finally:
        st.close()


# -- the owner's wallet-wide guard (operator/risk_guard.py) -------------------------------------------------------


def test_under_the_wallet_wide_floor_the_book_starts_nothing_and_stops_its_idle_snipers(tmp_path):
    """The owner's yes (7 Nov 09:15): no new live trade once the wallet is under 10 SOL. The book's own floor is 3 SOL;
    at 9 SOL the guard holds: no create, no start, and its snipers that hold nothing are stopped. The owner hears it
    once, in the guard's own line, not again every run."""
    st, cfg = _env(tmp_path, enabled=True)
    _fresh_tape(st)
    svc = FakeSvc(st, snipers=[{"id": "k1", "name": f"snipetech copy book {L1[:6]} arm:control", "status": "running"},
                               {"id": "k2", "name": f"snipetech copy book {L2[:6]} arm:control", "status": "idle"}])  # fmt: skip
    sent = []
    note = Notifier("T", 7, post=lambda u, d: sent.append(d["text"]))
    try:
        out = asyncio.run(run_book(svc, cfg, NOW, notifier=note, balances=lambda w: (9.0, 0.0, [])))
        assert out["kill_reason"] == "wallet-wide guard" and svc.calls == [("stop", "k1")]
        (told,) = [t for t in sent if "wallet-wide guard tripped" in t]
        assert "9.00 SOL" in told and "10 SOL floor" in told
        assert not any("[book] kill" in t for t in sent)  # the guard's line says it; the stop has its own line
        sent.clear()
        svc2 = FakeSvc(
            st, snipers=[{"id": "k1", "name": f"snipetech copy book {L1[:6]} arm:control", "status": "idle"}]
        )
        asyncio.run(run_book(svc2, cfg, NOW + 300, notifier=note, balances=lambda w: (9.0, 0.0, [])))
        assert svc2.calls == [] and sent == []  # nothing started, nothing said again
    finally:
        st.close()


def test_the_wallet_wide_guard_never_stops_a_book_sniper_holding_a_coin(tmp_path):
    st, cfg = _env(tmp_path, enabled=True)
    _fresh_tape(st)
    svc = FakeSvc(st, snipers=[{"id": "k1", "name": f"snipetech copy book {L1[:6]} arm:control", "status": "running"}],
                  held=[{"mint": "M", "amount": 3.0, "value_sol": 0.1, "priced": True}])  # fmt: skip
    sent = []
    try:
        out = asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: sent.append(d["text"])),
                                   balances=lambda w: (8.0, 0.0, [{"mint": "M"}])))  # fmt: skip
        assert out["kill_reason"] == "wallet-wide guard" and svc.calls == []
        assert any("kept running while the wallet holds a coin" in t for t in sent)  # each can still buy: said
    finally:
        st.close()


def test_a_coin_marked_down_trips_the_guard_before_the_books_own_day_stop(tmp_path):
    """The book's own day stop counts closed trips only; the guard also counts the coins still held at the tape's
    price: closed -0.9 and a coin bought for 0.2 now worth 0.05 is a day 1.05 SOL down."""
    st, cfg = _env(tmp_path, enabled=True)
    _fresh_tape(st)
    st.put_fill({"sig": "S1", "ts": NOW - 1800, "wallet": W, "mint": "Old", "side": "sell", "sol": 0.1,
                 "tokens": 1000.0, "pnl_sol": -0.9})  # fmt: skip
    st.put_fill({"sig": "B2", "ts": NOW - 300, "wallet": W, "mint": "M", "side": "buy", "sol": 0.2,
                 "tokens": 1000.0, "priority_lamports": 0, "tip_lamports": 0})  # fmt: skip
    svc = FakeSvc(st, held=[{"mint": "M", "amount": 1.0, "raw": 1000, "value_sol": 0.05, "priced": True}])
    try:
        out = asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: None),
                                   balances=lambda w: (12.0, 0.0, [{"mint": "M"}])))  # fmt: skip
        assert out["kill_reason"] == "wallet-wide guard" and not any(c[0] in ("create", "start") for c in svc.calls)
    finally:
        st.close()


def test_a_guard_that_cannot_tell_starts_nothing_in_the_book_either(tmp_path):
    """The wallet's coins could not be read: the guard cannot tell the day's result, and cannot tell is never clear.
    The book creates and starts nothing that run (its own floor alone would have let it, on the SOL balance)."""

    class Blind(FakeSvc):
        async def open_positions(self, address, ignore=()):
            raise RuntimeError("rpc down")

    st, cfg = _env(tmp_path, enabled=True)
    _fresh_tape(st)
    svc = Blind(st)
    try:
        out = asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: None),
                                   balances=lambda w: (12.0, 0.0, [])))  # fmt: skip
        assert out["kill_reason"] == "wallet-wide guard" and not any(c[0] in ("create", "start") for c in svc.calls)
    finally:
        st.close()


def test_a_guard_that_cannot_tell_says_why_the_book_halts(tmp_path):
    """The measure stage has not run for an hour and the wallet traded since: the guard cannot tell the day, and cannot
    tell is never clear, so the live book halts. Its trip line is only for a stop that holds, so the book's own kill
    line says why, once a day."""
    st, cfg = _env(tmp_path, enabled=True)
    st.set_coverage("measure:last_ts", {"ts": int(NOW) - 3600})
    _coin(st, "c1", NOW - 1200, 400_000_000, 0, 3, sell_slot=10)  # a round trip of ours since, not in the fills
    _fresh_tape(st)
    sent: list[str] = []
    svc = FakeSvc(st)
    try:
        out = asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: sent.append(d["text"])),
                                   balances=lambda w: (12.0, 0.0, [])))  # fmt: skip
        assert out["kill_reason"] == "wallet-wide guard" and not any(c[0] in ("create", "start") for c in svc.calls)
        (line,) = [t for t in sent if "[book] kill" in t]
        assert "measure stage" in line and "cannot tell" in line
        asyncio.run(run_book(FakeSvc(st), cfg, NOW + 300, notifier=Notifier("T", 7, post=lambda u, d: sent.append(d["text"])),
                             balances=lambda w: (12.0, 0.0, [])))  # fmt: skip
        assert len([t for t in sent if "[book] kill" in t]) == 1
    finally:
        st.close()


def test_the_books_stops_are_the_owners_risk_values_value_by_value(tmp_path):
    """The owner's word in operator/RISK (a value, or off) is the book's floor and day stop; with none, the config's
    pinned [book] values. The daily cap follows the day stop. A broken file is no word of the owner's."""
    from snipetech.book.switch import book_stops
    from snipetech.operator.risk_guard import risk_file, set_risk

    st, cfg = _env(tmp_path)
    paths = OperatorPaths(tmp_path / "data")
    try:

        def now_():
            s = book_stops(cfg, paths)
            return (s.floor_sol, s.day_stop_sol, s.daily_risk_sol, s.floor_from, s.day_from)

        assert now_() == (3.0, 1.0, 2.0, "config", "config")
        set_risk(paths, {"floor_sol": 0.0, "day_stop_sol": 5.0}, "telegram", NOW)  # the owner's values, 7 Nov 12:55
        assert now_() == (0.0, 5.0, 2.0, "owner", "owner")  # a day stop that is a number lifts no cap
        set_risk(paths, {"floor_sol": "off"}, "telegram", NOW + 60)
        assert now_() == (None, 5.0, 2.0, "owner", "owner")
        risk_file(paths).unlink()
        set_risk(paths, {"day_stop_sol": "off"}, "telegram", NOW + 120)
        assert now_() == (3.0, None, None, "config", "owner")
        risk_file(paths).write_text("{broken")
        assert now_() == (3.0, 1.0, 2.0, "config", "config")
    finally:
        st.close()


def test_with_the_owners_guard_off_the_book_trades_below_its_pinned_floor_and_day_stop(tmp_path):
    """7 Nov ~12:10 UTC the owner: "Just make it so live trading never stops". A 2 SOL wallet (under the pinned 3 SOL
    floor), a day 1.2 SOL down (past the pinned 1 SOL day stop) and 2.4 SOL bought today (past the pinned 2 SOL daily
    cap): the pinned values halt the book; the owner's /risk floor off and /risk stop 1.5 (then off) are what it obeys.
    The cap lifts with the day stop's off only: under the owner's 1.5 SOL day stop the 2.4 SOL bought still halts it."""
    from snipetech.operator.risk_guard import set_risk

    st, cfg = _env(tmp_path, enabled=True)
    _fresh_tape(st)
    paths = OperatorPaths(tmp_path / "data")
    st.put_fill({"sig": "S1", "ts": NOW - 1800, "wallet": W, "mint": "Old", "side": "sell", "sol": 0.1,
                 "tokens": 1000.0, "pnl_sol": -1.2})  # fmt: skip
    for k in range(12):  # what the book bought today: 2.4 SOL
        st.put_fill({"sig": f"B{k}", "ts": NOW - 3000 + k, "wallet": W, "side": "buy", "sol": 0.2})

    def run():
        svc = FakeSvc(st)
        out = asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: None),
                                   balances=lambda w: (2.0, 0.0, [])))  # fmt: skip
        return out["kill_reason"], [c[0] for c in svc.calls].count("create")

    try:
        assert run() == ("equity below floor", 0)
        set_risk(paths, {"floor_sol": "off"}, "telegram", NOW)
        assert run() == ("day stop", 0)  # the pinned day stop: the owner set none
        set_risk(paths, {"day_stop_sol": 1.5}, "telegram", NOW)
        assert run() == ("daily risk used", 0)  # 1.2 down of the owner's 1.5, and the pinned 2 SOL cap still on
        set_risk(paths, {"day_stop_sol": "off"}, "telegram", NOW)
        assert run() == (None, 2)
    finally:
        st.close()


def test_the_books_daily_cap_lifts_only_with_the_owners_day_stop_off(tmp_path):
    """The daily cap of SOL bought ([book] daily_risk_sol, 2 SOL: ten 0.2 SOL buys) halts the book for the day, so it
    follows the day stop, and only the owner's off lifts it (review of 7 Nov: any number lifted it). The owner set the 5
    SOL day stop at 12:55 for the guard, before the book followed /risk, and a tighter /risk stop 0.5 is no word to buy
    more: while the day stop is a number the pinned cap stays. /risk stop off lifts both."""
    from snipetech.book.switch import book_stops
    from snipetech.operator.risk_guard import set_risk

    st, cfg = _env(tmp_path, enabled=True)
    _fresh_tape(st)
    paths = OperatorPaths(tmp_path / "data")
    for k in range(12):  # 2.4 SOL bought today, the automatic test's buys from the same wallet among them
        st.put_fill({"sig": f"B{k}", "ts": NOW - 3000 + k, "wallet": W, "side": "buy", "sol": 0.2})

    def run():
        svc = FakeSvc(st)
        out = asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: None),
                                   balances=lambda w: (12.0, 0.0, [])))  # fmt: skip
        return out["kill_reason"], [c[0] for c in svc.calls].count("create")

    try:
        for day in (5.0, 0.5):
            set_risk(paths, {"floor_sol": 0.0, "day_stop_sol": day}, "telegram", NOW)
            assert book_stops(cfg, paths).daily_risk_sol == 2.0, day
            assert run() == ("daily risk used", 0), day
        set_risk(paths, {"day_stop_sol": "off"}, "telegram", NOW)
        assert book_stops(cfg, paths).daily_risk_sol is None
        assert run() == (None, 2)
    finally:
        st.close()


def test_the_book_says_which_stops_apply(tmp_path):
    from snipetech.book.switch import book_line
    from snipetech.operator.risk_guard import set_risk

    _st, cfg = _env(tmp_path)
    _st.close()
    paths = OperatorPaths(tmp_path / "data")
    line = book_line(cfg, paths)
    assert "at most 2 SOL a day at risk" in line and "below 3 SOL equity" in line and "1 SOL day loss" in line
    set_risk(paths, {"floor_sol": 0.0, "day_stop_sol": 5.0}, "telegram", NOW)
    line = book_line(cfg, paths)
    assert "below 0 SOL equity (your /risk floor)" in line and "5 SOL day loss (your /risk day stop)" in line
    assert "at most 2 SOL a day at risk" in line  # the cap lifts with the day stop's off only
    set_risk(paths, {"floor_sol": "off", "day_stop_sol": "off"}, "telegram", NOW)
    line = book_line(cfg, paths)
    assert "no equity floor" in line and "no day stop" in line and "3 SOL equity" not in line
    assert "wallet-wide guard holds (/risk)" in line and "up to 3 more buys" in line


def test_the_owners_risk_values_are_the_ones_the_book_obeys(tmp_path):
    """/risk floor 8: at 9 SOL the guard is clear and the book trades as before."""
    from snipetech.operator.risk_guard import set_risk

    st, cfg = _env(tmp_path, enabled=True)
    _fresh_tape(st)
    set_risk(OperatorPaths(tmp_path / "data"), {"floor_sol": 8.0}, "telegram", NOW)
    svc = FakeSvc(st)
    try:
        out = asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: None),
                                   balances=lambda w: (9.0, 0.0, [])))  # fmt: skip
        assert out["kill_reason"] is None and [c[0] for c in svc.calls].count("create") == 2
    finally:
        st.close()


def test_each_book_run_records_the_wallets_its_own_snipers_still_buy_for(tmp_path):
    """Review of 7 Nov: the qualify stage keeps a wallet the book copied before the 7 Nov rules only while the book
    copies it now. A book stop never deletes the sniper's local row (only a retire does), a stopped OKTech task reads
    idle (docs/oktech-audit-2026-11-06.md), and the snipers the owner makes by hand are not the book's. So every run,
    whatever it then does (here the book is off and the run only previews), records the wallets of its own snipers that
    OKTech reports running or starting, by the six characters their names carry, with when it read them. A run that
    cannot read OKTech records nothing, and a reading over an hour old says nothing about now."""
    from snipetech.book.state import copying_now

    st, cfg = _env(tmp_path)
    snipers = [{"id": "a", "name": "snipetech copy book RUNNIN arm:control", "status": "running"},
               {"id": "b", "name": "snipetech copy book STARTS arm:alt", "status": "starting"},
               {"id": "c", "name": "snipetech copy book STOPPD arm:control", "status": "idle"},  # a stopped task
               {"id": "d", "name": "snipetech copy book FINISH arm:control", "status": "finished"},
               {"id": "e", "name": "snipetech copy book STOPNG arm:control", "status": "stopping"},
               {"id": "f", "name": "snipetech vcopy HANDWA test", "status": "running"}]  # fmt: skip  # the owner's
    try:
        assert copying_now(st, NOW) is None  # the book has not read OKTech yet
        asyncio.run(run_book(FakeSvc(st, snipers=snipers), cfg, NOW, dry=True, balances=lambda w: (10.0, 0.0, [])))
        assert copying_now(st, NOW + 60) == {"RUNNIN", "STARTS"}

        class Down(FakeSvc):
            async def oktech_status(self):
                raise RuntimeError("OKTech down")

        asyncio.run(run_book(Down(st), cfg, NOW + 1800, dry=True, balances=lambda w: (10.0, 0.0, [])))
        assert copying_now(st, NOW + 1800) == {"RUNNIN", "STARTS"}  # the last reading stands
        assert copying_now(st, NOW + 3601) is None
    finally:
        st.close()


def test_an_unpriced_coin_no_buy_of_ours_explains_counts_as_zero_and_the_book_keeps_trading(tmp_path):
    """8 Nov 17:30-20:40: a coin the owner bought by hand in Axiom (2u2x...BAGS, not a pump.fun coin, so never on the
    tape) and then a 1,000-token dust airdrop (8uUQ) sat unpriced in the wallet, and the book halted for three hours on
    "equity unknown". A coin no buy of ours explains (no buy by the wallet on the tape, no buy fill) is no position of
    the book's: it counts as worth 0 SOL, which only ever lowers equity, so the floor can still trip and never wrongly
    holds. A coin our own buy explains stays unknown while it is unpriced."""
    from snipetech.operator.risk_guard import set_risk

    st, cfg = _env(tmp_path)
    set_risk(OperatorPaths(tmp_path / "data"), {"floor_sol": 0.0}, "test", NOW)  # the server's /risk floor on 8 Nov
    quiet = Notifier("T", 7, post=lambda u, d: None)
    try:
        stray = FakeSvc(st, held=[{"mint": "Stray" + "s" * 39, "amount": 1000.0, "value_sol": None, "priced": False}])
        out = asyncio.run(run_book(stray, cfg, NOW, notifier=quiet, balances=lambda w: (1.0, 0.22, [])))
        assert out["kill_reason"] is None
        _coin(st, "ours", NOW - 600, 400_000_000, 0, 1)  # a buy of ours on the tape: the book's own position
        from tests.synth import addr

        ours = FakeSvc(st, held=[{"mint": addr("ours"), "amount": 5.0, "value_sol": None, "priced": False}])
        out2 = asyncio.run(run_book(ours, cfg, NOW, notifier=quiet, balances=lambda w: (1.0, 0.22, [])))
        assert out2["kill_reason"] == "equity unknown"
    finally:
        st.close()


def test_the_book_sends_the_owners_market_cap_cap_for_a_wallet(tmp_path):
    """`snipetech book mcap <wallet> <SOL>` (operator/BOOK_MCAP.json): the book's copy sniper on that wallet copies only
    its buys below that market cap (OKTech maxMcapUsd, from SOL at the tape's SOL price); other wallets get none."""
    from snipetech.book.switch import book_mcap, book_mcaps

    st, cfg = _env(tmp_path, enabled=True)
    paths = OperatorPaths(tmp_path / "data")
    assert book_mcap(paths, L1, 60.0, "test", NOW) == {L1: 60.0}
    assert book_mcaps(paths) == {L1: 60.0}
    with pytest.raises(ValueError):
        book_mcap(paths, L2, -1.0, "test", NOW)
    svc = FakeSvc(st)
    try:
        asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: None),
                             balances=lambda w: (10.0, 0.0, [])))  # fmt: skip
        sent = {c[1][0].split(":")[0]: kw.get("max_mcap_sol") for c, (_, kw) in zip(
            [c for c in svc.calls if c[0] == "create"], svc.exits)}  # fmt: skip
        assert sent == {L1: 60.0, L2: None}
        assert book_mcap(paths, L1, None, "test", NOW) == {}
    finally:
        st.close()


def test_cli_book_mcap_sets_shows_and_clears_a_wallets_cap(tmp_path, capsys):
    from snipetech import cli
    from snipetech.book.switch import book_mcaps

    db = str(tmp_path / "data" / "snipetech.db")
    assert cli.main(["--db", db, "book", "mcap", L1, "60"]) == 0
    assert book_mcaps(OperatorPaths(tmp_path / "data")) == {L1: 60.0}
    assert "60 SOL" in capsys.readouterr().out
    assert cli.main(["--db", db, "book", "mcap"]) == 0 and L1[:6] in capsys.readouterr().out
    assert cli.main(["--db", db, "book", "mcap", L1, "off"]) == 0
    assert book_mcaps(OperatorPaths(tmp_path / "data")) == {}
    with pytest.raises(SystemExit, match="not changed"):
        cli.main(["--db", db, "book", "mcap", L1, "lots"])


def test_a_fresh_start_lifts_a_live_pause_and_the_book_copies_the_wallet_again(tmp_path, capsys):
    """`snipetech book fresh <wallet>` (the owner's yes, 8 Nov 21:05: trade now, the balance does not matter): the
    wallet's live pause is lifted and the book copies it again; the measure stage judges it only on its trips after the
    fresh start, so the pause rule still applies to those."""
    from snipetech import cli
    from snipetech.book.switch import book_fresh_starts

    st, cfg = _env(tmp_path, enabled=True)
    st.set_coverage("book:paused", {L1: {"reason": "live paused", "ts": int(NOW) - 3600, "lab_version": None}})
    _fresh_tape(st)
    quiet = Notifier("T", 7, post=lambda u, d: None)
    try:
        svc = FakeSvc(st)
        asyncio.run(run_book(svc, cfg, NOW, notifier=quiet, balances=lambda w: (10.0, 0.0, [])))
        assert not any(c[0] == "create" and c[1][0].startswith(L1) for c in svc.calls)  # still paused
        assert cli.main(["--db", str(tmp_path / "data" / "snipetech.db"), "book", "fresh", L1]) == 0
        assert L1 in book_fresh_starts(OperatorPaths(tmp_path / "data"))
        svc2 = FakeSvc(st)
        asyncio.run(run_book(svc2, cfg, NOW, notifier=quiet, balances=lambda w: (10.0, 0.0, [])))  # tape still fresh
        assert any(c[0] == "create" and c[1][0].startswith(L1) for c in svc2.calls)
        assert L1 not in (st.coverage("book:paused") or {})
    finally:
        st.close()


def test_a_stray_coin_seen_for_ten_minutes_does_not_keep_a_spent_sniper(tmp_path):
    """8 Nov 21:20: a 1,000-token dust airdrop (8uUQ) sat in the wallet for hours, and while any coin is held the book
    replaces no spent sniper, so AG89's stopped sniper (made before its market-cap cap) and every sniper that made its
    buy stayed as they were. A coin no buy of ours explains, that the watch first saw 10 minutes ago or more, is no
    holding for that decision; one seen just now may be a buy the tape has not caught up with, and still counts."""
    import json as _json

    stray = {"mint": "Stray" + "s" * 39, "amount": 1000.0, "value_sol": None, "priced": False}
    quiet = Notifier("T", 7, post=lambda u, d: None)
    st, cfg, svc = _made_its_buy(tmp_path / "a", held=[stray])
    try:
        watch = OperatorPaths(tmp_path / "a" / "data").ensure().root / "watch.json"
        watch.write_text(_json.dumps({"first_seen": {stray["mint"]: NOW - 120}}))  # seen 2 minutes ago
        asyncio.run(run_book(svc, cfg, NOW, notifier=quiet, balances=lambda w: (10.0, 0.0, [])))
        assert not any(c[0] in ("stop", "delete") for c in svc.calls)  # too new to call a stray: k1 is kept
    finally:
        st.close()
    st, cfg, svc = _made_its_buy(tmp_path / "b", held=[stray])
    try:
        watch = OperatorPaths(tmp_path / "b" / "data").ensure().root / "watch.json"
        watch.write_text(_json.dumps({"first_seen": {stray["mint"]: NOW - 3 * 3600}}))  # seen 3 hours ago
        out = asyncio.run(run_book(svc, cfg, NOW, notifier=quiet, balances=lambda w: (10.0, 0.0, [])))
        assert out["actions"]["retire"] == 1 and svc.calls[:2] == [("stop", "k1"), ("delete", "k1")]
    finally:
        st.close()


def test_a_wallet_the_owner_drops_is_never_copied_again_whatever_its_verdict_says(tmp_path, capsys):
    """12 Nov: the owner said to stop the two copy snipers that no longer pass the rules (7aPo3n, AG89fn). Stopped by
    hand at 16:26 UTC, the book started both again within five minutes: their verdicts read qualified (kept) while a
    sniper buys for them. `snipetech book drop <wallet>` is the owner's word for one wallet: the book leaves it out
    whatever its verdict says (so its next pass stops that wallet's sniper once it holds nothing), and qualify no
    longer reviews it."""
    from snipetech import cli
    from snipetech.book.run import _bookable

    st, _cfg = _env(tmp_path, enabled=True)
    db = str(tmp_path / "data" / "snipetech.db")
    assert {v["wallet"] for v in _bookable(st)} == {L1, L2}
    st.close()
    assert cli.main(["--db", db, "book", "drop", L1]) == 0
    assert L1[:6] in capsys.readouterr().out
    st = Store(tmp_path / "data" / "snipetech.db")
    assert {v["wallet"] for v in _bookable(st)} == {L2}
    assert [c["wallet"] for c in st.candidates(status="banned")] == [L1]
    assert st.latest_verdicts("qualified")  # its verdict stays as written: the drop is the owner's, not a verdict
    st.close()
    # a wallet the system never listed is dropped all the same (the sniper may have been made by hand)
    assert cli.main(["--db", db, "book", "drop", "Zz" + "q" * 30]) == 0
    st = Store(tmp_path / "data" / "snipetech.db")
    assert {c["wallet"] for c in st.candidates(status="banned")} == {L1, "Zz" + "q" * 30}
    st.close()
    with pytest.raises(SystemExit, match="give the wallet"):
        cli.main(["--db", db, "book", "drop"])


REAL = {L1: "7aPo3npvLCXNKTWuApjdnyyGBwn2176Z3jFRrDvbGXN8", L2: "2Tp9scbrD3mrzFCQexmw56QY19bZ7VtRydAqkXUB8D65"}


class BuildingSvc(FakeSvc):
    """The book's own call, built by the real builder: what `oktech_copylist` would send OKTech for the book's exact
    arguments (a dry build: nothing is created anywhere). The test wallets are not addresses, so each is swapped for a
    real one on the way in."""

    def __init__(self, store, cfg):
        super().__init__(store, cfg=cfg)
        self.built: dict[str, dict] = {}

    async def oktech_copylist(self, specs, wallet, create=False, **kw):
        from snipetech.service import Service

        real = [":".join([REAL[s.split(":")[0]], *s.split(":")[1:]]) for s in specs]
        rep = await Service(self.cfg, store=self.store).oktech_copylist(real, wallet, create=False, **kw)
        for spec, sn in zip(specs, rep["snipers"]):
            self.built[spec.split(":")[0]] = sn
        return await super().oktech_copylist(specs, wallet, create=create, **kw)


def test_a_book_sniper_carries_the_same_protections_as_one_made_by_hand(tmp_path):
    """12 Nov: a copy must never buy a non-coin, and its bid sits in the tip. The book builds its snipers through the
    same builder as `oktech copylist`, so both carry the same: platforms pump.fun + PumpSwap, the market-cap ceiling
    on the copied wallet, the priority at OKTech's minimum. The whole payload is equal, field for field."""
    from snipetech.service import Service

    st, cfg = _env(tmp_path, enabled=True)
    svc = BuildingSvc(st, cfg)
    try:
        asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: None),
                             balances=lambda w: (10.0, 0.0, [])))  # fmt: skip
        assert set(svc.built) == {L1, L2}
        for leader, sn in svc.built.items():
            c = sn["config"]
            assert c["mode"] == "ctbot" and c["platforms"] == ["pumpfun", "pumpswap"], leader
            assert c["ctbotWallets"] == [{"address": REAL[leader], "label": "snipetech book", "minSol": 0.3,
                                          "maxMcapUsd": 50_000_000}]  # fmt: skip
            assert (c["priorityFee"], c["tipAmount"]) == (0.001, 0.002)
            assert (c["autoSell"]["sellTipAmount"], c["autoSell"]["sellPriorityFeeSol"]) == (0.002, 0.0001)
            assert c["buyAmount"] == 0.2 and c["totalSnipes"] == 3  # the book's size and cap, as before
            assert any(s.startswith("kept to coins") and "only by the ceiling" in s for s in sn["summary"])
            hand = asyncio.run(Service(cfg, store=st).oktech_copylist(
                [f"{REAL[leader]}:book:0.3:lab"], "SNIPER", buy_sol=0.2, max_buys=3, send_count=1, tag="arm:control"))
            assert hand["snipers"][0]["config"] == c, leader
    finally:
        st.close()


def test_the_books_paid_arm_goes_out_with_its_bid_in_the_tip(tmp_path):
    """The paid arm is written as priority 0.02 + tip 0.02 ([book] bid_arms; retired since 6 Nov, the owner's file can
    bring it back). Until 12 Nov the book sent it as written, and OKTech charged the 0.02 priority again on every sell
    and failed duplicate sell. It now goes out as priority 0.001 + tip 0.039: the same 0.04 SOL a buy, paid once. Which
    wallet gets the arm, its size (the 3 % rule: 0.04 / 0.03 = 1.33 SOL) and its cap are what they were."""
    arms = {"control": {"priority": 0.001, "tip": 0.002}, "paid": {"priority": 0.02, "tip": 0.02}}
    st, cfg = _env(tmp_path, enabled=True, bid_arms=arms, explore_share=0.5, fill_max_sol=2.0)
    svc = BuildingSvc(st, cfg)
    try:
        asyncio.run(run_book(svc, cfg, NOW, notifier=Notifier("T", 7, post=lambda u, d: None),
                             balances=lambda w: (10.0, 0.0, [])))  # fmt: skip
        creates = {c[1][0].split(":")[0]: c for c in svc.calls if c[0] == "create"}
        # ("create", specs, wallet, buy_sol, max_buys, priority, tip, send_count, tag)
        assert creates[L1][3:] == (0.2, 3, 0.001, 0.002, 1, "arm:control")
        assert creates[L2][3:] == (pytest.approx(0.04 / 0.03, abs=1e-6), 3, 0.001, 0.039, 1, "arm:paid")
        paid = svc.built[L2]["config"]
        assert (paid["priorityFee"], paid["tipAmount"]) == (0.001, 0.039)
        assert (paid["autoSell"]["sellTipAmount"], paid["autoSell"]["sellPriorityFeeSol"]) == (0.002, 0.0001)
        assert paid["platforms"] == ["pumpfun", "pumpswap"] and paid["ctbotWallets"][0]["maxMcapUsd"] == 50_000_000
        assert paid["buyAmount"] == pytest.approx(0.04 / 0.03, abs=1e-4) and paid["totalSnipes"] == 3
        assert not any("WARNING" in s for s in svc.built[L2]["summary"])
        control = svc.built[L1]["config"]
        assert (control["priorityFee"], control["tipAmount"]) == (0.001, 0.002)
    finally:
        st.close()


def _ended(n, w6="ENDEDW", status="finished"):
    return [{"id": f"f{i:03d}", "name": f"snipetech copy book {w6} arm:control", "status": status} for i in range(n)]


def _live(svc, cfg, sent, balances=(10.0, 0.0, []), now=NOW, post=None):
    post = post or (lambda u, d: sent.append(d["text"]))
    return asyncio.run(run_book(svc, cfg, now, notifier=Notifier("T", 7, post=post), balances=lambda w: balances))


def _floor_off(tmp_path):
    """The owner's wallet-wide floor and day stop off, as they stood on 19 Nov."""
    from snipetech.operator.risk_guard import set_risk

    set_risk(OperatorPaths(tmp_path / "data"), {"floor_sol": "off", "day_stop_sol": "off"}, "telegram", NOW)


def test_the_books_ended_snipers_are_deleted_while_the_wallet_holds_nothing(tmp_path):
    """19 Nov: 191 of the key's 200 snipers were the book's own, ended ("finished"), and nothing ever deleted one:
    from 11:40 UTC OKTech refused every new sniper ("TASK_LIMIT: This key already has 200 snipers")."""
    from snipetech.book.run import PRUNE_PER_RUN

    st, cfg = _env(tmp_path, enabled=True)
    snipers = _ended(PRUNE_PER_RUN + 10) + [
        {"id": "s1", "name": f"snipetech copy book {L1[:6]} arm:control", "status": "running"},
        {"id": "x1", "name": "the owner's own sniper", "status": "finished"},
        {"id": "b1", "name": "snipetech copy book BROKEN arm:control", "status": "failed"},
    ]
    _seen_ended(st, snipers)
    svc, sent = FakeSvc(st, snipers=snipers), []
    try:
        assert _live(svc, cfg, sent)["dry"] is False
        deleted = [c[1] for c in svc.calls if c[0] == "delete"]
        # a run's worth, the oldest first; never a sniper that is not the book's, one still running, or a failed one
        assert deleted == [f"f{i:03d}" for i in range(PRUNE_PER_RUN)]
        assert not any("deleted" in t for t in sent)  # housekeeping: written down, never sent to the owner
        notes = OperatorPaths(tmp_path / "data").notes.read_text()
        assert f"deleted {PRUNE_PER_RUN} of its ended snipers" in notes and "10 left" in notes
    finally:
        st.close()


def test_no_ended_sniper_is_deleted_while_the_wallet_holds_a_coin_or_the_book_is_dry(tmp_path):
    st, cfg = _env(tmp_path, enabled=True)
    try:
        _seen_ended(st, _ended(5))
        holding = FakeSvc(st, snipers=_ended(5), held=[{"mint": "M1", "amount": 5, "value_sol": 0.1}])
        _live(holding, cfg, [])
        assert not [c for c in holding.calls if c[0] == "delete"]
        cfg.book.enabled = False
        dry = FakeSvc(st, snipers=_ended(5))
        assert _live(dry, cfg, [])["dry"] is True
        assert not [c for c in dry.calls if c[0] == "delete"]
    finally:
        st.close()


def test_a_delete_that_is_refused_or_hangs_ends_the_clean_up_and_never_holds_the_run(tmp_path, monkeypatch):
    """The book's unit is ended by the machine after four minutes (snipetech-book.service), and OKTech's client waits
    out a rate limit up to three minutes a call: thirty refused deletes in a row would have had the run killed before
    its creates, its starts and its watch. The clean-up is housekeeping: the first delete that will not go ends it for
    this run, a call that does not answer is left after PRUNE_SECS, and the run goes on."""
    from snipetech.book import run

    st, cfg = _env(tmp_path, enabled=True)
    try:
        _seen_ended(st, _ended(6))

        class Hanging(FakeSvc):
            async def oktech_task(self, action, task_id):
                if action != "delete":
                    return await super().oktech_task(action, task_id)
                self.calls.append((action, task_id))
                await asyncio.sleep(30)  # were the time limit taken out, this test fails in half a minute

        monkeypatch.setattr(run, "PRUNE_SECS", 0.05)
        hanging = Hanging(st, snipers=_ended(6))
        started = time.monotonic()
        assert _live(hanging, cfg, [])["dry"] is False  # the run ends, as a run
        assert time.monotonic() - started < 5 and [c[1] for c in hanging.calls if c[0] == "delete"] == ["f000"]
    finally:
        st.close()


def test_a_create_that_keeps_failing_is_told_to_the_owner_once_a_day(tmp_path):
    """19 Nov 11:40 to 16:50: three "create ... failed: TASK_LIMIT" messages every five minutes, 188 in five hours.
    The review of the first fix: a note is stored with its white space folded, and the check looked for the raw text,
    so a create that timed out (httpx gives no words: the line ends in a space) or met a gateway's error page (line
    breaks) was still sent on every run."""
    texts = [
        "TASK_LIMIT: This key already has 200 snipers. Delete some before creating more.",
        "NETWORK: network error: ReadTimeout: ",
        "502: <html>\r\n<head><title>502 Bad Gateway</title></head>\r\n<body>\r\n<center><h1>502 Bad Gateway</h1>",
    ]
    for k, text in enumerate(texts):

        class Refusing(FakeSvc):
            words = text

            async def oktech_copylist(self, specs, wallet, **kw):
                raise RuntimeError(self.words)

        st, cfg = _env(tmp_path / str(k), enabled=True)
        svc, sent = Refusing(st), []
        try:
            _live(svc, cfg, sent)
            first = [t for t in sent if "failed" in t]
            assert len(first) == 2, (text, sent)  # one for each ranked wallet
            _live(svc, cfg, sent, now=NOW + 300)
            assert [t for t in sent if "failed" in t] == first, text  # the same refusal again: nothing new
            svc.words = "INTERNAL: something else broke"  # another failure the same day is news
            _live(svc, cfg, sent, now=NOW + 600)
            assert len([t for t in sent if "failed" in t]) == 4
            svc.words = text  # and the first one again the next day is told again
            _live(svc, cfg, sent, now=NOW + 86400)
            assert len([t for t in sent if "failed" in t]) == 6
        finally:
            st.close()


def test_a_stop_or_start_oktech_refuses_run_after_run_is_told_once_a_day(tmp_path):
    """The review of 19 Nov: a failed create was the storm that day, but a stop or a start OKTech refuses went to the
    owner on every run just the same."""
    st, cfg = _env(tmp_path, enabled=True)
    snipers = [
        {"id": "gone1", "name": "snipetech copy book DROPPD arm:control", "status": "running"},  # no longer ranked
        {"id": "idle1", "name": f"snipetech copy book {L1[:6]} arm:control", "status": "idle"},  # ranked and stopped
    ]
    svc, sent = FakeSvc(st, snipers=snipers, fail={("stop", "gone1"), ("start", "idle1")}), []
    try:
        _live(svc, cfg, sent)
        first = [t for t in sent if "failed" in t]
        assert len(first) == 2 and any("stop gone1" in t for t in first) and any("start idle1" in t for t in first)
        _live(svc, cfg, sent, now=NOW + 300)
        assert [t for t in sent if "failed" in t] == first  # tried again, as it must be; told once
        assert [c for c in svc.calls if c == ("stop", "gone1")] == [("stop", "gone1")] * 2
    finally:
        st.close()


def test_a_failed_create_that_telegram_did_not_take_is_told_on_the_next_run(tmp_path):
    """The review: the note was written before the message was sent, so a message Telegram did not take counted as
    told, and the day's only notice was lost."""

    class Full(FakeSvc):
        async def oktech_copylist(self, specs, wallet, **kw):
            raise RuntimeError("TASK_LIMIT: This key already has 200 snipers.")

    st, cfg = _env(tmp_path, enabled=True)
    svc, sent = Full(st), []

    def down(url, data):
        raise OSError("telegram did not answer")

    try:
        _live(svc, cfg, sent, post=down)
        assert sent == []
        _live(svc, cfg, sent, now=NOW + 300)
        assert len([t for t in sent if "failed" in t]) == 2  # told now
        _live(svc, cfg, sent, now=NOW + 600)
        assert len([t for t in sent if "failed" in t]) == 2  # and once
    finally:
        st.close()


def test_no_sniper_is_made_with_the_wallets_worth_in_an_unsold_coin(tmp_path):
    """The review of 19 Nov: the first "cannot pay" rule read the equity, which holds the value of every coin. With
    0.0007 SOL beside a coin worth 0.5 SOL it made the snipers all the same: none could buy, each ended, the next run
    made the next, with two messages to the owner each. The same with a coin the tape has not priced (the equity is
    then unknown, and the rule said nothing)."""
    for k, coin in enumerate(({"mint": "M1", "amount": 5, "value_sol": 0.5},
                              {"mint": "M2", "amount": 5, "priced": False})):  # fmt: skip
        st, cfg = _env(tmp_path / str(k), enabled=True)
        _floor_off(tmp_path / str(k))
        svc, sent = FakeSvc(st, held=[coin]), []
        try:
            assert _live(svc, cfg, sent, balances=(0.0007, 0.0, []))["dry"] is False
            assert not [c for c in svc.calls if c[0] in ("create", "start")], coin
            assert not [t for t in sent if "create" in t or "start" in t]
            from snipetech.book.state import last_run_line

            rec = st.coverage("book:last_run")  # what the owner is told is read from here (book_reason, /book status)
            assert rec["waiting"] == 2 and rec["armed"] == 0 and rec["waiting_fill"] == cfg.book.fill_min_sol
            assert "none armed" in last_run_line(st) and "cannot pay a 0.2 SOL buy" in last_run_line(st)
            rich = FakeSvc(st, held=[coin])  # with SOL beside the same coin the snipers are made as always
            _live(rich, cfg, [], balances=(0.5, 0.0, []))
            assert len([c for c in rich.calls if c[0] == "create"]) == 2
        finally:
            st.close()


def _seen_ended(st, snipers, now=NOW):
    """As the run before left it: these ended snipers were seen ended then."""
    from snipetech.book.run import ENDED_KEY

    st.set_coverage(ENDED_KEY, {"ids": [s["id"] for s in snipers], "ts": int(now) - 300})


def test_a_stopped_sniper_of_a_wallet_the_book_no_longer_copies_is_deleted_too(tmp_path):
    """19 Nov: after the clean-up of the ended snipers 9 tasks were left on the key, 8 of them the book's own, stopped
    ("idle") when their wallets dropped out of the ranking (one since 9 Nov). Nothing ever deleted one: a slow leak
    toward OKTech's 200. Such a sniper goes like an ended one (seen so by the run before, the wallet holding nothing,
    the tape not behind); a wallet that comes back gets a new sniper in a second, with its buy counter at zero. The
    stopped sniper of a wallet the book still ranks is started, never deleted."""
    st, cfg = _env(tmp_path, enabled=True)
    snipers = [
        {"id": "d1", "name": "snipetech copy book DROPPD arm:control", "status": "idle"},
        {"id": "r1", "name": f"snipetech copy book {L1[:6]} arm:control", "status": "idle"},
    ]
    svc = FakeSvc(st, snipers=snipers)
    try:
        _live(svc, cfg, [])
        assert not [c for c in svc.calls if c[0] == "delete"]  # the first sight of it: nothing goes
        assert ("start", "r1") in [(c[0], c[1]) for c in svc.calls]
        _live(svc, cfg, [], now=NOW + 300)
        assert [c[1] for c in svc.calls if c[0] == "delete"] == ["d1"]
        notes = OperatorPaths(tmp_path / "data").notes.read_text()
        assert "1 of them stopped, of a wallet it no longer copies" in notes
    finally:
        st.close()


def test_an_ended_sniper_is_deleted_only_once_two_runs_have_seen_it_ended(tmp_path):
    """The review: OKTech counts a sniper's attempts, so it can read "finished" while its last buy is still on its
    way. The run read the wallet once, saw no coin and deleted it; the buy landed a moment later with no sniper left
    to sell it. A sniper is deleted only when the run before already saw it ended: five minutes on, a buy in flight
    is in the wallet, and the wallet check keeps the sniper."""
    st, cfg = _env(tmp_path, enabled=True)
    svc = FakeSvc(st, snipers=_ended(4))
    try:
        _live(svc, cfg, [])
        assert not [c for c in svc.calls if c[0] == "delete"]  # the first sight of them: none goes
        _live(svc, cfg, [], now=NOW + 300)
        assert [c[1] for c in svc.calls if c[0] == "delete"] == ["f000", "f001", "f002", "f003"]
    finally:
        st.close()


def test_the_clean_up_leaves_everything_while_holdings_are_unread_a_buy_is_fresh_or_the_tape_is_behind(tmp_path):
    """Three states in which a delete could strand a coin, each pinned (the review: none was, at the moment of a
    delete): the wallet could not be read; a buy of ours is seconds old on the tape and not yet in the wallet read;
    the tape is minutes behind, so it could not show such a buy."""
    from snipetech.models import Trade

    class Unread(FakeSvc):
        async def open_positions(self, address, ignore=()):
            raise OSError("the wallet could not be read")

    def trade(st, user, ts, sig):
        st.add_trades([Trade(sig=sig, ev=0, slot=1000 + int(ts) % 1000, pos=1, ts=int(ts), mint="M9", venue="curve",
                             user=user, is_buy=True, quote=10**8, base=10**9, fee=0, fee_bps=125, q_after=10**10,
                             b_after=10**15)])  # fmt: skip

    for k, state in enumerate(("unread", "fresh buy", "tape behind")):
        st, cfg = _env(tmp_path / str(k), enabled=True)
        snipers = _ended(3)
        _seen_ended(st, snipers)
        try:
            if state == "unread":
                svc = Unread(st, snipers=snipers)
            else:
                svc = FakeSvc(st, snipers=snipers)
                if state == "fresh buy":
                    trade(st, W, NOW - 30, "ours")  # our own buy, 30 s old: the wallet read does not show it yet
                else:
                    trade(st, "someone", NOW - 600, "old")  # the newest trade on the tape is ten minutes old
            _live(svc, cfg, [])
            assert not [c for c in svc.calls if c[0] == "delete"], state
        finally:
            st.close()


def test_the_ended_go_before_a_new_sniper_is_made_and_one_refusal_does_not_end_the_clean_up(tmp_path):
    """Freeing the key's places before a create is the point of the order. And one sniper OKTech will not delete must
    not stand in front of the rest for good (the review: the oldest was tried first on every run, and the loop ended
    at it); only a failure that is not about the one sniper (the network, a rate limit, no answer in time) ends the
    run's clean-up."""
    from snipetech.oktech import OktechError

    st, cfg = _env(tmp_path, enabled=True)
    snipers = _ended(5)
    _seen_ended(st, snipers)

    class OneStuck(FakeSvc):
        async def oktech_task(self, action, task_id):
            if action == "delete" and task_id == "f000":
                self.calls.append((action, task_id))
                raise OktechError(409, "CONFLICT", "this task cannot be deleted")
            return await super().oktech_task(action, task_id)

    class NetDown(FakeSvc):
        async def oktech_task(self, action, task_id):
            if action == "delete":
                self.calls.append((action, task_id))
                raise OktechError(0, "NETWORK", "network error: ConnectError: ")
            return await super().oktech_task(action, task_id)

    try:
        stuck = OneStuck(st, snipers=snipers)
        _live(stuck, cfg, [])
        kinds = [c[0] for c in stuck.calls if c[0] in ("delete", "create")]
        assert kinds.index("create") > max(i for i, k in enumerate(kinds) if k == "delete")  # every delete first
        assert [c[1] for c in stuck.calls if c[0] == "delete"] == ["f000", "f001", "f002", "f003", "f004"]
        notes = OperatorPaths(tmp_path / "data").notes.read_text()
        assert "deleted 4 of its ended snipers" in notes and "would not go" in notes
        _seen_ended(st, snipers)
        down = NetDown(st, snipers=snipers)
        _live(down, cfg, [], now=NOW + 300)
        assert [c[1] for c in down.calls if c[0] == "delete"] == ["f000"]  # no answer from OKTech: not five waits
    finally:
        st.close()
