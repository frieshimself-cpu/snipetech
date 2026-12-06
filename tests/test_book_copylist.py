"""The book's reading of the daily copy list: one wallet per trader, today's list else yesterday's, never a broken
file in part; and the config the copy-list source adds."""

import asyncio
import json
import math
from datetime import date

import pytest

from snipetech.book.copylist import (
    COPYLIST_ARM,
    COPYLIST_EXIT_PARAMS,
    book_rows,
    latest_listing,
    measured_arms,
    trader_links,
)
from snipetech.config import BookConfig, Config, never_tunable
from snipetech.oktech import validate_exit


def _listing(day="2026-12-05", listed=None):
    if listed is None:
        listed = [
            {"wallet": "a", "copies": 30, "mean": 0.20, "trader": "T1"},
            {"wallet": "b", "copies": 40, "mean": 0.15, "trader": "T1"},
            {"wallet": "c", "copies": 25, "mean": 0.30, "trader": "T2"},
        ]
    return {"day": day, "listed": listed}


def test_book_rows_one_wallet_per_trader():
    rows = book_rows(_listing(), 0.95)
    assert [r["wallet"] for r in rows] == ["c", "b"]
    assert rows[1] == {"wallet": "b", "score": 0.15, "trader": "T1", "copies": 40, "copy_plan": rows[1]["copy_plan"]}


def test_book_rows_tie_goes_to_smallest_address():
    for order in (("x2", "x1"), ("x1", "x2")):
        listed = [{"wallet": w, "copies": 30, "mean": 0.1, "trader": "T"} for w in order]
        assert [r["wallet"] for r in book_rows(_listing(listed=listed), 0.95)] == ["x1"]


def test_book_rows_missing_trader_is_the_wallet_itself():
    (row,) = book_rows(_listing(listed=[{"wallet": "solo", "copies": 3, "mean": 0.1}]), 0.95)
    assert row["trader"] == "solo"


def test_book_rows_copy_plan():
    (row, *_) = book_rows(_listing("2026-12-05"), 0.95)
    assert row["copy_plan"] == {"min_leader_sol": 0.95, "lab_version": 20261205, "list_day": "2026-12-05"}


def test_book_rows_refuses_a_broken_entry():
    with pytest.raises(ValueError):
        book_rows(_listing(listed=[{"copies": 3, "mean": 0.1}]), 0.95)
    with pytest.raises(ValueError):
        book_rows(_listing(listed=[{"wallet": "a", "copies": 3, "mean": math.nan}]), 0.95)
    for bad in (math.inf, "0.1", True):
        with pytest.raises(ValueError):
            book_rows(_listing(listed=[{"wallet": "a", "copies": 3, "mean": bad}]), 0.95)
    with pytest.raises(ValueError):
        book_rows({"listed": []}, 0.95)  # no day


def _write(folder, day, text):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"list_{day}.json").write_text(text)


def test_latest_listing_today_else_yesterday(tmp_path):
    folder = tmp_path / "copylist"
    today = date(2026, 12, 5)
    assert latest_listing(folder, today) is None  # no folder
    _write(folder, "2026-12-03", json.dumps(_listing("2026-12-03")))
    assert latest_listing(folder, today) is None  # two days old
    _write(folder, "2026-12-04", json.dumps(_listing("2026-12-04")))
    day, listing = latest_listing(folder, today)
    assert day == date(2026, 12, 4) and listing["day"] == "2026-12-04"
    _write(folder, "2026-12-05", json.dumps(_listing("2026-12-05")))
    day, listing = latest_listing(folder, today)
    assert day == today and listing["day"] == "2026-12-05"


def test_latest_listing_broken_newest_gives_none(tmp_path):
    folder = tmp_path / "copylist"
    _write(folder, "2026-12-04", json.dumps(_listing("2026-12-04")))
    _write(folder, "2026-12-05", "not json")
    assert latest_listing(folder, date(2026, 12, 5)) is None
    _write(folder, "2026-12-05", json.dumps({"day": "2026-12-05", "listed": "no"}))
    assert latest_listing(folder, date(2026, 12, 5)) is None
    _write(folder, "2026-12-05", json.dumps([1]))
    assert latest_listing(folder, date(2026, 12, 5)) is None


