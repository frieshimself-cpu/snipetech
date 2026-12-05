"""`snipetech copylist daily`, the hourly unit's run: it builds the last days still missing from the tape's copy, writes
today's list and papers the days built (the fixture slice written as a tape: its day is 20 Nov 2026)."""

import json
from datetime import UTC, date, datetime

import pytest

from snipetech import cli
from snipetech.copylist import store

from .copylist_tape import FIX, tape_from_vendor, trade, write_tape

DAY = date(2026, 11, 20)
DAY0 = int(datetime(2026, 11, 20, tzinfo=UTC).timestamp())
NEED = DAY0 + 25 * 3600  # a build of DAY reads the tape up to 21 Nov 01:00
LATER = trade(1, 471950000, 0, mint="Later", ts=NEED)  # the copy's last trade, at 21 Nov 01:00 sharp


@pytest.fixture
def env(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    return {"db": str(data / "snipetech.db"), "ro": data / "snipetech.ro.db", "root": data / "copylist", "data": data}


def tape(path, *extra):
    """The fixture day written as a tape at `path`, with `extra` trades (the copy's last trades, past the day)."""
    return tape_from_vendor(path, [FIX / "pfd_slice.parquet"], [FIX / "amm_slice.parquet"], list(extra))


def clock(monkeypatch, *days) -> list:
    """A fake clock: each reading of the date gives the next of `days`. Returns the readings made."""
    left, readings = iter(days), []

    def today():
        readings.append(next(left))
        return readings[-1]

    monkeypatch.setattr(cli, "_copylist_today", today)
    return readings


def daily(env, capsys, *more, ok=0):
    code = cli.main(["--db", env["db"], "copylist", "daily", *more, "--json"])
    cap = capsys.readouterr()
    assert code == ok, cap.err
    return json.loads(cap.out)


def test_daily_builds_yesterday_lists_today_and_papers_it(env, capsys, monkeypatch):
    """On a copy that covers D (yesterday), daily builds D as `copylist build --day D --source tape` does, writes
    today's list with the default rule and papers D. The days before D in the catch-up range are not on this copy: each
    is refused with its reason and tried again the next hour. The date is read once: a clock that moves between
    readings cannot make the list's day differ from the built day + 1. A second run has nothing to build, list or
    paper."""
    tape(env["ro"], LATER)
    readings = clock(monkeypatch, date(2026, 11, 21), date(2026, 11, 22), date(2026, 11, 23))
    out = daily(env, capsys)
    assert readings == [date(2026, 11, 21)]
    assert set(out) == {"today", "built", "refused", "listed", "papered"}
    assert (out["today"], out["built"], out["listed"], out["papered"]) == (
        "2026-11-21",
        ["2026-11-20"],
        "2026-11-21",
        ["2026-11-20"],
    )
    assert [r["day"] for r in out["refused"]] == ["2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19"]
    assert all("86400 s" in r["reason"] and "coverage" in r["reason"] for r in out["refused"])
    root = env["root"]
    built = store.read_copies(root, DAY)
    lst = store.read_json(root, "list", date(2026, 11, 21))
    assert lst["rule"]["name"] == "7d10" and lst["window_days"]["found"] == ["2026-11-20"]
    paper = store.read_json(root, "paper", DAY)
    assert paper["day"] == "2026-11-20" and paper["coverage"]["uncovered_secs"] == 0
    assert sorted(p.name for p in root.glob("list_*")) == ["list_2026-11-21.json"]
    # the second run: nothing new (the refused days are tried again, and refused again)
    clock(monkeypatch, date(2026, 11, 21))
    again = daily(env, capsys)
    assert (again["built"], again["listed"], again["papered"]) == ([], None, [])
    assert [r["day"] for r in again["refused"]] == [r["day"] for r in out["refused"]]
    # the day as the build command builds it
    assert cli.main(["--db", env["db"], "copylist", "build", "--day", "2026-11-20", "--source", "tape"]) == 0
    capsys.readouterr()
    rebuilt = store.read_copies(root, DAY)
    assert built.num_rows == 634 and rebuilt.to_pylist() == built.to_pylist()
    assert rebuilt.schema.metadata == built.schema.metadata


def test_daily_builds_a_refused_day_once_a_copy_covers_it(env, capsys, monkeypatch):
    """A copy that ends before D + 1 01:00 (taken late): D is refused with its reason, today's list is written all the
    same (its window missing D) and D is not papered. The next hour's copy covers D: daily builds it, writes today's
    list again (now with D) and papers D. --db names the tape file, as for build."""
    short = write_tape(env["data"] / "short.db", [trade(1, 100, 0, ts=NEED - 1)])  # its last trade 21 Nov 00:59:59
    clock(monkeypatch, date(2026, 11, 21))
    out = daily(env, capsys, "--db", str(short), "--catchup-days", "1")
    assert out["built"] == [] and [r["day"] for r in out["refused"]] == ["2026-11-20"]
    assert "2026-11-21 01:00" in out["refused"][0]["reason"] and str(short) in out["refused"][0]["reason"]
    assert out["listed"] == "2026-11-21" and out["papered"] == []
    root = env["root"]
    lst = store.read_json(root, "list", date(2026, 11, 21))
    assert "2026-11-20" in lst["window_days"]["missing"] and lst["window_days"]["found"] == [] and lst["listed"] == []
    assert store.read_json(root, "paper", DAY) is None and store.read_copies(root, DAY) is None
    tape(env["ro"], LATER)  # the next hourly copy
    clock(monkeypatch, date(2026, 11, 21))
    out = daily(env, capsys, "--catchup-days", "1")
    assert (out["built"], out["refused"], out["listed"], out["papered"]) == (
        ["2026-11-20"],
        [],
        "2026-11-21",
        ["2026-11-20"],
    )
    assert store.read_json(root, "list", date(2026, 11, 21))["window_days"]["found"] == ["2026-11-20"]
    assert store.read_json(root, "paper", DAY) is not None


def test_a_copy_sqlite_cannot_read_refuses_each_day_in_one_line(env, capsys, monkeypatch):
    """An hourly copy SQLite cannot read (a copy cut short, say): each day is refused naming the file, in one line of
    the run's text, and the run goes on to write today's list (exit 0, as for any refused day)."""
    env["ro"].write_bytes(b"not a database " * 100)
    clock(monkeypatch, date(2026, 11, 21))
    out = daily(env, capsys, "--catchup-days", "2")
    assert out["built"] == [] and [r["day"] for r in out["refused"]] == ["2026-11-19", "2026-11-20"]
    assert all(str(env["ro"]) in r["reason"] and "not a database" in r["reason"] for r in out["refused"])
    assert out["listed"] == "2026-11-21" and out["papered"] == []
    clock(monkeypatch, date(2026, 11, 21))
    assert cli.main(["--db", env["db"], "copylist", "daily", "--catchup-days", "1"]) == 0
    text = capsys.readouterr().out.strip().splitlines()
    assert [line for line in text if "refused:" in line] == [
        f"  2026-11-20 refused: {env['ro']} cannot be read as a tape file: file is not a database"
    ]


def test_daily_catches_up_oldest_first(env, capsys, monkeypatch):
    """D - 1 and D both missing and both covered: built oldest first, so D's companions include D - 1's pairs."""
    tape(env["ro"], LATER, trade(2, 472150000, 0, mint="Later", ts=NEED + 86400))  # covers 21 Nov up to 22 Nov 01:00
    builds = []
    real = cli._copylist_build_day

    def spy(*a, **k):
        out, lines = real(*a, **k)
        builds.append(out)
        return out, lines

    monkeypatch.setattr(cli, "_copylist_build_day", spy)
    clock(monkeypatch, date(2026, 11, 22))
    out = daily(env, capsys, "--catchup-days", "2")
    assert out["built"] == ["2026-11-20", "2026-11-21"] and out["refused"] == []
    assert [b["day"] for b in builds] == ["2026-11-20", "2026-11-21"]
    assert builds[0]["companion_days"] == [] and builds[1]["companion_days"] == ["2026-11-20"]
    assert out["listed"] == "2026-11-22" and out["papered"] == ["2026-11-20", "2026-11-21"]
    assert store.read_json(env["root"], "list", date(2026, 11, 22))["window_days"]["found"] == [
        "2026-11-20",
        "2026-11-21",
    ]


def test_daily_reads_the_date_itself_and_the_others_need_a_day(env, capsys):
    for argv, said in (
        (["daily", "--day", "2026-11-20"], "--day"),
        (["build", "--source", "tape"], "--day"),
        (["list"], "--day"),
        (["daily", "--catchup-days", "0"], "--catchup-days"),
    ):
        assert cli.main(["--db", env["db"], "copylist", *argv]) == 2, argv
        cap = capsys.readouterr()
        assert said in cap.err and len(cap.err.strip().splitlines()) == 1, (argv, cap.err)
    assert not env["root"].exists()
