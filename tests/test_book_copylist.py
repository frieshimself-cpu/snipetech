"""The book's reading of the daily copy list: one wallet per trader, today's list else yesterday's, never a broken
file in part; and the config the copy-list source adds."""

import asyncio
import json
import math
from datetime import date, timedelta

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


@pytest.mark.parametrize("copies", ["30", None, True, math.nan, [30]])
def test_book_rows_refuses_copies_that_are_not_a_number(copies):
    """A `copies` that is not a number (or none) is a broken entry, refused by the documented error (ValueError), not
    a TypeError the run would read as something else."""
    entry = {"wallet": "a", "mean": 0.1, "trader": "T"} | ({} if copies is None else {"copies": copies})
    with pytest.raises(ValueError, match="copies"):
        book_rows(_listing(listed=[entry]), 0.95)


def test_book_rows_refuses_a_file_that_holds_another_days_list():
    """The list of 4 Dec in the file of 5 Dec (copied by hand, or a file renamed) is broken: the run would trade an
    older day's list as today's."""
    assert book_rows(_listing("2026-12-05"), 0.95, named_day=date(2026, 12, 5))
    with pytest.raises(ValueError, match="2026-12-04"):
        book_rows(_listing("2026-12-04"), 0.95, named_day=date(2026, 12, 5))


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


# the copy list's own keys added since its first review: the owner's alone, whatever the strategist's overlay says
LATER_OWNER_KEYS = {"book.copylist_stop_after_buys": 10, "book.copylist_min_window_days": 7}


@pytest.mark.parametrize("key, owners", LATER_OWNER_KEYS.items())
def test_the_copy_lists_later_keys_are_owner_only_and_no_overlay_moves_them(tmp_path, key, owners):
    """Each key is owner-only (config.NEVER_TUNABLE_KEYS), and the strategist's overlay leaves the owner's value even
    when the owner's [autotune] bounds list the key."""
    from snipetech.config import _apply_overlay, _get_leaf, _set_leaf

    assert never_tunable(key) is not None, key
    cfg = Config()
    cfg.storage.db_path = str(tmp_path / "snipetech.db")
    _set_leaf(cfg, key, owners)
    cfg.autotune.bounds[key] = {"min": 0, "max": 1000}  # even if someone lists it
    section, leaf = key.split(".", 1)
    (tmp_path / "autotune.toml").write_text(f"[{section}]\n{leaf} = {owners + 1}\n")
    _apply_overlay(cfg)
    assert _get_leaf(cfg, key) == owners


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


# -- a fill's arm from the sniper that copied it, before the fee rule --------------------------------------------------


def _armed_sniper(st, sid, arm, created):
    """A copy sniper of ours on the measure world's copied wallet, named as the book names its snipers (`arm:<arm>`);
    `arm` None: a name with no arm on it (a sniper made by hand)."""
    from tests.test_measure_run import LEAD

    name = f"snipetech copy book {LEAD[:6]} arm:{arm}" if arm else f"snipetech copy x {LEAD[:6]}"
    st.add_oktech_sniper({"id": sid, "external_id": sid, "kind": "copy", "source": LEAD, "name": name,
                          "config_hash": "h", "payload": {"ctbotWallets": [{"address": LEAD}]}, "created_at": created})  # fmt: skip