def test_latest_listing_a_file_holding_null_gives_none(tmp_path):
    """A file that exists is the newest list whatever it holds: one that is not a listing gives None, JSON null among
    them, so nothing is traded and yesterday's good list is never read past it."""
    folder = tmp_path / "copylist"
    _write(folder, "2026-12-04", json.dumps(_listing("2026-12-04")))
    _write(folder, "2026-12-05", "null")
    assert latest_listing(folder, date(2026, 12, 5)) is None


def test_trader_links():
    listed = [
        {"wallet": "a", "copies": 30, "mean": 0.2, "trader": "T1"},
        {"wallet": "b", "copies": 40, "mean": 0.15, "trader": "T1"},
        {"wallet": "c", "copies": 25, "mean": 0.3, "trader": "T2"},
    ]
    assert trader_links(_listing(listed=listed)) == {"a": ["b"], "b": ["a"]}


def test_copylist_exit_passes_validate_exit():
    assert validate_exit(COPYLIST_EXIT_PARAMS) == []
    assert validate_exit(COPYLIST_EXIT_PARAMS, Config()) == []


def test_book_config_copylist_defaults():
    """At most 40 traders at once: OKTech runs at most 40 snipers a key at once (40 running of 200 tasks)."""
    b = BookConfig()
    assert b.source == "verdicts" and Config().book.source == "verdicts"
    assert (b.copylist_fill_sol, b.copylist_min_leader_sol, b.copylist_max_traders) == (0.2, 0.95, 40)
    assert COPYLIST_ARM == "copylist" and b.bid_arms["copylist"] == {"priority": 0.001, "tip": 0.009}


def test_copylist_settings_load_from_toml(tmp_path):
    p = tmp_path / "snipetech.toml"
    p.write_text('[book]\nsource = "copylist"\ncopylist_fill_sol = 1.0\n')
    cfg = Config.load(p)
    assert cfg.book.source == "copylist" and cfg.book.copylist_fill_sol == 1.0


def test_copylist_keys_are_owner_only():
    for key in ("book.source", "book.copylist_fill_sol", "book.copylist_min_leader_sol", "book.copylist_max_traders",
                "book.bid_arms.copylist.tip", "book.bid_arms.copylist.retired", "book.bid_arms.copylist.priority"):  # fmt: skip
        assert never_tunable(key) is not None, key


def test_verdict_mode_never_hands_out_or_notes_the_copylist_arm():
    from snipetech.book.policy import BookInputs, plan_book, usable_arms

    cfg = Config()
    cfg.book.explore_share = 0.5
    cfg.book.fill_max_sol = 2.0
    assert COPYLIST_ARM not in usable_arms(cfg.book)
    qualified = [{"wallet": f"W{i}", "status": "qualified", "score": 0.03 - i * 0.001, "n_tape": 30,
                  "lower_sol": 0.03 - i * 0.001} for i in range(6)]  # fmt: skip
    plan = plan_book(BookInputs(equity_sol=10.0, day_realised_sol=0.0, day_risk_used_sol=0.0, qualified=qualified,
                                live={}, bid_model={}, snipers=[], holdings=[], now=1_793_923_200), cfg.book)  # fmt: skip
    assert plan.actions and {a.arm for a in plan.actions if a.kind == "create"} <= {"control"}
    assert not any("copylist" in n for n in plan.notes)


def test_copylist_fills_never_set_the_measured_landing(tmp_path):
    from snipetech.measure.run import run_measure
    from tests.test_measure_run import NOW, _copy_world, _ensure, _meta, _no_failed, _svc

    svc, st, cfg = _svc(tmp_path)
    try:
        cfg.measure.min_arm_fills = 2
        cfg.book.source = "copylist"  # the book that runs the copy list files its fills under that arm
        sigs = _copy_world(st, coins=5)
        metas = {b: _meta(b) for b, _ in sigs[:2]}  # the control bid: 2 fills
        metas |= {b: _meta(b, priority=1_000_000, tip=9_000_000) for b, _ in sigs[2:]}  # the copy list's bid: 3 fills
        out = asyncio.run(run_measure(svc, cfg, NOW, since_ts=NOW - 7200, ensure_meta=_ensure(st, metas),
                                      failed_sigs=_no_failed))  # fmt: skip
        assert out["arms"]["copylist"]["n"] == 3 and out["arms"]["control"]["n"] == 2
        assert st.coverage("measure:landing_pos")["arm"] == "control"
    finally:
        st.close()


def test_latest_listing_unreadable_file_gives_none(tmp_path):
    folder = tmp_path / "copylist"
    (folder / "list_2026-12-05.json").mkdir(parents=True)  # a directory where the file should be
    assert latest_listing(folder, date(2026, 12, 5)) is None


