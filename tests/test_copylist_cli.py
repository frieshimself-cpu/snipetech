"""`snipetech copylist build | list | paper`, the day's files and the job allowlist (the fixture slice as vendor files)."""

import contextlib
import json
import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from snipetech import cli, ops
from snipetech.analysis import lab_lock as ll
from snipetech.copylist import store
from snipetech.copylist.companions import DayCounts
from snipetech.copylist.copies import day_copies
from snipetech.copylist.curve import prep_curve, tx_index
from snipetech.copylist.frame import amm_from_pumpfundata, completes, from_pumpfundata
from snipetech.copylist.rule import RULES

from .copylist_tape import copy_key, stretches, vendor_files

FIX = Path(__file__).parent / "fixtures" / "copylist"
DAY = "2026-11-20"
DAY0 = int(datetime(2026, 11, 20, tzinfo=UTC).timestamp())


@pytest.fixture
def env(tmp_path):
    """A data dir (its db path for --db) and the fixture laid out as the vendor's files of a whole day (the slice in
    its first hour's files, every other hour's file there with no row: tests/copylist_tape.vendor_files)."""
    pfd = vendor_files(tmp_path / "pfd", DAY)
    data = tmp_path / "data"
    data.mkdir()
    return {"db": str(data / "snipetech.db"), "pfd": str(pfd), "root": data / "copylist"}


CURVE_HOURS = [f"pump_fun_{DAY}_{h:02d}" for h in range(24)] + ["pump_fun_2026-11-21_00"]
AMM_HOURS = [f"pump_amm_{DAY}_{h:02d}" for h in range(24)] + ["pump_amm_2026-11-21_00", "pump_amm_2026-11-21_01"]


def run(env, capsys, *argv, ok=0):
    code = cli.main(["--db", env["db"], "copylist", *argv])
    cap = capsys.readouterr()
    assert code == ok, cap.err
    return cap


def build(env, capsys, day=DAY):
    return json.loads(run(env, capsys, "build", "--day", day, "--pfd-dir", env["pfd"], "--json").out)


def test_build_list_paper_on_fixture(env, capsys):
    out = build(env, capsys)
    root = env["root"]
    assert (root / f"copies_{DAY}.parquet").exists() and (root / f"pairs_{DAY}.parquet").exists()
    assert out["day"] == DAY and out["curve_rows"] > 0 and out["copies_rows"] > 0 and out["companion_days"] == []
    assert out["left_out_data_end"] == 0 and out["pairs_counted"] == store.read_counts(root, date(2026, 11, 20)).n.size
    assert out["hours"]["curve"] == {"read": CURVE_HOURS, "missing": []}
    assert out["hours"]["amm"] == {"read": AMM_HOURS, "missing": []}
    # every hour's file there: a whole day, nothing left out for a gap
    assert (out["left_out_gap"], out["left_out_amm_gap"], out["uncovered_secs"], out["amm_uncovered_secs"]) == (0,) * 4
    assert out["holes"] == [] and out["max_hole_secs"] == cli.COPYLIST_MAX_HOLE_SECS  # the timer's bar
    # the built copies are day_copies run directly on the same files with no companions
    t = prep_curve(from_pumpfundata([Path(env["pfd"]) / "pump_fun" / f"pump_fun_{DAY}_00.parquet"]))
    amm = amm_from_pumpfundata([Path(env["pfd"]) / "pump_amm" / f"pump_amm_{DAY}_00.parquet"], completes(t))
    want = day_copies(t, tx_index(t), set(), amm, day=date(2026, 11, 20))
    got = store.read_copies(root, date(2026, 11, 20))
    assert got.num_rows == want.num_rows == out["copies_rows"] > 0
    assert got.to_pylist() == want.to_pylist()
    assert got.schema.metadata[b"left_out_data_end"] == want.schema.metadata[b"left_out_data_end"]
    assert {k: got.schema.metadata[k.encode()] for k in ("left_out_gap", "uncovered_secs", "holes")} == {
        "left_out_gap": b"0",
        "uncovered_secs": b"0",
        "holes": b"[]",
    }
    # list the next day with a rule small enough to list someone
    lst = json.loads(run(env, capsys, "list", "--day", "2026-11-21", "--rule", "1:1:-1", "--json").out)
    saved = store.read_json(root, "list", date(2026, 11, 21))
    assert saved == lst
    assert lst["rule"] == {"name": "1:1:-1", "window": 1, "nmin": 1, "mmin": -1.0}
    assert lst["window_days"] == {"found": [DAY], "missing": [], "partial": []}
    assert lst["listed"] and set(lst["listed"][0]) == {"wallet", "copies", "mean", "trader"}
    assert 1 <= len(lst["top_traders"]) <= 5
    assert set(lst["top_traders"][0]) == {"trader", "net1_sol", "share"}
    assert lst["top_traders"][0]["share"] is None or lst["top_traders"][0]["share"] <= 1.0 + 1e-9
    # paper the built day (window missing) and the next day on a copy of its rows
    p20 = json.loads(run(env, capsys, "paper", "--day", DAY, "--json").out)
    assert store.read_json(root, "paper", date(2026, 11, 20)) == p20
    assert set(p20["rules"]) == set(RULES)
    assert p20["coverage"] == {"left_out_data_end": 0, "left_out_gap": 0, "left_out_amm_gap": 0, "uncovered_secs": 0,
                               "amm_uncovered_secs": 0}  # fmt: skip
    store.write_copies(root, date(2026, 11, 21), got)
    p21 = json.loads(run(env, capsys, "paper", "--day", "2026-11-21", "--json").out)
    for name in RULES:
        r = p21["rules"][name]
        assert DAY in r["window_days"]["found"] and set(r) >= {
            "window_days",
            "listed",
            "trader_groups",
            "file",
            "trader",
        }
        assert r["file"]["keep"] == "file" and r["trader"]["keep"] == "trader" and "sol_once" in r["file"]
    assert (root / "paper_2026-11-21.json").exists()
    text = run(env, capsys, "list", "--day", "2026-11-21", "--rule", "1:1:-1").out  # plain lines, no JSON
    assert "2026-11-21" in text and not text.lstrip().startswith("{")