@pytest.mark.parametrize(
    "source, arms, fee, want",
    [
        pytest.param("copylist", ("copylist",), (1_000_000, 0), "copylist", id="untipped-copylist-buy"),
        pytest.param("verdicts", ("control",), (1_000_000, 0), "control", id="untipped-control-buy"),
        pytest.param("copylist", ("copylist", "control"), (1_000_000, 0), "control", id="two-arms-fee-rule"),
        pytest.param("copylist", (), (1_000_000, 0), "control", id="no-sniper-fee-rule"),
        # a replacement overlaps its predecessor for the minute of grace at either end: one arm, not in doubt
        pytest.param("copylist", ("copylist", "copylist"), (1_000_000, 0), "copylist", id="one-arm-two-snipers"),
        # a follower with no arm on its record (made by hand) could have made the buy: the fee rule decides
        pytest.param("copylist", ("copylist", None), (1_000_000, 0), "control", id="a-follower-without-an-arm"),
        # far above its sniper's arm (a live test at another tip, a sniper changed by hand): no arm's, as before
        pytest.param("verdicts", ("control",), (5_000_000, 30_000_000), "other", id="far-above-the-arm"),
        # verdict mode never files a fill under the copy list's arm (measured_arms): a copylist sniper that outlives
        # the switch has its buys told by the fee rule there, as before
        pytest.param("verdicts", ("copylist",), (1_000_000, 0), "control", id="verdict-mode-copylist-sniper"),
    ],
)
def test_a_buy_takes_the_arm_of_the_sniper_that_copied_it(tmp_path, source, arms, fee, want):
    """OKTech sends a buy now and then without its tip (4 of 39 on 6 Nov, 1 of 12 on 20 Nov). Untipped, a copy list
    buy pays 0.001 + 0, which the fee rule files under control (0.001 + 0.002), and `copylist landing` never counts
    it. The sniper that copied the buy says its arm: when every sniper of ours alive at the buy that follows the
    copied wallet carries one arm on its record, the fill takes it; otherwise the fee rule decides, as before."""
    from snipetech.measure.run import run_measure
    from tests.test_measure_run import NOW, _copy_world, _ensure, _meta, _no_failed, _svc

    svc, st, cfg = _svc(tmp_path)
    try:
        cfg.book.source = source
        for k, arm in enumerate(arms):
            _armed_sniper(st, f"s{k}", arm, created=NOW - 7200)
        sigs = _copy_world(st, coins=2, with_sniper=False)
        metas = {b: _meta(b, priority=fee[0], tip=fee[1]) for b, _ in sigs}
        asyncio.run(run_measure(svc, cfg, NOW, since_ts=NOW - 7200, ensure_meta=_ensure(st, metas),
                                failed_sigs=_no_failed))  # fmt: skip
        assert {st.fill(b)["bid_arm"] for b, _ in sigs} == {want}
    finally:
        st.close()


def test_a_buy_read_off_the_chain_takes_the_arm_of_the_sniper_that_copied_it():
    """A buy of ours the tape does not hold is read off the chain (measure/run._chain_row): the copied wallet its
    landing names says which sniper copied it, so an untipped copy list buy is the copy list's there too."""
    from snipetech.measure.run import _chain_row
    from tests.test_measure_run import LEAD, ME, NOW

    rows = [{"wallets": {LEAD}, "created_at": NOW - 7200, "removed_at": None, "id": "s0",
             "name": f"snipetech copy book {LEAD[:6]} arm:copylist", "payload": {}}]  # fmt: skip
    fill = {"sig": "S1", "ts": NOW - 3600, "slot": 1, "wallet": ME, "mint": "M", "side": "buy", "sol": 0.2,
            "tokens": 1.0, "priority_lamports": 1_000_000, "tip_lamports": 0, "cu_limit": None, "cu_used": None,
            "landing_service": None}  # fmt: skip
    landing = {"venue": "pump", "leader_buy": True, "leader": LEAD, "place": 0, "price_gap_pct": 0.0,
               "pack_ahead": [], "blocks_after": 0, "buyers_ahead": [], "highest_bid_ahead_sol": None,
               "median_bid_ahead_sol": None, "verdict": "first"}  # fmt: skip
    cfg = Config()
    cfg.book.source = "copylist"
    assert _chain_row(fill, landing, measured_arms(cfg.book), rows)["bid_arm"] == "copylist"
    assert _chain_row(fill, landing, measured_arms(cfg.book), [])["bid_arm"] == "control"  # no record: the fee rule


