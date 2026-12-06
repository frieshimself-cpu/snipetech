"""Idle-time research and the six-hour digest: when nothing heavy runs, the rotation starts the one research unit the
pipeline lacks most (measured from the candidates, the verdicts, the coverage marks and the job files); never beside a
heavy job, never a trade. Every six hours the owner gets the result in plain words."""

import json

import pytest

from snipetech.config import Config
from snipetech.operator import research as RS
from snipetech.operator.paths import OperatorPaths
from snipetech.store import Store

NOW = 1_793_923_200 + 15 * 3600  # Friday 6 Nov 2026, 15:00 UTC
H = 3600
W = [c * 6 + "x" * 38 for c in "ABCDEFGHJK"]  # wallets whose short form (first six characters) differs


@pytest.fixture
def env(tmp_path):
    data = tmp_path / "data"
    (data / "jobs").mkdir(parents=True)
    st = Store(data / "snipetech.db")
    cfg = Config()
    cfg.storage.db_path = str(data / "snipetech.db")
    cfg.verdict.bootstrap_samples = 200
    yield st, cfg, data
    st.close()


def _verdict(st, wallet, computed_at, status, n=0, mean=None, lower=None, next_review=None, score=0.0, reasons=()):
    st.put_verdict({"wallet": wallet, "computed_at": int(computed_at), "landing_pos": "+6", "n_tape": n, "mean_sol": mean,
                    "lower_sol": lower, "score": score, "status": status, "next_review": next_review,
                    "reasons": list(reasons)})  # fmt: skip


def _meta(argv, started, running=False, ended=None, exit_code=0, jid=None):
    return {"id": jid or f"j{started}-{'-'.join(argv[:2])}", "argv": list(argv), "started": started, "running": running,
            "ended": None if running else (ended if ended is not None else started + 60),
            "exit_code": None if running else exit_code}  # fmt: skip


def _pipeline(st):
    """Two wallets never checked (2 days and 1 hour), one verdict overdue for a review, one fresh qualified wallet, one
    banned wallet that never counts."""
    st.upsert_candidate(W[0], "coinfirst", {}, NOW - 48 * H)
    st.upsert_candidate(W[1], "tape", {}, NOW - 1 * H)
    st.upsert_candidate(W[2], "tape", {}, NOW - 5 * 24 * H)
    _verdict(st, W[2], NOW - 4 * 24 * H, "candidate", n=12, mean=0.004, lower=-0.002, next_review=NOW - 24 * H,
             reasons=["n 12 < 20 at +6"])  # fmt: skip
    st.upsert_candidate(W[3], "solanatracker", {}, NOW - 3 * 24 * H)
    _verdict(st, W[3], NOW - 1 * H, "qualified", n=40, mean=0.017, lower=0.004, next_review=NOW + 23 * H, score=0.004)
    st.upsert_candidate(W[4], "tape", {}, NOW - 10 * H, status="banned")


def test_the_backlog_counts_waiting_wallets_due_reviews_old_verdicts_and_yield_per_source(env):
    st, cfg, _ = env
    _pipeline(st)
    b = RS.measure_backlog(st, cfg, NOW)
    assert b["waiting"]["new"] == 2 and round(b["waiting"]["new_oldest_h"]) == 48
    assert b["waiting"]["due"] == 1 and round(b["waiting"]["due_oldest_h"]) == 24
    assert b["verdicts"]["total"] == 2 and b["verdicts"]["older_than_3d"] == 1
    assert b["sources"]["tape"] == {"wallets": 2, "checked": 1, "qualified": 0, "promising": 1, "new_24h": 1}
    assert b["sources"]["solanatracker"]["qualified"] == 1 and b["sources"]["coinfirst"]["checked"] == 0
    assert "banned" not in json.dumps(b["sources"])  # the banned wallet is nowhere in the counts
    assert b["last"]["qualify_lab"] is None and b["last"]["search"] is None


def test_waiting_wallets_come_first_once_the_qualify_lab_may_run_again(env):
    st, cfg, _ = env
    _pipeline(st)
    st.set_coverage("qualify:last_lab", {"ts": NOW - 3 * H, "wallets": 300})
    first = RS.plan(RS.measure_backlog(st, cfg, NOW), [], cfg, NOW)[0]
    assert first["unit"] == "qualify" and first["argv"] == ["qualify", "run", "--max", "300"]
    assert first["limit"] <= 3 * H and "3 waiting" in first["why"]
    st.set_coverage("qualify:last_lab", {"ts": NOW - 20 * 60, "wallets": 300})  # its own 2 h interval: it would defer
    assert "qualify" not in [o["unit"] for o in RS.plan(RS.measure_backlog(st, cfg, NOW), [], cfg, NOW)]


def test_a_long_queue_gets_a_bigger_batch_but_never_more_than_the_cap(env):
    st, cfg, _ = env
    for i in range(1200):
        st.upsert_candidate(f"Q{i:05d}" + "x" * 38, "coinfirst", {}, NOW - 6 * H)
    first = RS.plan(RS.measure_backlog(st, cfg, NOW), [], cfg, NOW)[0]
    assert first["argv"] == ["qualify", "run", "--max", str(RS.MAX_QUALIFY_BATCH)]


def test_the_strategy_search_runs_every_two_hours(env):
    # 7 Nov: the owner wants profit as fast as possible; a search on the newest day of tape took 41 min, and new rule
    # families (OKTech hunt, MIG, the agents' own hypotheses) need fresh numbers many times a day
    st, cfg, _ = env
    units = lambda: [o["unit"] for o in RS.plan(RS.measure_backlog(st, cfg, NOW), [], cfg, NOW)]
    assert "search" in units()  # never ran
    st.set_coverage(RS.SEARCH_KEY, {"ts": NOW - 1 * H})
    assert "search" not in units()
    st.set_coverage(RS.SEARCH_KEY, {"ts": NOW - 2.5 * H})
    assert "search" in units()
    assert RS.UNITS["search"]["gap"] <= RS.SEARCH_EVERY_H * 3600  # its own start gap never holds it back longer