def test_missing_days_are_named(env, capsys):
    """A missing hour file is named, never guessed. The next day's first hour missing is where the data ends (copies
    selling past it are left out at the data end, as ever); an hour of the day missing is a hole of an hour."""
    pfd = Path(env["pfd"])
    for name in (f"pump_fun/pump_fun_{DAY}_01", "pump_fun/pump_fun_2026-11-21_00", f"pump_amm/pump_amm_{DAY}_01",
                 "pump_amm/pump_amm_2026-11-21_01"):  # fmt: skip
        (pfd / f"{name}.parquet").unlink()
    out = build(env, capsys)
    assert out["hours"]["curve"]["missing"] == [f"pump_fun_{DAY}_01", "pump_fun_2026-11-21_00"]
    assert out["hours"]["amm"]["missing"] == [f"pump_amm_{DAY}_01", "pump_amm_2026-11-21_01"]
    assert out["holes"] == [[DAY0 + 3600, DAY0 + 7200]] and out["uncovered_secs"] == 3600
    assert out["amm_uncovered_secs"] == 3600  # the day's own PumpSwap hours: 01 (the next day's second is not one)
    assert out["left_out_gap"] == 0  # no copy of the slice touches 01:00-02:00
    text = run(env, capsys, "build", "--day", DAY, "--pfd-dir", env["pfd"]).out
    assert f"pump_fun_{DAY}_01" in text and "2026-11-20 01:00:00 to 2026-11-20 02:00:00" in text
    partial = [{"day": DAY, "uncovered_secs": 3600, "left_out_gap": 0, "left_out_amm_gap": 0}]
    lst = json.loads(run(env, capsys, "list", "--day", "2026-11-22", "--rule", "2:1:-1", "--json").out)
    assert lst["window_days"] == {"found": [DAY], "missing": ["2026-11-21"], "partial": partial}
    assert lst["listed"]  # the found day is used, partial or not
    lst = json.loads(run(env, capsys, "list", "--day", "2026-11-25", "--rule", "2:1:-1", "--json").out)
    assert lst["window_days"] == {"found": [], "missing": ["2026-11-23", "2026-11-24"], "partial": []}
    assert lst["listed"] == []
    # paper: the day's own copies missing is an error naming the file; a missing window day is named
    cap = run(env, capsys, "paper", "--day", "2026-11-23", ok=2)
    assert "copies_2026-11-23.parquet" in cap.err
    p = json.loads(run(env, capsys, "paper", "--day", DAY, "--json").out)
    assert (
        p["rules"]["7d10"]["window_days"]["missing"][0] == "2026-11-13"
        and len(p["rules"]["14d10"]["window_days"]["missing"]) == 14
    )
    assert p["rules"]["7d10"]["listed"] == 0
    # no curve file at all: an error, nothing written
    shutil.rmtree(Path(env["pfd"]) / "pump_fun")
    cap = run(env, capsys, "build", "--day", "2026-11-22", "--pfd-dir", env["pfd"], ok=2)
    assert "pump_fun" in cap.err and not (env["root"] / "copies_2026-11-22.parquet").exists()


