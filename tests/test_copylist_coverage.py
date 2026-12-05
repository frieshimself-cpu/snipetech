"""copylist/coverage.py: what a day's source holds whole (the curve's holes, the PumpSwap side's gaps) and the copies
left out where it does not. Every expected value here is worked out by hand."""

import json

import numpy as np
import pyarrow as pa
import pytest

from snipetech.copylist import coverage as cv
from snipetech.copylist.frame import Trades


def curve(slot_ts: dict[int, float]) -> Trades:
    """A curve table whose only meaningful columns are the slot and its block time (one row a slot)."""
    s = np.array(sorted(slot_ts), np.int64)
    n, z = len(s), np.zeros(len(s))
    return Trades(m=np.zeros(n, np.int32), s=s, o=np.arange(n, dtype=np.int64), sig=np.arange(n, dtype=np.int64),
                  w=np.zeros(n, np.int32), et=np.ones(n, np.int8), buy=np.ones(n, bool), sol=z, tok=z, fee=z, vs=z,
                  vt=z, rs=z, rt=z, ts=np.array([slot_ts[x] for x in s.tolist()], np.float64), may=np.zeros(n, bool),
                  mints=np.array(["M"]), wallets=np.array([""]))  # fmt: skip


def copies(rows) -> pa.Table:
    """day_copies' columns that the leave-out reads, from (wallet, mint, slot, ts, landing, our, grad) rows."""
    w, m, s, ts, land, our, grad = zip(*rows)
    return pa.table(
        {
            "wallet": list(w),
            "mint": list(m),
            "slot": pa.array(s, pa.int64()),
            "ts": pa.array(ts, pa.float64()),
            "landing": list(land),
            "our": pa.array(our, pa.int64()),
            "grad": list(grad),
        }
    ).replace_schema_metadata({"left_out_data_end": "2"})


def test_tape_holes_are_the_complement_of_the_spans():
    rec = {"spans": [[0, 100], [150, 300], [290, 400]], "slot": 5}
    assert cv.tape_holes(rec, 50, 500) == [[100.0, 150.0], [400.0, 500.0]]
    assert cv.tape_holes({"spans": [[0, 100], [100, 600]]}, 50, 500) == []  # spans that touch leave no hole
    assert cv.tape_holes({}, 50, 500) == [[50.0, 500.0]]  # no record: one hole, the whole window
    assert cv.tape_holes({"spans": [["x", 1], [5], [True, 9], "no"]}, 50, 500) == [[50.0, 500.0]]  # malformed: none


def test_seconds_and_holes_inside_a_window():
    holes = [[100.0, 150.0], [400.0, 500.0]]
    assert cv.secs_inside(holes, 0, 450) == 100.0
    assert cv.secs_inside(holes, 120, 130) == 10.0 and cv.secs_inside(holes, 150, 400) == 0.0
    assert cv.clip(holes, 120, 450) == [[120.0, 150.0], [400.0, 450.0]] and cv.clip(holes, 150, 400) == []


def test_vendor_pumpswap_hours_cover():
    have = {0, 3600, 7200}  # the hours (their starts) whose PumpSwap file the source reads
    assert cv.amm_hours_cover(have, 100, 3700)  # hours 0 and 1
    assert cv.amm_hours_cover(have, 3600, 10800 - 1) and cv.amm_hours_cover(have, 0, 7200)  # 7200 touches hour 2
    assert not cv.amm_hours_cover(have, 3700, 10800)  # 10800 touches hour 3, which has no file
    assert not cv.amm_hours_cover({0, 7200}, 100, 7300)  # hour 1 missing in the middle


TIMES = {100: 1000, 147: 1019, 200: 1040, 247: 1059, 300: 1080, 347: 1100, 400: 1120, 448: 1140, 460: 1150,
         500: 1200, 520: 1208, 547: 1219, 600: 1240, 610: 1244, 647: 1259, 700: 1300}  # fmt: skip
ROWS = [  # (wallet, mint, slot, ts, landing, our, grad); a sale is 47 slots after our buy (10 s at 0.2145 s a slot)
    ("W1", "A", 100, 1000.0, "C1", 100, True),  # [1000, 1019]: ends where hole 1 starts; graduated, counted once
    ("W2", "B", 200, 1040.0, "C1", 200, False),  # [1040, 1059]: between holes 1 and 2
    ("W3", "C", 300, 1080.0, "C1", 300, False),  # [1080, 1100]: starts where hole 2 ends
    ("W4", "D", 400, 1120.0, "A1", 401, False),  # sale slot 448 (a row): [1120, 1140], clear of hole 3
    ("W6", "F", 400, 1120.0, "C1", 402, False),  # sale slot 449 has no row: the next, 460, ends it at 1150 (hole 3)
    ("W7", "G", 500, 1200.0, "C1", 500, True),  # its pool's stretch [1208, 1219 + 1] is not covered
    ("W8", "H", 600, 1240.0, "C1", 600, True),  # its pool's stretch [1244, 1259 + 1] is covered
]
HOLES = [[1019.0, 1030.0], [1060.0, 1080.0], [1145.0, 1146.0]]
DONE = {"A": 147, "G": 520, "H": 610}  # each graduated coin's first complete slot