def test_an_idle_lab_checks_waiting_wallets_before_their_interval(env):
    # 7 Nov 09:00: 15,283 wallets waited for the wallet checks while the lab sat idle (a 41 min search every 6 h, the
    # qualify lab at most every 2 h). Once no lab has run for IDLE_LAB_SECS, the waiting wallets are checked early.
    st, cfg, _ = env
    _pipeline(st)
    st.set_coverage(RS.SEARCH_KEY, {"ts": NOW - 30 * 60})  # the search is not due
    st.set_coverage("qualify:last_lab", {"ts": NOW - 50 * 60, "wallets": 300})
    units = lambda metas: [o["unit"] for o in RS.plan(RS.measure_backlog(st, cfg, NOW), metas, cfg, NOW)]
    assert "qualify" in units([])  # no lab for 50 min
    early = next(o for o in RS.plan(RS.measure_backlog(st, cfg, NOW), [], cfg, NOW) if o["unit"] == "qualify")
    assert early["argv"][-1] == "--early"  # the stage itself would defer on its own interval otherwise
    ended_lately = [_meta(["research", "search"], NOW - 40 * 60, ended=NOW - 10 * 60)]
    assert "qualify" not in units(ended_lately)  # a lab ended 10 min ago: the interval holds
    running = [_meta(["lab", "--json"], NOW - 5 * 60, running=True)]
    assert "qualify" not in units(running)


def test_a_due_search_comes_before_an_early_wallet_check(env):
    st, cfg, _ = env
    _pipeline(st)
    st.set_coverage(RS.SEARCH_KEY, {"ts": NOW - 3 * H})  # due
    st.set_coverage("qualify:last_lab", {"ts": NOW - 50 * 60, "wallets": 300})  # early only
    order = [o["unit"] for o in RS.plan(RS.measure_backlog(st, cfg, NOW), [], cfg, NOW)]
    assert order.index("search") < order.index("qualify")
    st.set_coverage("qualify:last_lab", {"ts": NOW - 3 * H, "wallets": 300})  # past its own interval: first again
    assert RS.plan(RS.measure_backlog(st, cfg, NOW), [], cfg, NOW)[0]["unit"] == "qualify"


def test_discovery_runs_only_when_the_pipeline_has_run_dry_and_where_it_paid(env):
    st, cfg, _ = env
    st.set_coverage(RS.SEARCH_KEY, {"ts": NOW - H})
    st.upsert_candidate(W[5], "coinfirst", {}, NOW - 10 * H)
    _verdict(st, W[5], NOW - 9 * H, "qualified", n=30, mean=0.01, lower=0.002, next_review=NOW + 15 * H)
    st.upsert_candidate(W[6], "vybe", {}, NOW - 10 * H)
    _verdict(st, W[6], NOW - 9 * H, "retired", n=30, mean=-0.01, lower=-0.02, next_review=NOW + 100 * H)
    (only,) = RS.plan(RS.measure_backlog(st, cfg, NOW), [], cfg, NOW)  # nothing waiting, nothing new for 10 h
    assert only["unit"] == "discover" and only["argv"] == ["discover", "run", "--sources", "coinfirst"]
    st.upsert_candidate(W[7], "tape", {}, NOW - 30 * 60)  # a wallet waiting again: qualify matters, not discovery
    assert "discover" not in [o["unit"] for o in RS.plan(RS.measure_backlog(st, cfg, NOW), [], cfg, NOW)]


@pytest.mark.parametrize("busy", [
    {"metas": [_meta(["lab", "--latency", "0", "--position", "+6"], NOW - 600, running=True)]},
    {"metas": [_meta(["qualify", "run"], NOW - 600, running=True)]},
    {"metas": [_meta(["paper", "freeze"], NOW - 60, running=True)]},
    {"metas": [_meta(["research", "search"], NOW - 600, running=True)]},
    {"metas": [_meta(["events", "edge"], NOW - 600, running=True)]},
    {"services": {"snipetech-qualify": "activating"}},
    {"services": {"snipetech-daily": "activating"}},
    {"lab_held": True},
])  # fmt: skip
def test_nothing_starts_beside_a_heavy_job(env, busy):
    st, cfg, _ = env
    _pipeline(st)
    started = []
    out = RS.run_next(st, cfg, NOW, metas=busy.get("metas", []), services=busy.get("services", {}),
                      lab_held=busy.get("lab_held", False), start=lambda argv, limit: started.append(argv))  # fmt: skip
    assert started == [] and out["started"] is None and out["busy"]


def test_light_jobs_do_not_count_and_the_most_valuable_unit_starts_under_its_own_limit(env):
    st, cfg, _ = env
    _pipeline(st)
    light = [_meta(["measure", "run"], NOW - 60, running=True), _meta(["book", "run"], NOW - 30, running=True),
             _meta(["oktech", "guard"], NOW - 3000, running=True), _meta(["research", "next"], NOW - 5, running=True)]  # fmt: skip
    calls = []
    out = RS.run_next(st, cfg, NOW, metas=light, services={"snipetech-qualify": "inactive"}, lab_held=False,
                      start=lambda argv, limit: calls.append((argv, limit)) or {"id": "job1"})  # fmt: skip
    assert calls == [(["qualify", "run", "--max", "300"], RS.UNITS["qualify"]["limit"])]
    assert out["started"]["unit"] == "qualify" and out["started"]["job"] == "job1"