def test_a_missing_hour_of_the_day_leaves_its_copies_out(env, capsys):
    """One curve hour file of the day missing (05): a hole of an hour, the most a built day may have. The day is built
    and marked partial: the copies whose stretch (the leader's block time to our sale's) touches 05:00-06:00 are left
    out, the others are the whole day's copies. list and paper name the partial day, and paper says what its own day
    lacks. Two hours missing: refused before a lab slot, nothing written, both hours named."""
    build(env, capsys)
    d = date.fromisoformat(DAY)
    whole = store.read_copies(env["root"], d)
    pfd = Path(env["pfd"])
    (pfd / "pump_fun" / f"pump_fun_{DAY}_05.parquet").unlink()
    out = build(env, capsys)
    a, b = DAY0 + 5 * 3600, DAY0 + 6 * 3600
    st = stretches(prep_curve(from_pumpfundata([pfd / "pump_fun" / f"pump_fun_{DAY}_00.parquet"])), whole)
    gone = {k for k, (s, e) in st.items() if a <= e and b >= s}
    assert len(gone) == 16 and out["left_out_gap"] == 16 and out["left_out_amm_gap"] == 0
    assert out["uncovered_secs"] == 3600 and out["amm_uncovered_secs"] == 0 and out["holes"] == [[a, b]]
    got = store.read_copies(env["root"], d)
    assert got.to_pylist() == [r for r in whole.to_pylist() if copy_key(r) not in gone]
    meta = got.schema.metadata
    assert (meta[b"left_out_gap"], meta[b"left_out_amm_gap"], meta[b"uncovered_secs"]) == (b"16", b"0", b"3600")
    assert json.loads(meta[b"holes"]) == [[a, b]] and meta[b"amm_uncovered_secs"] == b"0"
    text = run(env, capsys, "build", "--day", DAY, "--pfd-dir", env["pfd"]).out
    assert "2026-11-20 05:00:00 to 2026-11-20 06:00:00" in text and "16" in text
    # list and paper name it; a found day from an older build (no such keys) is never called partial
    old = whole.replace_schema_metadata({"left_out_data_end": "0"})
    store.write_copies(env["root"], d - timedelta(days=1), old)
    partial = [{"day": DAY, "uncovered_secs": 3600, "left_out_gap": 16, "left_out_amm_gap": 0}]
    lst = json.loads(run(env, capsys, "list", "--day", "2026-11-21", "--rule", "2:1:-1", "--json").out)
    assert lst["window_days"] == {"found": ["2026-11-19", DAY], "missing": [], "partial": partial}
    text = run(env, capsys, "list", "--day", "2026-11-21", "--rule", "2:1:-1").out
    assert "partial" in text and DAY in text.split("partial", 1)[1]
    p20 = json.loads(run(env, capsys, "paper", "--day", DAY, "--json").out)
    assert p20["coverage"] == {"left_out_data_end": 0, "left_out_gap": 16, "left_out_amm_gap": 0,
                               "uncovered_secs": 3600, "amm_uncovered_secs": 0}  # fmt: skip
    p19 = json.loads(run(env, capsys, "paper", "--day", "2026-11-19", "--json").out)
    assert p19["coverage"] == {"left_out_data_end": 0, "left_out_gap": None, "left_out_amm_gap": None,
                               "uncovered_secs": None, "amm_uncovered_secs": None}  # fmt: skip
    store.write_copies(env["root"], d + timedelta(days=1), got)
    p21 = json.loads(run(env, capsys, "paper", "--day", "2026-11-21", "--json").out)
    assert all(r["window_days"]["partial"] == partial for r in p21["rules"].values())
    text = run(env, capsys, "paper", "--day", "2026-11-21").out
    assert "partial" in text and DAY in text.split("partial", 1)[1]
    # two hours of the day missing: more than an hour, refused before anything is read or written
    (pfd / "pump_fun" / f"pump_fun_{DAY}_10.parquet").unlink()
    shutil.rmtree(env["root"])
    cap = run(env, capsys, "build", "--day", DAY, "--pfd-dir", env["pfd"], ok=2)
    assert "7200" in cap.err and "2026-11-20 05:00:00 to 2026-11-20 06:00:00" in cap.err
    assert "2026-11-20 10:00:00 to 2026-11-20 11:00:00" in cap.err and len(cap.err.strip().splitlines()) == 1
    assert not env["root"].exists()


