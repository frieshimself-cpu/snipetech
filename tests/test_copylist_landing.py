"""`snipetech copylist landing`: the verdict of the live copier's landing test, from the measured fills."""

import json

from snipetech import cli
from snipetech.book.copylist import COPYLIST_ARM
from snipetech.copylist.landing import landing_verdict
from snipetech.store import Store


def rows(behind):
    return [
        {"ts": 1000 + i, "sig": f"sig{i}", "wallet_copied": "W" * 8, "trades_behind": b} for i, b in enumerate(behind)
    ]


def test_eight_of_ten_pass():
    out = landing_verdict(rows([0, 1, 1, 2, 0, 1, 3, 0, 1, 1]))
    assert out["verdict"] == "pass"
    assert out["first_or_one_behind"] == 8
    assert out["fills"] == 10 and out["judged"] == 10 and out["unknown"] == 0
    assert out["median_behind"] == 1


def test_six_of_ten_fail():
    out = landing_verdict(rows([0, 1, 1, 2, 0, 1, 3, 0, 5, 6]))
    assert out["verdict"] == "fail"
    assert out["first_or_one_behind"] == 6


def test_nine_fills_wait():
    out = landing_verdict(rows([0] * 9))
    assert out["verdict"] == "waiting"
    assert out["fills"] == 9 and out["first_or_one_behind"] == 9


def test_no_fills_wait():
    out = landing_verdict([])
    assert out["verdict"] == "waiting" and out["fills"] == 0 and out["median_behind"] is None


def test_unknown_place_is_not_landed():
    out = landing_verdict(rows([0] * 7 + [None] * 3))
    assert out["verdict"] == "pass" and out["unknown"] == 3 and out["first_or_one_behind"] == 7
    out = landing_verdict(rows([0] * 6 + [None] * 4))
    assert out["verdict"] == "fail" and out["unknown"] == 4


def test_only_the_first_ten_are_judged():
    out = landing_verdict(rows([0, 0, 0, 0, 0, 0, 5, 5, 5, 5, 0, 0]))
    assert out["verdict"] == "fail"
    assert out["fills"] == 12 and out["judged"] == 10 and len(out["rows"]) == 10


def fill(sig, ts, arm, side, behind, **kw):
    return {"sig": sig, "ts": ts, "slot": 100 + ts, "pos_in_slot": 0, "wallet_copied": "COPIEDWALLET" + sig,
            "side": side, "bid_arm": arm, "trades_behind": behind, **kw}  # fmt: skip


def test_cli_counts_only_copylist_buys_since(tmp_path, capsys):
    db = tmp_path / "t.db"
    s = Store(db)
    for f in [
        fill("early", 500, COPYLIST_ARM, "buy", 0),
        fill("a", 1000, COPYLIST_ARM, "buy", 0),
        fill("b", 1001, COPYLIST_ARM, "buy", 1),
        fill("c", 1002, COPYLIST_ARM, "buy", None),
        fill("ctl", 1003, "control", "buy", 0),
        fill("sold", 1004, COPYLIST_ARM, "sell", 0),
        fill("bad", 1005, COPYLIST_ARM, "failed", 0),
    ]:
        s.put_fill(f)
    s.close()

    def go(*argv, ok=0):
        code = cli.main(["--db", str(db), "copylist", "landing", *argv])
        cap = capsys.readouterr()
        assert code == ok, cap.err
        return cap

    out = json.loads(go("--since", "1000", "--json").out)
    assert out["fills"] == 3 and out["first_or_one_behind"] == 2 and out["unknown"] == 1
    assert out["verdict"] == "waiting"
    assert [r["sig"] for r in out["rows"]] == ["a", "b", "c"]
    # the default starts at the arm's first fill: the early one counts too
    assert json.loads(go("--json").out)["fills"] == 4
    # a date form
    assert json.loads(go("--since", "1970-01-01T00:16", "--json").out)["fills"] == 3  # 00:16 UTC is 960 s
    assert json.loads(go("--since", "1970-01-01T01:00", "--json").out)["fills"] == 0
    text = go("--since", "1000").out
    assert "waiting" in text and "unknown" in text
    assert "--day" in go("--day", "2026-11-20", ok=2).err
    assert "YYYY-MM-DDTHH:MM" in go("--since", "soon", ok=2).err


def test_cli_with_no_copylist_buy_waits(tmp_path, capsys):
    db = tmp_path / "t.db"
    Store(db).close()
    assert cli.main(["--db", str(db), "copylist", "landing", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["verdict"] == "waiting"
