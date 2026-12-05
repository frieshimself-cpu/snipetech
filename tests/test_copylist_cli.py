"""`snipetech copylist build | list | paper`, the day's files and the job allowlist (the fixture slice as vendor files)."""

import contextlib
import json
import shutil
from datetime import date, timedelta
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

FIX = Path(__file__).parent / "fixtures" / "copylist"
DAY = "2026-11-20"


@pytest.fixture
def env(tmp_path):
    """A data dir (its db path for --db) and the fixture laid out as the vendor's files."""
    pfd = tmp_path / "pfd"
    (pfd / "pump_fun").mkdir(parents=True)
    (pfd / "pump_amm").mkdir()
    shutil.copy(FIX / "pfd_slice.parquet", pfd / "pump_fun" / f"pump_fun_{DAY}_00.parquet")
    shutil.copy(FIX / "amm_slice.parquet", pfd / "pump_amm" / f"pump_amm_{DAY}_00.parquet")
    data = tmp_path / "data"
    data.mkdir()
    return {"db": str(data / "snipetech.db"), "pfd": str(pfd), "root": data / "copylist"}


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
    assert out["hours"]["curve"]["read"] == [f"pump_fun_{DAY}_00"] and out["hours"]["amm"]["read"] == [
        f"pump_amm_{DAY}_00"
    ]
    # the built copies are day_copies run directly on the same files with no companions
    t = prep_curve(from_pumpfundata([Path(env["pfd"]) / "pump_fun" / f"pump_fun_{DAY}_00.parquet"]))
    amm = amm_from_pumpfundata([Path(env["pfd"]) / "pump_amm" / f"pump_amm_{DAY}_00.parquet"], completes(t))
    want = day_copies(t, tx_index(t), set(), amm, day=date(2026, 11, 20))
    got = store.read_copies(root, date(2026, 11, 20))
    assert got.num_rows == want.num_rows == out["copies_rows"] > 0
    assert got.to_pylist() == want.to_pylist()
    assert got.schema.metadata[b"left_out_data_end"] == want.schema.metadata[b"left_out_data_end"]
    # list the next day with a rule small enough to list someone
    lst = json.loads(run(env, capsys, "list", "--day", "2026-11-21", "--rule", "1:1:-1", "--json").out)
    saved = store.read_json(root, "list", date(2026, 11, 21))
    assert saved == lst
    assert lst["rule"] == {"name": "1:1:-1", "window": 1, "nmin": 1, "mmin": -1.0}
    assert lst["window_days"] == {"found": [DAY], "missing": []}
    assert lst["listed"] and set(lst["listed"][0]) == {"wallet", "copies", "mean", "trader"}
    assert 1 <= len(lst["top_traders"]) <= 5
    assert set(lst["top_traders"][0]) == {"trader", "net1_sol", "share"}
    assert lst["top_traders"][0]["share"] is None or lst["top_traders"][0]["share"] <= 1.0 + 1e-9
    # paper the built day (window missing) and the next day on a copy of its rows
    p20 = json.loads(run(env, capsys, "paper", "--day", DAY, "--json").out)
    assert store.read_json(root, "paper", date(2026, 11, 20)) == p20
    assert set(p20["rules"]) == set(RULES)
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
    out = build(env, capsys)
    missing = out["hours"]["curve"]["missing"]
    assert f"pump_fun_{DAY}_01" in missing and "pump_fun_2026-11-21_00" in missing and len(missing) == 24
    assert (
        f"pump_amm_{DAY}_01" in out["hours"]["amm"]["missing"]
        and "pump_amm_2026-11-21_01" in out["hours"]["amm"]["missing"]
    )
    text = run(env, capsys, "build", "--day", DAY, "--pfd-dir", env["pfd"]).out
    assert f"pump_fun_{DAY}_01" in text
    lst = json.loads(run(env, capsys, "list", "--day", "2026-11-22", "--rule", "2:1:-1", "--json").out)
    assert lst["window_days"] == {"found": [DAY], "missing": ["2026-11-21"]} and lst["listed"]  # the found day is used
    lst = json.loads(run(env, capsys, "list", "--day", "2026-11-25", "--rule", "2:1:-1", "--json").out)
    assert lst["window_days"] == {"found": [], "missing": ["2026-11-23", "2026-11-24"]} and lst["listed"] == []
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
    assert cli.batch_name("copylist", "list") == "copylist" and "copylist" not in cli.BATCH_COMMANDS


def test_build_takes_a_lab_slot(env, capsys, monkeypatch):
    held = []

    @contextlib.contextmanager
    def fake_lock(data_dir, *a, **k):
        held.append(Path(data_dir))
        yield None

    monkeypatch.setattr(ll, "lab_lock", fake_lock)
    build(env, capsys)
    assert held == [Path(env["db"]).resolve().parent]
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
    store.write_json(root, "paper", d, {"x": 1, "day": d})
    assert store.read_json(root, "paper", d) == {"x": 1, "day": "2026-11-20"}
    assert (root / "paper_2026-11-20.json").exists() and (root / "pairs_2026-11-20.parquet").exists()
    store.write_copies(root, date(2026, 11, 18), table)
    assert store.stored_days(root, "copies") == [date(2026, 11, 18), d]
    assert store.stored_days(root, "pairs") == [d] and store.stored_days(root, "list") == []
    assert (
        store.root(type("C", (), {"storage": type("S", (), {"db_path": str(tmp_path / "data" / "x.db")})()})()) == root
    )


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