def test_max_hole_secs_lets_a_build_by_hand_take_longer_holes(env, capsys):
    """`build --max-hole-secs N` raises the most a day built by hand may miss (the vendor lacked hours that the first
    7-day window needed, 6 Dec 2026): two curve hours missing are refused by default and built as partial with 7200,
    the copies touching them left out and both holes named; the output says the bar it was built under. Three hours
    are past 7200 and refused. The flag is for build only (daily, the timer's run, keeps the hour; list, paper and
    check refuse it too), and N is 1 to 43200 (a day built by hand still holds at least half of its hours)."""
    build(env, capsys)
    d = date.fromisoformat(DAY)
    whole = store.read_copies(env["root"], d)
    shutil.rmtree(env["root"])
    pfd = Path(env["pfd"])
    for h in (5, 10):
        (pfd / "pump_fun" / f"pump_fun_{DAY}_{h:02d}.parquet").unlink()
    cap = run(env, capsys, "build", "--day", DAY, "--pfd-dir", env["pfd"], ok=2)
    refused(cap, "7200", f"more than the {cli.COPYLIST_MAX_HOLE_SECS} s")
    assert not env["root"].exists()
    argv = ("build", "--day", DAY, "--pfd-dir", env["pfd"], "--max-hole-secs", "7200")
    out = json.loads(run(env, capsys, *argv, "--json").out)
    holes = [[DAY0 + 5 * 3600, DAY0 + 6 * 3600], [DAY0 + 10 * 3600, DAY0 + 11 * 3600]]
    assert out["uncovered_secs"] == 7200 and out["holes"] == holes and out["max_hole_secs"] == 7200
    st = stretches(prep_curve(from_pumpfundata([pfd / "pump_fun" / f"pump_fun_{DAY}_00.parquet"])), whole)
    gone = {k for k, (s, e) in st.items() if any(a <= e and b >= s for a, b in holes)}
    assert out["left_out_gap"] == len(gone) > 16  # more than the 05:00-06:00 hole alone takes out
    got = store.read_copies(env["root"], d)
    assert got.to_pylist() == [r for r in whole.to_pylist() if copy_key(r) not in gone]
    assert got.schema.metadata[b"uncovered_secs"] == b"7200"
    text = run(env, capsys, *argv).out
    assert "--max-hole-secs 7200" in text and f"the timer's bar is {cli.COPYLIST_MAX_HOLE_SECS} s" in text
    (pfd / "pump_fun" / f"pump_fun_{DAY}_12.parquet").unlink()
    refused(run(env, capsys, *argv, ok=2), "10800", "more than the 7200 s")
    for more in (("list", "--day", DAY), ("paper", "--day", DAY), ("check", "--day", DAY), ("daily",)):
        refused(run(env, capsys, *more, "--max-hole-secs", "7200", ok=2), "--max-hole-secs", "build")
    for bad in ("0", "43201", "-5"):
        refused(run(env, capsys, "build", "--day", DAY, "--pfd-dir", env["pfd"], "--max-hole-secs", bad, ok=2),
                "--max-hole-secs", bad)  # fmt: skip


def refused(cap, *words):
    """The copylist command's refusal: main returned 2 (no traceback) and printed one line naming each of words."""
    lines = cap.err.strip().splitlines()
    assert len(lines) == 1 and all(w in lines[0] for w in words), cap.err