def test_trader_links_refuses_an_entry_without_a_wallet():
    with pytest.raises(ValueError):
        trader_links(_listing(listed=[{"copies": 3, "mean": 0.1, "trader": "T"}]))
    with pytest.raises(ValueError):  # in any of several listings
        trader_links(_listing(), _listing(listed=[{"copies": 3, "mean": 0.1, "trader": "T"}]))


def _entry(wallet, trader):
    return {"wallet": wallet, "copies": 30, "mean": 0.2, "trader": trader}


def test_trader_links_one_listing_is_as_before():
    """One listing given alone, or given twice: the same links as the one-listing call always gave."""
    assert trader_links(_listing()) == {"a": ["b"], "b": ["a"]}
    assert trader_links(_listing(), _listing()) == {"a": ["b"], "b": ["a"]}
    assert trader_links(_listing(listed=[_entry("a", "T1"), _entry("c", "T2")])) == {}


def test_trader_links_the_same_trader_on_two_days_links_its_wallets():
    """Yesterday's list chose a for trader T, today's chooses b: a and b are one trader, so a's sniper and b's are
    never two snipers on one trader's signal."""
    yesterday = _listing("2026-12-04", [_entry("a", "T"), _entry("c", "U")])
    today = _listing("2026-12-05", [_entry("b", "T"), _entry("d", "V")])
    assert trader_links(today, yesterday) == {"b": ["a"], "a": ["b"]}


def test_trader_links_a_wallet_on_both_days_under_two_ids_joins_the_groups():
    """The list's trader ids are only the grouping of their own day: a wallet listed on both days under two ids joins
    the two days' groups into one trader, and every wallet of it maps to all the others (in the order first listed)."""
    yesterday = _listing("2026-12-04", [_entry("a", "T1"), _entry("b", "T1"), _entry("z", "T9")])
    today = _listing("2026-12-05", [_entry("b", "T7"), _entry("c", "T7"), _entry("y", "T8")])
    assert trader_links(today, yesterday) == {"b": ["c", "a"], "c": ["b", "a"], "a": ["b", "c"]}
    # the same trader id on two days is one trader even with no wallet in common, and joins through a shared wallet
    third = _listing("2026-12-03", [_entry("x", "T8")])
    assert trader_links(today, yesterday, third) == {"b": ["c", "a"], "c": ["b", "a"], "a": ["b", "c"],
                                                    "y": ["x"], "x": ["y"]}  # fmt: skip


def test_bid_at_minimum_ignores_the_copylist_arm_in_verdict_mode():
    from snipetech.measure.attribution import _bid_at_minimum

    cfg = Config()
    cfg.book.explore_share = 0.5
    assert (
        _bid_at_minimum(cfg, tip_only=False) is True
    )  # control is at the minimum; the copy list's 0.009 tip is no lever


def test_measured_arms_holds_the_copylist_arm_only_in_copylist_mode():
    from snipetech.measure.classify import OTHER_BID, arm_from_fee

    cfg = Config()
    assert "copylist" not in measured_arms(cfg.book) and set(measured_arms(cfg.book)) == {"control", "paid"}
    assert arm_from_fee(1_000_000, 9_000_000, measured_arms(cfg.book)) == OTHER_BID
    cfg.book.source = "copylist"
    assert "copylist" in measured_arms(cfg.book)
    assert arm_from_fee(1_000_000, 9_000_000, measured_arms(cfg.book)) == "copylist"


@pytest.mark.parametrize("source, arm", [("verdicts", "other"), ("copylist", "copylist")])
def test_a_buy_at_the_copylist_bid_is_filed_by_the_book_source(tmp_path, source, arm):
    from snipetech.measure.run import run_measure
    from tests.test_measure_run import NOW, _copy_world, _ensure, _meta, _no_failed, _svc

    svc, st, cfg = _svc(tmp_path)
    try:
        cfg.book.source = source
        sigs = _copy_world(st, coins=2)
        metas = {b: _meta(b, priority=1_000_000, tip=9_000_000) for b, _ in sigs}
        out = asyncio.run(run_measure(svc, cfg, NOW, since_ts=NOW - 7200, ensure_meta=_ensure(st, metas),
                                      failed_sigs=_no_failed))  # fmt: skip
        assert out["arms"][arm]["n"] == 2
        assert {st.fill(b)["bid_arm"] for b, _ in sigs} == {arm}
    finally:
        st.close()