def test_a_buy_the_chain_places_after_the_tape_takes_the_arm_of_the_sniper_that_copied_it(tmp_path):
    """A buy on the tape whose copied buy the tape missed is filed by the fee rule first (no copied wallet yet), then
    placed from the chain (measure/run's pass over the unplaced buys): the copied wallet the chain names says its arm
    then, so an untipped copy list buy is the copy list's here too."""
    from snipetech.measure.run import run_measure
    from snipetech.service import Service
    from snipetech.solana.txmeta import TxMeta
    from snipetech.store import Store
    from tests.chain import Chain, swap
    from tests.synth import Market, addr
    from tests.test_chain_landing import S
    from tests.test_measure_chain import T0

    lead, me = addr("arm-gap-lead"), addr("arm-gap-me")
    chain = Chain(t0=T0 + 240, slot0=S)
    st = Store(tmp_path / "t.db")
    cfg = Config()
    cfg.storage.db_path = str(tmp_path / "t.db")
    cfg.operator.wallet = me
    cfg.book.source = "copylist"
    svc = Service(cfg, store=st)
    svc._rpc = chain
    try:
        st.add_oktech_sniper({"id": "cs2", "external_id": "cs2", "kind": "copy", "source": lead,
                              "name": f"snipetech copy book {lead[:6]} arm:copylist", "config_hash": "h",
                              "payload": {"ctbotWallets": [{"address": lead}]}, "created_at": T0 - 600})  # fmt: skip
        m = Market(st, addr("arm-gap-coin"), addr("arm-gap-dev"), chain.ts(S) - 2, S - 5)
        m.buy(m.deployer, 1.0, 0)
        mine = m.buy(me, 0.2, 5)
        m.commit()
        chain.put(S, swap("arm-gap-lead", lead, m.mint, tokens=3_000_000_000, sol=3.0, priority=0.002))
        ours = swap("arm-gap-ours", me, m.mint, tokens=190_000_000, sol=0.2, priority=0.001)  # no tip
        ours["transaction"]["signatures"] = [mine.sig]
        chain.put(S, ours)
        st.add_tx_meta([TxMeta(sig=mine.sig, slot=S, block_time=0, version=0, fee_payer=me, signers=[me],
                               n_signatures=1, fee=1_005_000, priority_lamports=1_000_000, cu_limit=100_000,
                               cu_price=1, cu_consumed=60_000, tips=[])])  # fmt: skip
        out = asyncio.run(run_measure(svc, cfg, chain.ts(S) + 60, since_ts=T0, move_cursor=False))
        buy = st.fill(mine.sig)
        assert out["from_chain"]["placed"] == 1
        assert buy["landing_src"] == "chain" and buy["wallet_copied"] == lead
        assert buy["bid_arm"] == "copylist"
    finally:
        st.close()


# -- only a list chosen from a whole window is traded -------------------------------------------------------------------

RULE_7D10 = {"name": "7d10", "window": 7, "nmin": 20, "mmin": 0.1}
NO_WINDOW = "it does not say which days it was chosen from"


def _days(n, before="2026-12-05"):
    end = date.fromisoformat(before)
    return [(end - timedelta(days=i)).isoformat() for i in range(n, 0, -1)]


@pytest.mark.parametrize(
    "rule, found, partial, min_days, short",
    [
        pytest.param(RULE_7D10, _days(7), [], 7, None, id="seven-of-seven"),
        pytest.param(RULE_7D10, _days(6), [], 7, "it was chosen from 6 of 7 days", id="six-of-seven"),
        # a partial day (a hole in the recorder's day) is a day found
        pytest.param(RULE_7D10, _days(7), _days(2), 7, None, id="partial-days-count-as-found"),
        pytest.param(RULE_7D10, _days(5), [], 5, None, id="the-owners-five-days"),
        pytest.param({**RULE_7D10, "window": 3}, _days(3), [], 7, None, id="a-three-day-rule"),
        pytest.param(RULE_7D10, [*_days(6), _days(6)[0]], [], 7, "it was chosen from 6 of 7 days", id="a-day-twice"),
        pytest.param(None, _days(7), [], 7, NO_WINDOW, id="no-rule"),
        pytest.param({**RULE_7D10, "window": "7"}, _days(7), [], 7, NO_WINDOW, id="a-window-that-is-no-number"),
        pytest.param({**RULE_7D10, "window": True}, _days(7), [], 7, NO_WINDOW, id="a-window-that-is-a-flag"),
        pytest.param(RULE_7D10, None, [], 7, NO_WINDOW, id="no-days"),
    ],
)
def test_a_list_is_traded_only_when_chosen_from_its_whole_window(rule, found, partial, min_days, short):
    """A list is traded only when its days found (`window_days.found`) hold at least min(its rule's window, [book]
    copylist_min_window_days) days; one that does not say its window is not whole."""
    from snipetech.book.copylist import window_short

    listing = _listing()
    if rule is not None:
        listing["rule"] = rule
    if found is not None:
        listing["window_days"] = {"found": found, "missing": [], "partial": [{"day": d} for d in partial]}
    assert window_short(listing, min_days) == short


def test_the_window_key_defaults_to_seven_days():
    assert BookConfig().copylist_min_window_days == 7