def test_a_unit_that_just_started_or_failed_waits_its_turn(env):
    st, cfg, _ = env
    failed = [_meta(["research", "search"], NOW - 2 * H, exit_code=1)]
    assert "search" not in [o["unit"] for o in RS.plan(RS.measure_backlog(st, cfg, NOW), failed, cfg, NOW)]
    old_failure = [_meta(["research", "search"], NOW - 8 * H, exit_code=124)]
    assert "search" in [o["unit"] for o in RS.plan(RS.measure_backlog(st, cfg, NOW), old_failure, cfg, NOW)]
    _pipeline(st)
    just = [_meta(["qualify", "run"], NOW - 10 * 60)]  # the stage itself started ten minutes ago
    assert "qualify" not in [o["unit"] for o in RS.plan(RS.measure_backlog(st, cfg, NOW), just, cfg, NOW)]


def test_a_dry_run_says_what_it_would_start_and_starts_nothing(env):
    st, cfg, _ = env
    _pipeline(st)
    out = RS.run_next(st, cfg, NOW, metas=[], services={}, lab_held=False, start=lambda *a: pytest.fail("started"),
                      dry_run=True)  # fmt: skip
    assert out["would_start"]["unit"] == "qualify" and out["started"] is None and out["backlog"]["waiting"]["new"] == 2


def test_when_nothing_can_start_it_says_what_waits_and_until_when(env):
    st, cfg, _ = env
    _pipeline(st)
    st.set_coverage(RS.SEARCH_KEY, {"ts": NOW - 1 * H})
    st.set_coverage("qualify:last_lab", {"ts": NOW - 80 * 60, "wallets": 300})  # the qualify lab may run in 40 min
    recent_lab = [_meta(["research", "search"], NOW - 50 * 60, ended=NOW - 10 * 60)]  # and the lab is not idle
    out = RS.run_next(st, cfg, NOW, metas=recent_lab, services={}, lab_held=False,
                      start=lambda *a: pytest.fail("started"))  # fmt: skip
    assert out["started"] is None
    assert "3 wallets wait for the qualify lab, allowed again in 40 min" in out["idle"]
    assert "strategy search ran 1 h ago, next in 1 h" in out["idle"]


def test_nothing_pending_means_nothing_started(env):
    st, cfg, _ = env
    st.set_coverage(RS.SEARCH_KEY, {"ts": NOW - H})
    st.upsert_candidate(W[0], "tape", {}, NOW - 30 * 60)  # discovery is alive
    _verdict(st, W[0], NOW - 10 * 60, "candidate", n=3, next_review=NOW + 70 * H)
    out = RS.run_next(st, cfg, NOW, metas=[], services={}, lab_held=False, start=lambda *a: pytest.fail("started"))
    assert out["started"] is None and out["idle"]


def test_the_rotation_never_starts_anything_that_trades(env):
    st, cfg, _ = env
    _pipeline(st)
    seen = {o["argv"][0] for o in RS.plan(RS.measure_backlog(st, cfg, NOW), [], cfg, NOW)}
    st.set_coverage(RS.SEARCH_KEY, {"ts": NOW - H})
    seen |= {u["argv"][0] for u in RS.UNITS.values()}
    assert seen <= {"qualify", "research", "discover"}
    assert not seen & {"oktech", "book", "sweep", "operate", "copy"}


def test_a_paper_run_does_not_hold_back_the_research(env):
    """20 Nov audit: the stand-in starts the paper run at :00 and :30 in the same second as `research next`, and the
    picker answered "busy: paper run" every other round; the strategy search started 2 h 29 min late (4 h 29 min
    between searches). The paper run takes no lab slot and lasts 3 to 15 minutes: it no longer counts as heavy. Its
    freeze runs a lab and its rescore replays the kept trades: those still do."""
    st, cfg, _ = env
    _pipeline(st)
    assert not RS.is_heavy(["paper", "run"]) and not RS.is_heavy(["paper", "report"])
    assert RS.is_heavy(["paper", "freeze", "--top", "4"]) and RS.is_heavy(["paper", "rescore"])
    calls = []
    out = RS.run_next(st, cfg, NOW, metas=[_meta(["paper", "run"], NOW - 60, running=True)], services={},
                      lab_held=False, start=lambda argv, limit: calls.append(argv) or {"id": "job2"})  # fmt: skip
    assert calls and out["started"]["job"] == "job2"


def test_a_waiting_deploy_defers_the_rotation_instead_of_crashing_it(env):
    """20 Nov 00:16 and 01:45: while a `remote update --when-quiet` waited, the ops runner refused the unit's start
    (409) and `research next` ended on the traceback; the round then reported a failed loop stage and paid an agent
    turn to explain it. Now the step says the deploy waits and starts nothing."""
    from snipetech.ops import OpsError

    st, cfg, _ = env
    _pipeline(st)

    def refused(argv, limit):
        raise OpsError(409, "a deploy is waiting for a quiet moment: no new job until it has gone out")

    out = RS.run_next(st, cfg, NOW, metas=[], services={}, lab_held=False, start=refused)
    assert out["started"] is None and "deploy" in out["deferred"]

    def broken(argv, limit):
        raise OpsError(500, "something else")

    with pytest.raises(OpsError):  # any other refusal is still an error
        RS.run_next(st, cfg, NOW, metas=[], services={}, lab_held=False, start=broken)


def test_heavy_job_list_and_the_lab_lock(tmp_path):
    from snipetech.analysis.lab_lock import lab_lock

    assert RS.is_heavy(["lab", "--latency", "0"]) and RS.is_heavy(["qualify", "run", "--max", "900"])
    assert RS.is_heavy(["research", "search"]) and RS.is_heavy(["events", "edge"]) and RS.is_heavy(["copy-rank"])
    assert not RS.is_heavy(["measure", "run"]) and not RS.is_heavy(["events", "scan"])
    assert not RS.is_heavy(["research", "next"]) and not RS.is_heavy(["oktech", "guard"])
    assert RS.lab_held(tmp_path) is False
    with lab_lock(tmp_path, wait=False):
        assert RS.lab_held(tmp_path) is True
    assert RS.lab_held(tmp_path) is False