def test_leave_out_closed_stretches():
    asked = []

    def amm_covers(start, end):
        asked.append((start, end))
        return (start, end) != (1208.0, 1220.0)

    kept, left = cv.leave_out(copies(ROWS), curve(TIMES), HOLES, amm_covers, DONE)
    assert kept.column("wallet").to_pylist() == ["W2", "W4", "W8"]
    assert kept.schema.metadata[b"left_out_data_end"] == b"2"  # the table's own metadata stays
    assert left.column_names == ["wallet", "mint", "slot", "landing", "why"]
    assert [(r["wallet"], r["why"]) for r in left.to_pylist()] == [
        ("W1", "gap"),
        ("W3", "gap"),
        ("W6", "gap"),
        ("W7", "amm_gap"),
    ]
    assert left.to_pylist()[0] == {"wallet": "W1", "mint": "A", "slot": 100, "landing": "C1", "why": "gap"}
    # the PumpSwap stretch: from the block time of the coin's first complete slot to its sale's, plus a second; a
    # graduated copy already out for a curve hole is not asked about
    assert sorted(asked) == [(1208.0, 1220.0), (1244.0, 1260.0)]


def test_leave_out_with_nothing_missing_keeps_every_copy():
    table = copies(ROWS)
    kept, left = cv.leave_out(table, curve(TIMES), [], lambda a, b: True, DONE)
    assert kept.equals(table) and left.num_rows == 0
    empty = table.slice(0, 0)
    kept, left = cv.leave_out(empty, curve(TIMES), HOLES, lambda a, b: False, DONE)
    assert kept.num_rows == 0 and left.num_rows == 0 and kept.schema.metadata[b"left_out_data_end"] == b"2"


def test_marked_metadata_and_its_reading():
    table = copies(ROWS)
    kept, left = cv.leave_out(table, curve(TIMES), HOLES, lambda a, b: (a, b) != (1208.0, 1220.0), DONE)
    holes = [[1019.5, 1030.2], *([[2000.0 + 10 * k, 2005.0 + 10 * k] for k in range(59)])]  # 60 holes
    out = cv.marked(kept, left, uncovered_secs=600.0, amm_uncovered_secs=120.0, holes=holes)
    meta = out.schema.metadata
    assert meta[b"left_out_data_end"] == b"2" and meta[b"left_out_gap"] == b"3" and meta[b"left_out_amm_gap"] == b"1"
    assert meta[b"uncovered_secs"] == b"600" and meta[b"amm_uncovered_secs"] == b"120"
    stored = json.loads(meta[b"holes"])
    assert len(stored) == 50 and stored[0] == [1019, 1031] and stored[1] == [2000, 2005]  # whole seconds, outward
    assert out.to_pylist() == kept.to_pylist()
    assert cv.counts(out) == {"left_out_data_end": 2, "left_out_gap": 3, "left_out_amm_gap": 1, "uncovered_secs": 600,
                              "amm_uncovered_secs": 120}  # fmt: skip
    assert cv.partial(out) == {"uncovered_secs": 600, "left_out_gap": 3, "left_out_amm_gap": 1}
    # a build from before these keys: nothing to say, never "partial"
    assert cv.counts(table) == {"left_out_data_end": 2, "left_out_gap": None, "left_out_amm_gap": None,
                                "uncovered_secs": None, "amm_uncovered_secs": None}  # fmt: skip
    assert cv.partial(table) is None
    whole = cv.marked(table, left.slice(0, 0), uncovered_secs=0.0, amm_uncovered_secs=3600.0, holes=[])
    assert cv.partial(whole) is None  # a PumpSwap gap no copy needed leaves the day whole
    only_left = cv.marked(table, left.slice(3, 1), uncovered_secs=0.0, amm_uncovered_secs=0.0, holes=[])
    assert cv.partial(only_left) == {"uncovered_secs": 0, "left_out_gap": 0, "left_out_amm_gap": 1}
    assert json.loads(whole.schema.metadata[b"holes"]) == []


@pytest.mark.parametrize("holes, said", [
    ([[3600.0, 4200.0]], "1970-01-01 01:00:00 to 1970-01-01 01:10:00"),
    ([[float(3600 * k), 3600 * k + 60.0] for k in range(7)], "1970-01-01 04:00:00 to 1970-01-01 04:01:00 and 2 more"),
])  # fmt: skip
def test_holes_in_words(holes, said):
    text = cv.in_words(holes)
    assert text.endswith(said) and text.count(" to ") == min(len(holes), 5)