def test_an_unreadable_vendor_file_is_named(env, capsys):
    """A file the build cannot read is a one-line refusal naming it (exit 2, nothing written): a curve or PumpSwap file
    lacking a column the reader needs (the column named too), a file that is not Parquet, a folder in a file's place."""
    pfd = Path(env["pfd"])
    first, amm = pfd / "pump_fun" / f"pump_fun_{DAY}_00.parquet", pfd / "pump_amm" / f"pump_amm_{DAY}_00.parquet"
    whole, whole_amm = pq.read_table(first), pq.read_table(amm)
    pq.write_table(whole.drop_columns(["user_wallet"]), first)
    refused(run(env, capsys, "build", "--day", DAY, "--pfd-dir", env["pfd"], ok=2), str(first), "user_wallet")
    pq.write_table(whole, first)
    pq.write_table(whole_amm.drop_columns(["pool_address"]), amm)
    refused(run(env, capsys, "build", "--day", DAY, "--pfd-dir", env["pfd"], ok=2), str(amm), "pool_address")
    pq.write_table(whole_amm, amm)
    junk = pfd / "pump_fun" / f"pump_fun_{DAY}_03.parquet"
    junk.write_bytes(b"not a parquet file " * 50)
    refused(run(env, capsys, "build", "--day", DAY, "--pfd-dir", env["pfd"], ok=2), str(junk))
    junk.unlink()
    junk.mkdir()
    refused(run(env, capsys, "build", "--day", DAY, "--pfd-dir", env["pfd"], ok=2), str(junk))
    assert not env["root"].exists()


def test_build_uses_28_days_of_pairs(env, capsys):
    """The companions are the pairs of the 28 days before D: a day 30 back is left out, D - 28 and D - 1 are used."""
    day = date.fromisoformat(DAY)
    for back in (30, 28, 1):
        store.write_counts(env["root"], day - timedelta(days=back), small_counts())
    out = build(env, capsys)
    assert out["companion_days"] == [(day - timedelta(days=28)).isoformat(), (day - timedelta(days=1)).isoformat()]


def test_day_words(env, capsys):
    yesterday = json.loads(run(env, capsys, "list", "--day", "yesterday", "--json").out)["day"]
    today = json.loads(run(env, capsys, "list", "--day", "today", "--json").out)["day"]
    assert date.fromisoformat(today) - date.fromisoformat(yesterday) == timedelta(days=1)
    for bad in ("2026-13-01", "soon"):
        assert "--day" in run(env, capsys, "list", "--day", bad, ok=2).err


def test_copylist_is_an_allowed_job():
    assert "copylist" in ops.ALLOWED
    assert cli.batch_name("copylist", "build") == "copylist build" in cli.BATCH_COMMANDS
    assert cli.batch_name("copylist", "daily") == "copylist daily" in cli.BATCH_COMMANDS  # it builds: it yields too
    assert cli.batch_name("copylist", "list") == "copylist" and "copylist" not in cli.BATCH_COMMANDS


def test_build_takes_a_lab_slot(env, capsys, monkeypatch):
    """The build holds a lab slot, marked as the machine's own work ("copylist"): the research agents give way to it,
    as they do to qualify."""
    held, wants = [], []

    @contextlib.contextmanager
    def fake_lock(data_dir, *a, **k):
        held.append(Path(data_dir))
        wants.append(k.get("want"))
        yield None

    monkeypatch.setattr(ll, "lab_lock", fake_lock)
    build(env, capsys)
    assert held == [Path(env["db"]).resolve().parent] and wants == ["copylist"]
    run(env, capsys, "list", "--day", "2026-11-21", "--rule", "1:1:-1", "--json")
    run(env, capsys, "paper", "--day", DAY, "--json")
    assert len(held) == 1  # list and paper are light


def small_counts():
    return DayCounts(
        leader=np.array(["A", "B"]),
        follower=np.array(["B", "C"]),
        n=np.array([7, 3], np.int64),
        coin_leader=np.array(["A", "B"]),
        coins=np.array([9, 4], np.int64),
    )