def test_the_search_ranks_at_the_live_copy_landing_and_paper_tests_what_pays_there(env, monkeypatch):
    from snipetech.service import Service
    from tests.test_lab import whale_world

    st, cfg, data = env
    whale_world(st)
    locks = []
    real = RS._lab_lock

    def spy(path, wait=True, want=None):
        locks.append((str(path), wait))
        assert want == "the strategy search"  # it names itself: a busy machine owes it the next free slot
        return real(path, wait=wait, want=want)

    monkeypatch.setattr(RS, "_lab_lock", spy)
    out = RS.search(Service(cfg, store=st), cfg, data, NOW)
    assert locks == [(str(data), True)]  # one lab at a time: it queues behind any other lab
    cov = st.coverage(RS.SEARCH_KEY)
    assert cov["ts"] == NOW and cov["landing"] == "+6" and cov == json.loads(json.dumps(out))
    assert cov["strategies"] and all("at the launch" not in s["trigger"] for s in cov["strategies"])
    # launch-window rules (hunt, whale, burst) are scored in the same pass where a hunt buy lands, copies at +6
    from snipetech.analysis import paper

    hunt_key = paper.landing_key(*paper.HUNT_LANDING)
    for s in cov["strategies"]:
        launchy = s["trigger"].startswith(("OKTech hunt", "buy >=", "burst"))
        assert s["landing"] == (hunt_key if launchy else "+6@0"), s["trigger"]
    frozen = st.coverage("paper_strategies")["strategies"]
    assert frozen
    for s in frozen:
        assert (s["latency"], s["position"]) == paper.live_landing(s["trigger"]["kind"], "+6")
    assert [f["id"] for f in cov["frozen"]] == [s["id"] for s in frozen]
    # the search's record says which rows were left out and why: here the grid's settings that fire on the very
    # moments of a better row (a burst within 2 s and within 5 s), each of them one rule
    assert cov["skipped"] and all("the same moments" in x["why"] for x in cov["skipped"])
    assert not {x["label"] for x in cov["skipped"]} & {f["label"] for f in cov["frozen"]}
    # the next search finds the same rules: nothing is frozen a second time, whatever exit the lab picks (11 Nov: the
    # 5 SOL hunt went in four times in 2.5 hours)
    again = RS.search(Service(cfg, store=st), cfg, data, NOW + 2 * H)
    assert again["frozen"] == [] and len(st.coverage("paper_strategies")["strategies"]) == len(frozen)


def test_the_search_freezes_launch_rules_on_every_coin_beside_the_ones_frozen_before(env):
    """14 Nov: until then a launch-type rule passed over serial crews' coins, in the lab and forward, and the live
    sniper bought them. The rules the search froze then keep their ids and their place and are never frozen a second
    time; they are research records now. The search scores the grid on every coin, so the same triggers are new
    rules: frozen once, each under a new id, marked as scored on every coin, with the share of crews' coins in the
    search's record."""
    from snipetech.analysis import paper
    from snipetech.analysis.lab import LAUNCH_KINDS
    from snipetech.service import Service
    from tests.test_lab import whale_world

    st, cfg, data = env
    whale_world(st)
    RS.search(Service(cfg, store=st), cfg, data, NOW)
    picked = st.coverage("paper_strategies")["strategies"]
    launchy = [s for s in picked if s["trigger"]["kind"] in LAUNCH_KINDS]
    assert launchy and all(s[paper.EVERY_COIN] is True and s["trigger"]["crew"] == "" for s in launchy)
    assert all(paper.EVERY_COIN not in s for s in picked if s["trigger"]["kind"] not in LAUNCH_KINDS)
    rows = st.coverage(RS.SEARCH_KEY)["strategies"]
    assert all(set(r["crew"]) == {"moments", "of", "share"} and r["crew"]["moments"] == 0
               for r in rows if r["trigger"].startswith(("OKTech hunt", "buy >=", "burst")))  # fmt: skip
    # the same rules as the code before 14 Nov stored them: no mark, and the id the rule had then
    before = []
    for s in picked:
        old = {k: v for k, v in s.items() if k != paper.EVERY_COIN}
        if s in launchy:
            old["id"] = paper.strategy_id(s["trigger"] | {"crew": "skip"}, s["exit"], s["position"], s["latency"],
                                          s["buy_sol"])  # fmt: skip
            assert old["id"] != s["id"]
        before.append(old)
    st.set_coverage("paper_strategies", {"strategies": before, "superseded": []})
    st.set_coverage(paper.CREW_KEY, {})
    for s in before:
        st.put_paper_trade({"strategy": s["id"], "mint": "kept", "trigger_ts": NOW - 50, "pnl": 0.01, "data": {}})
    again = RS.search(Service(cfg, store=st), cfg, data, NOW + 2 * H)
    after = st.coverage("paper_strategies")["strategies"]
    assert [s["id"] for s in after[: len(before)]] == [s["id"] for s in before]  # each in its place, under its id
    for was, now in zip(before, after, strict=False):
        if was["trigger"]["kind"] in LAUNCH_KINDS:  # its crew, and its name (told from the rule frozen anew)
            head, _bar, tail = was["label"].partition(" | ")
            assert now == was | {"trigger": was["trigger"] | {"crew": "skip"},
                                 "label": f"{head} (without serial crews' coins) | {tail}"}  # fmt: skip
            assert paper.not_as_live(now)
        else:
            assert now == was
        assert len(st.paper_trades(was["id"])) == 1  # its record is where it was
    fresh = after[len(before) :]
    assert sorted(s["id"] for s in fresh) == sorted(s["id"] for s in launchy)  # the grid's rules, on every coin
    assert all(s[paper.EVERY_COIN] is True and paper.not_as_live(s) is None for s in fresh)
    assert [f["id"] for f in again["frozen"]] == [s["id"] for s in fresh]
    third = RS.search(Service(cfg, store=st), cfg, data, NOW + 4 * H)
    assert third["frozen"] == [] and st.coverage("paper_strategies")["strategies"] == after


def test_the_search_does_not_freeze_again_what_the_paper_test_refuted_without_crews_coins(env):
    """A rule's key holds its crew choice, so the search's "refuted in the last 7 days" hold did not reach the
    default rule of a trigger whose record without serial crews' coins was refuted: the server's 21 refuted launch
    rules could have come back four a search, every two hours. Scored on every coin a rule buys more of the coins
    that lose: a rule refuted without them holds back its default twin for the same seven days, in its own words. (A
    rule under test and NOT refuted does not hold its twin back: that record is the one that is wanted; the test
    above.)"""
    from snipetech.analysis import paper
    from snipetech.analysis.lab import LAUNCH_KINDS
    from snipetech.service import Service
    from tests.test_lab import whale_world

    st, cfg, data = env
    whale_world(st)
    RS.search(Service(cfg, store=st), cfg, data, NOW)
    picked = st.coverage("paper_strategies")["strategies"]
    launchy = [s for s in picked if s["trigger"]["kind"] in LAUNCH_KINDS]
    assert launchy
    before = []  # the same rules as the code before 14 Nov stored them, each refuted by the paper test a day ago
    for s in picked:
        old = {k: v for k, v in s.items() if k != paper.EVERY_COIN}
        if s in launchy:
            old["id"] = paper.strategy_id(s["trigger"] | {"crew": "skip"}, s["exit"], s["position"], s["latency"],
                                          s["buy_sol"])  # fmt: skip
            old["refuted"] = {"at": NOW + 2 * H - 86400, "trades": 400, "mean_sol": -0.02}
        before.append(old)
    st.set_coverage("paper_strategies", {"strategies": before, "superseded": []})
    st.set_coverage(paper.CREW_KEY, {})
    again = RS.search(Service(cfg, store=st), cfg, data, NOW + 2 * H)
    after = st.coverage("paper_strategies")["strategies"]
    fresh = after[len(before) :]
    refuted = {s["label"].split(" | ")[0] for s in launchy}
    assert not {f["label"].split(" | ")[0] for f in fresh} & refuted  # none of the refuted rules comes back
    held = [x for x in again["skipped"] if "refuted without serial crews' coins" in x["why"]]
    assert len(held) == len(launchy), again["skipped"]
    assert all("400 trades" in x["why"] and "which lost on the one rule measured" in x["why"] for x in held)
    assert all("7 days" in x["why"] for x in held)
    # refuted eight days ago the hold is over: the default rules are frozen, each under an id the store never held
    aged = [s | {"refuted": s["refuted"] | {"at": NOW + 2 * H - 8 * 86400}} if s.get("refuted") else s for s in before]
    st.set_coverage("paper_strategies", {"strategies": aged, "superseded": []})
    st.set_coverage(paper.CREW_KEY, {})
    later = RS.search(Service(cfg, store=st), cfg, data, NOW + 2 * H)
    back = {f["label"].split(" | ")[0] for f in later["frozen"]} & refuted
    assert back and not {f["id"] for f in later["frozen"]} & {s["id"] for s in before}


def test_the_search_tells_the_freeze_when_its_rules_are_written(env, monkeypatch):
    """The search hands its START time to the freeze (its rules are tested forward from there), and its lab runs in
    between. Each record also says when it was written (`stored_at`: the start and what the search took), so a run
    of old code that began while the lab ran is not taken to have read a rule that was not stored yet."""
    from snipetech.analysis import paper
    from snipetech.service import Service
    from tests.test_lab import NOW as TAPE_END
    from tests.test_lab import whale_world

    st, cfg, data = env
    whale_world(st)
    clock = iter([1000.0, 1600.0])  # the search's own clock: ten minutes from its start to its freeze
    monkeypatch.setattr(RS, "_elapsed_clock", lambda: next(clock))
    # the search starts a minute after the tape it reads ends, as on the server (until paper#1 of the audit of 22 Nov
    # it started at this file's NOW, 6 Nov, on a tape that ran on to today, and its rules were tested from there)
    start = TAPE_END + 60
    RS.search(Service(cfg, store=st), cfg, data, start)
    frozen = st.coverage("paper_strategies")["strategies"]
    assert frozen and all((s["from_ts"], s[paper.STORED_AT]) == (start, start + 600) for s in frozen)


def test_the_search_reads_only_the_newest_tape_so_its_cost_stays_flat(env):
    """The tape keeps growing for weeks; a search over all of it would run longer every day and hold the lab lock
    (and the qualify lab behind it) for hours. It reads the newest SEARCH_TAPE_H hours only."""
    st, _cfg, _ = env
    st.set_coverage("tape", {"spans": [[NOW - 10 * 24 * H, NOW - 9 * 24 * H], [NOW - 100 * H, NOW]]})
    window = RS.recent_tape(st, 72)
    assert window.tape_spans() == [(NOW - 72 * H, NOW)]
    assert window.labels() == st.labels() and window.launch("x") is None  # everything else reads the store itself
    st.set_coverage("tape", {"spans": [[NOW - 10 * H, NOW]]})
    assert RS.recent_tape(st, 72).tape_spans() == [(NOW - 10 * H, NOW)]