def test_store_roundtrip(tmp_path):
    root = tmp_path / "data" / "copylist"
    d = date(2026, 11, 20)
    assert store.read_copies(root, d) is None and store.read_counts(root, d) is None
    assert store.read_json(root, "list", d) is None and store.stored_days(root, "copies") == []
    table = pa.table({"wallet": ["a", "b"], "net1": pa.array([0.5, None], pa.float32())}).replace_schema_metadata(
        {"left_out_data_end": "3"}
    )
    store.write_copies(root, d, table)
    got = store.read_copies(root, d)
    assert got.equals(table) and got.schema.metadata[b"left_out_data_end"] == b"3"
    c = small_counts()
    store.write_counts(root, d, c)
    back = store.read_counts(root, d)
    assert back.leader.tolist() == ["A", "B"] and back.follower.tolist() == ["B", "C"] and back.n.tolist() == [7, 3]
    assert back.coin_leader.tolist() == ["A", "B"] and back.coins.tolist() == [9, 4]
    store.write_json(root, "paper", d, {"x": 1, "day": d.isoformat()})
    assert store.read_json(root, "paper", d) == {"x": 1, "day": "2026-11-20"}
    assert (root / "paper_2026-11-20.json").exists() and (root / "pairs_2026-11-20.parquet").exists()
    store.write_copies(root, date(2026, 11, 18), table)
    assert store.stored_days(root, "copies") == [date(2026, 11, 18), d]
    assert store.stored_days(root, "pairs") == [d] and store.stored_days(root, "list") == []
    assert (
        store.root(type("C", (), {"storage": type("S", (), {"db_path": str(tmp_path / "data" / "x.db")})()})()) == root
    )


def test_stored_json_is_plain(tmp_path):
    """A list or paper file holds plain JSON: a value json cannot write (a numpy number, a date) fails the write and
    leaves no file, never a number written as a string for the live copier to misread."""
    root, d = tmp_path / "copylist", date(2026, 11, 20)
    for bad in (np.int64(5), d):
        with pytest.raises(TypeError):
            store.write_json(root, "list", d, {"copies": bad})
    assert store.read_json(root, "list", d) is None and list(root.iterdir()) == []


def plain(obj) -> bool:
    """obj is made of dicts, lists, str, int, float, bool and None only (no numpy values)."""
    if isinstance(obj, dict):
        return all(type(k) is str and plain(v) for k, v in obj.items())
    if isinstance(obj, list):
        return all(plain(v) for v in obj)
    return obj is None or type(obj) in (str, int, float, bool)


def test_the_list_file_reads_back(env, capsys, monkeypatch):
    """`copylist list` on the fixture writes a file json.load reads back as the dict the command built, of plain
    values (the counts int, the means float)."""
    build(env, capsys)
    written = []
    real = store.write_json
    monkeypatch.setattr(store, "write_json", lambda *a: (written.append(a[3]), real(*a))[1])
    out = json.loads(run(env, capsys, "list", "--day", "2026-11-21", "--rule", "1:1:-1", "--json").out)
    with open(env["root"] / "list_2026-11-21.json") as f:
        back = json.load(f)
    assert back == out == written[0] and plain(written[0]) and back["listed"]
    assert all(type(x["copies"]) is int and type(x["mean"]) is float for x in back["listed"])
    assert (type(back["rule"]["window"]), type(back["rule"]["nmin"]), type(back["rule"]["mmin"])) == (int, int, float)


def test_store_write_is_atomic(tmp_path, monkeypatch):
    root = tmp_path / "copylist"
    d = date(2026, 11, 20)
    table = pa.table({"wallet": ["a"]})

    def cut(tbl, where, *a, **k):
        Path(where).write_bytes(b"half a file")
        raise OSError("disk went away")

    monkeypatch.setattr(pq, "write_table", cut)
    with pytest.raises(OSError):
        store.write_copies(root, d, table)
    assert store.read_copies(root, d) is None and list(root.iterdir()) == []
    store.write_json(root, "list", d, {"a": 1})
    monkeypatch.setattr(json, "dump", lambda *a, **k: (_ for _ in ()).throw(OSError("full")))
    with pytest.raises(OSError):
        store.write_json(root, "list", d, {"a": 2})
    assert store.read_json(root, "list", d) == {"a": 1}  # the earlier day's file is whole, and no temp file stays
    assert [p.name for p in root.iterdir()] == ["list_2026-11-20.json"]