def _digest_world(st, data):
    _pipeline(st)
    for i, (status, n, mean, lower) in enumerate([("qualified", 40, 0.017, 0.004), ("candidate", 54, 0.006, 0.0002),
                                                  ("retired", 25, -0.01, -0.02)]):  # fmt: skip
        st.upsert_candidate(W[5 + i], "coinfirst", {}, NOW - 2 * H)
        _verdict(st, W[5 + i], NOW - H, status, n=n, mean=mean, lower=lower, next_review=NOW + 20 * H, score=lower)
    st.set_coverage(RS.SEARCH_KEY, {
        "ts": NOW - 2 * H, "landing": "+6", "tape_hours": 52.0, "moments": 300_000, "frozen": [],
        "strategies": [{"trigger": "a tracked wallet's first buy >= 1 SOL", "exit": "SL-15% hold60s", "n": 800,
                        "mean": -0.003, "ev_lower": -0.006, "win_rate": 0.2}],
        "wallets": []})  # fmt: skip
    st.set_coverage("book:last_run", {"ts": NOW - 300, "dry": False, "kill_reason": None, "actions": {}, "ranked": 0,
                                      "best": {"wallet": W[8], "score": 0.0013}})  # fmt: skip
    metas = [_meta(["qualify", "run", "--max", "300"], NOW - 4 * H), _meta(["research", "search"], NOW - 3 * H),
             _meta(["paper", "run"], NOW - H), _meta(["paper", "run"], NOW - 2 * H),
             _meta(["discover", "run"], NOW - 5 * H, exit_code=1), _meta(["measure", "run"], NOW - 60),
             _meta(["research", "next"], NOW - 900), _meta(["lab", "--latency", "0", "--position", "+6"], NOW - 5 * H),
             _meta(["oktech", "guard"], NOW - 2 * H, running=True), _meta(["lab", "--by-wallet"], NOW - 9 * H)]  # fmt: skip
    return OperatorPaths(data).ensure(), metas


def test_the_digest_says_what_ran_what_was_checked_the_best_wallets_and_why_the_book_waits(env):
    st, cfg, data = env
    paths, metas = _digest_world(st, data)
    (paths.root / "BOOK_ON").write_text("{}")
    text = RS.digest_text(st, cfg, paths, NOW, NOW - 6 * H, metas)
    assert len(text) <= RS.MAX_CHARS
    assert "wallet checks once" in text and "strategy search once" in text and "forward paper test twice" in text
    assert "wallet discovery failed" in text  # a failure is said, not hidden
    assert "lab once" in text and "--latency" not in text  # research started by hand counts, in its own name
    assert "measure run" not in text and "research next" not in text and "guard" not in text  # not research
    assert "Wallets checked: 4" in text and "2 passed every check" in text and "1 dropped" in text
    assert "2 wallets never checked" in text and "1 due for a re-check" in text
    assert W[3][:6] in text and "+0.0170" in text and "+0.0040" in text and "on 40 of its buys" in text
    assert W[7][:6] not in text  # dropped wallets are not "best"
    assert "first buyers of runners 3" in text  # sources in words
    assert "Strategy search at +6" in text and "-0.0030" in text
    assert "Book: on but not trading" in text and "0.005" in text and W[8][:6] in text
    assert "Next:" in text


def test_the_digest_says_what_was_learned_and_what_is_tested_next(env):
    """Every six hours the owner also reads what the agents learned since the last digest and the ideas they test
    next; an idea that needs money or a change outside the bounds says it waits for the owner's yes."""
    from snipetech.operator import learning

    st, cfg, data = env
    paths, metas = _digest_world(st, data)
    (paths.root / "BOOK_ON").write_text("{}")
    learning.add_lesson(paths, "an older lesson", "e", 2, source="analyst", now=NOW - 8 * H)
    learning.add_lesson(paths, "Crowded leaders lose at our landing", "4 of 5 losses landed 2-4 behind", 5,
                        source="postmortem", now=NOW - 2 * H)  # fmt: skip
    learning.upsert_idea(paths, {"title": "Copy 9WzD live at 0.1 SOL", "why": "+0.02 a trade on 40 paper trades",
                                 "test": "a 0.1 SOL live measure over 20 copies", "expected": "+0.01 SOL a trade",
                                 "kind": "live-test", "priority": 5}, source="analyst", now=NOW - H)  # fmt: skip
    learning.upsert_idea(paths, {"title": "Re-qualify the top 10 at +9", "why": "crowded landings", "test": "a lab at +9",
                                 "expected": "fewer losers copied", "kind": "research"}, source="analyst", now=NOW - H)  # fmt: skip
    text = RS.digest_text(st, cfg, paths, NOW, NOW - 6 * H, metas + [_meta(["strategist", "run"], NOW - 4 * H)])
    assert len(text) <= RS.MAX_CHARS and "Next:" in text
    assert "strategist once" in text and "weekly" not in text  # it runs every day now
    assert "What it learned since 09:00 UTC:\n- Crowded leaders lose at our landing (5 cases)\n" in text
    assert "older lesson" not in text  # learned before this digest's window
    assert "Testing next:\n- Copy 9WzD live at 0.1 SOL (needs your yes)\n- Re-qualify the top 10 at +9" in text
    assert text.index("Book:") < text.index("What it learned") < text.index("Testing next:")
    quiet = RS.digest_text(st, cfg, OperatorPaths(data / "elsewhere").ensure(), NOW, NOW - 6 * H, metas)
    assert "What it learned: nothing new since 09:00 UTC" in quiet and "Testing next: no open ideas yet" in quiet


def test_a_full_digest_still_ends_with_what_was_learned(env):
    """The learning lines come last: a busy six hours (three long lessons, three long ideas) must not cut them off."""
    from snipetech.operator import learning

    st, cfg, data = env
    paths, metas = _digest_world(st, data)
    for i in range(4):
        learning.add_lesson(paths, f"lesson {i} " + "about crowded landings " * 12, "evidence " * 40, 9, source="analyst",
                            now=NOW - H + i)  # fmt: skip
        learning.upsert_idea(paths, {"title": f"idea {i} " + "copy floor " * 10, "why": "w", "test": "t", "expected": "e",
                                     "kind": "research"}, source="analyst", now=NOW - H)  # fmt: skip
    text = RS.digest_text(st, cfg, paths, NOW, NOW - 6 * H, metas)
    assert len(text) <= RS.MAX_CHARS and not text.endswith("…")
    assert "- and 1 more in operator/lessons.md" in text and text.splitlines()[-1].startswith("- idea 2 copy floor")


def test_with_the_timers_on_the_digest_reads_what_ran_from_the_store(env):
    """systemd runs qualify and discovery without a job file: the digest still says they ran, from what they wrote; a
    wallet checked without any trade on our tape is said apart from the ones measured; when nothing can start, it says
    what waits and until when."""
    st, cfg, data = env
    paths = OperatorPaths(data).ensure()
    st.upsert_candidate(W[0], "coinfirst", {}, NOW - 2 * H)
    _verdict(st, W[0], NOW - H, "candidate", n=0, next_review=NOW + 71 * H, reasons=["no tape data"])
    st.upsert_candidate(W[1], "tape", {}, NOW - 2 * H)
    _verdict(st, W[1], NOW - H, "candidate", n=8, mean=0.002, lower=-0.001, next_review=NOW + 71 * H)
    st.set_coverage("qualify:last_lab", {"ts": NOW - H, "wallets": 2})
    st.set_coverage(RS.SEARCH_KEY, {"ts": NOW - 30 * H})
    text = RS.digest_text(st, cfg, paths, NOW, NOW - 6 * H, [_meta(["research", "search"], NOW - 3 * H, running=True)])
    assert "Ran: strategy search once, wallet checks, wallet discovery" in text
    assert "Wallets checked: 2 (2 need more evidence; 1 of them not yet trading on our tape)" in text
    assert "Next: nothing to start yet (no wallet waits for a check; strategy search already running" in text


def test_the_book_line_says_why_it_is_or_is_not_trading(env):
    st, cfg, data = env
    paths = OperatorPaths(data).ensure()
    assert "off" in RS.book_reason(st, cfg, paths) and "/book on" in RS.book_reason(st, cfg, paths)
    (paths.root / "BOOK_ON").write_text("{}")
    assert "has not run" in RS.book_reason(st, cfg, paths)
    st.set_coverage("book:last_run", {"ts": NOW, "kill_reason": "equity 2.1 below the 3 SOL floor", "ranked": 0})
    assert "halted" in RS.book_reason(st, cfg, paths) and "2.1" in RS.book_reason(st, cfg, paths)
    st.set_coverage("book:last_run", {"ts": NOW, "kill_reason": None, "ranked": 2, "dry": False, "actions": {}})
    assert "copying 2 wallet" in RS.book_reason(st, cfg, paths)
    # 19 Nov (a review): while no sniper can be made the digest went on saying "copying 2 wallet(s)" with nothing
    # armed. It says how many qualify and that none is armed, and leaves the wallet out (the owner's rule of 9 Nov:
    # what is in the wallet is never reported); /book status, the owner's own question, says why
    from snipetech.book.state import LAST_RUN_KEY, last_run_line

    rec = st.coverage(LAST_RUN_KEY)
    st.set_coverage(LAST_RUN_KEY, rec | {"waiting": 2, "waiting_fill": 0.2, "armed": 0})
    words = RS.book_reason(st, cfg, paths)
    assert "2 wallet(s) qualify" in words and "none armed" in words and "copying" not in words
    assert "SOL" not in words and "wallet cannot" not in words
    asked = last_run_line(st)
    assert "none armed" in asked and "cannot pay a 0.2 SOL buy" in asked
    st.set_coverage(LAST_RUN_KEY, rec | {"waiting": 1, "waiting_fill": 0.2, "armed": 1})  # one armed, one waits
    assert "copying 1 wallet(s)" in RS.book_reason(st, cfg, paths)
    st.set_coverage(LAST_RUN_KEY, rec)
    paths.stop_flag.write_text("x")
    assert "/stop" in RS.book_reason(st, cfg, paths)


def test_the_book_line_says_the_copy_list_books_nobody_while_a_setting_is_not_set(env):
    """With [book] source copylist and its floor or fill not a positive number the book books nobody: the digest says
    so and names the setting, never "copying 2 wallet(s)". Verdict mode never reads either."""
    st, cfg, data = env
    paths = OperatorPaths(data).ensure()
    (paths.root / "BOOK_ON").write_text("{}")
    st.set_coverage("book:last_run", {"ts": NOW, "kill_reason": None, "ranked": 2, "dry": False,
                                      "actions": {"skip": 2}, "list_day": "2026-11-06"})  # fmt: skip
    cfg.book.source, cfg.book.copylist_min_leader_sol = "copylist", 0.0
    assert RS.book_reason(st, cfg, paths) == "Book: on but not trading: no copy list floor is set."
    cfg.book.copylist_min_leader_sol, cfg.book.copylist_fill_sol = 0.95, 0.0
    assert RS.book_reason(st, cfg, paths) == "Book: on but not trading: no copy list fill is set."
    cfg.book.copylist_fill_sol = 0.2
    assert "copying 2 wallet" in RS.book_reason(st, cfg, paths)
    cfg.book.source, cfg.book.copylist_min_leader_sol = "verdicts", 0.0
    assert "copying 2 wallet" in RS.book_reason(st, cfg, paths)


def test_the_digest_goes_by_telegram_and_its_window_moves_only_after_a_send(env):
    from snipetech.operator.notify import Notifier

    st, cfg, data = env
    paths, metas = _digest_world(st, data)
    sent = []
    ok = Notifier("token", 42, post=lambda url, body: sent.append(body["text"]))
    out = RS.send_digest(st, cfg, paths, NOW, metas, notifier=ok)
    assert out["sent"] and sent == [out["text"]] and st.coverage(RS.DIGEST_KEY)["ts"] == NOW

    def down(url, body):
        raise RuntimeError("telegram down")

    later = NOW + 6 * H
    out = RS.send_digest(st, cfg, paths, later, metas, notifier=Notifier("token", 42, post=down, log=lambda m: None))
    assert not out["sent"] and st.coverage(RS.DIGEST_KEY)["ts"] == NOW  # the next one covers this window too
    assert "15:00-21:00" in out["text"]
    out = RS.send_digest(st, cfg, paths, later, metas, notifier=ok, dry_run=True)
    assert not out["sent"] and len(sent) == 1 and st.coverage(RS.DIGEST_KEY)["ts"] == NOW
    out = RS.send_digest(st, cfg, paths, later, metas, notifier=Notifier(None, None))
    assert not out["sent"] and st.coverage(RS.DIGEST_KEY)["ts"] == later  # nowhere to send: printed to its job log


def test_the_research_command_is_registered_and_allowed_on_the_job_runner():
    from snipetech import ops as O
    from snipetech.cli import build_parser

    for action in ("next", "search", "digest", "backlog"):
        assert build_parser().parse_args(["research", action]).action == action
    assert build_parser().parse_args(["research", "next", "--dry-run"]).dry_run
    assert "research" in O.ALLOWED


def test_research_next_dry_run_from_the_command_line_starts_nothing(env, monkeypatch, capsys):
    from snipetech import ops as O
    from snipetech.cli import main

    st, cfg, _ = env
    _pipeline(st)
    monkeypatch.setattr(RS, "systemd_services", lambda units=None: {u: "inactive" for u in units or ()})
    monkeypatch.setattr(O.Ops, "op_run", lambda self, argv, timeout=0: pytest.fail(f"started {argv}"))
    assert main(["--db", cfg.storage.db_path, "research", "next", "--dry-run"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["would_start"]["unit"] == "qualify" and out["started"] is None


def test_the_strategy_search_never_holds_the_lab_for_hours():
    """On 6 Nov the first search over 72 h of tape held the lab lock for over 77 minutes while the wallet checks the
    book waits for queued behind it. The search reads the newest 24 h and is stopped after 2 hours at most."""
    assert RS.SEARCH_TAPE_H == 24.0 and RS.UNITS["search"]["limit"] <= 2 * 3600


def test_a_job_lost_to_a_deploy_is_retried_soon_but_not_in_a_loop(env):
    # 7 Nov 07:44: a `research search` started at 07:35 died with a deploy ("process gone", no exit code); the 6 h
    # gap between starts would have kept the next search away until 13:35 with nothing to show for the lost one
    st, cfg, _ = env
    units = lambda metas: [o["unit"] for o in RS.plan(RS.measure_backlog(st, cfg, NOW), metas, cfg, NOW)]
    lost = lambda started, ended: _meta(["research", "search"], started, ended=ended, exit_code=None)
    assert "search" not in units([lost(NOW - 40 * 60, NOW - 20 * 60)])  # lost 20 min ago: a short pause first
    assert "search" in units([lost(NOW - 50 * 60, NOW - 40 * 60)])  # lost 40 min ago: run it again
    # lost twice within the back-off: something kills it, not a deploy; wait like a failure
    assert "search" not in units([lost(NOW - 3 * H, NOW - 2 * H), lost(NOW - 50 * 60, NOW - 40 * 60)])
    assert "search" not in units([_meta(["research", "search"], NOW - 50 * 60)])  # a finished one keeps the full gap


def test_the_search_charges_the_measured_cost_of_a_trade(env, monkeypatch):
    # 7 Nov analyst: "the lab mean assumes the old 0.007 SOL round trip; at the measured 0.009 the edge is about zero".
    # The search, and the strategies it freezes into the paper test, charge what the qualify lab charges: the low-bid
    # arm's measured cost of a transaction once enough fills exist (here the last one measured, a week without fills
    # later). The search's record and every strategy it freezes say where that cost came from (review of 7 Nov evening).
    from snipetech.analysis import lab as L
    from snipetech.analysis import paper
    from snipetech.qualify import run as Q
    from snipetech.service import Service
    from tests.test_lab import whale_world

    st, cfg, data = env
    whale_world(st)
    cost = {"per_tx_sol": 0.0047, "per_tx_source": "last measured", "per_tx_measured_at": NOW - 8 * 86400}
    monkeypatch.setattr(Q, "lab_tx_cost_info", lambda store, cfg, arm="control": dict(cost))
    seen = {}
    real_collect, real_freeze = L.collect, paper.freeze

    def collect(*a, **k):
        seen["collect"] = a[5] if len(a) > 5 else k.get("per_tx_sol")
        return real_collect(*a, **k)

    def freeze(*a, **k):
        seen["freeze"] = k.get("per_tx_sol")
        return real_freeze(*a, **k)

    monkeypatch.setattr(L, "collect", collect)
    monkeypatch.setattr(paper, "freeze", freeze)
    out = RS.search(Service(cfg, store=st), cfg, data, NOW)
    assert seen == {"collect": 0.0047, "freeze": 0.0047}
    frozen = st.coverage("paper_strategies")["strategies"]
    assert frozen and all((s["per_tx_sol"], s["per_tx_source"]) == (0.0047, "last measured") for s in frozen)
    assert (out["per_tx_sol"], out["per_tx_source"]) == (0.0047, "last measured")
    assert st.coverage(RS.SEARCH_KEY)["per_tx_source"] == "last measured"
