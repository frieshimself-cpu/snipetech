from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from snipetech.copylist.companions import DayCounts, companion_keys, day_counts
from snipetech.copylist.curve import prep_curve, tx_index
from snipetech.copylist.frame import Trades, from_pumpfundata

FIX = Path(__file__).parent / "fixtures" / "copylist"
BIG, SMALL = 0.1e9, 0.05e9
WALLETS = ["L", "F", "G", "H", "I", "J", "K", "Z"]
SCHEMA = pa.schema([("leader", pa.string()), ("follower", pa.string()), ("n", pa.int64())])


def _day(rows):
    """(Trades, TxIndex) from (coin, slot, tx, wallet name, sol, buy, event) rows, already in block order."""
    m, s, sig, wn, sol, buy, et = zip(*rows)
    n = len(rows)
    zero = np.zeros(n)
    t = Trades(
        m=np.array(m, np.int32),
        s=np.array(s, np.int64),
        o=np.arange(n, dtype=np.int64),
        sig=np.array(sig, np.int64),
        w=np.array([WALLETS.index(x) for x in wn], np.int32),
        et=np.array(et, np.int8),
        buy=np.array(buy, bool),
        sol=np.array(sol, np.float64),
        tok=zero,
        fee=zero,
        vs=zero,
        vt=zero,
        rs=zero,
        rt=zero,
        ts=zero,
        may=np.zeros(n, bool),
        mints=np.array(["A", "B", "C"]),
        wallets=np.array(WALLETS),
        cid=np.array(m, np.int32),
    )
    return t, tx_index(t)


def _pairs(dc):
    return {(r["leader"], r["follower"]): r["n"] for r in dc.to_table().to_pylist() if r["follower"] is not None}


def _coins(dc):
    return {r["leader"]: r["n"] for r in dc.to_table().to_pylist() if r["follower"] is None}


def _block(coin, slot, buyers, first_sig, sol=BIG):
    return [(coin, slot, first_sig + i, b, sol, True, 1) for i, b in enumerate(buyers)]


def test_follower_within_five_counts():
    dc = day_counts(*_day(_block(0, 10, ["L", "Z", "Z", "Z", "Z", "F"], 1)))  # F is the 5th transaction behind L
    assert _pairs(dc)[("L", "F")] == 1
    assert _coins(dc)["L"] == 1


def test_follower_after_five_does_not_count():
    dc = day_counts(*_day(_block(0, 10, ["L", "Z", "Z", "Z", "Z", "Z", "F"], 1)))  # the 6th behind
    assert ("L", "F") not in _pairs(dc)


def test_follower_in_the_next_block_does_not_count():
    dc = day_counts(*_day(_block(0, 10, ["L"], 1) + _block(0, 11, ["F"], 2)))
    assert ("L", "F") not in _pairs(dc)


def test_small_first_buy_skips_the_coin():
    # no buy of 0.1 SOL or more on the coin: no leader there, no follower
    dc = day_counts(*_day(_block(0, 10, ["L", "F"], 1, sol=SMALL)))
    assert _pairs(dc) == {} and _coins(dc) == {}


def test_small_first_buy_then_big_buy_counts_the_big_one():
    rows = [(0, 10, 1, "L", SMALL, True, 1), (0, 10, 2, "L", BIG, True, 1), (0, 10, 3, "F", BIG, True, 1)]
    dc = day_counts(*_day(rows))
    assert _pairs(dc) == {("L", "F"): 1} and _coins(dc)["L"] == 1


def test_leader_counts_once_per_coin_and_follower_once_per_coin():
    rows = (
        _block(0, 10, ["L", "F", "F", "G"], 1)  # F twice behind L on coin 0 counts once
        + _block(0, 11, ["L", "F"], 10)  # L's second big buy of the coin is not a new coin
        + _block(1, 12, ["L", "F"], 20)
    )
    dc = day_counts(*_day(rows))
    # F and G lead too (their own first big buys): G is two transactions behind F on coin 0
    assert _pairs(dc) == {("L", "F"): 2, ("L", "G"): 1, ("F", "G"): 1}
    assert _coins(dc) == {"L": 2, "F": 2, "G": 1}


def test_follower_is_the_first_big_buyer_of_the_transaction_and_never_the_leader():
    rows = [
        (0, 10, 1, "L", BIG, True, 1),
        (0, 10, 2, "Z", SMALL, True, 1),  # a small row first: the transaction's big buyer is its first big row
        (0, 10, 2, "F", BIG, True, 1),
        (0, 10, 3, "L", BIG, True, 1),  # the leader behind himself
        (0, 10, 4, "Z", BIG, False, 1),  # a sell is no big buy
    ]
    # F's first big buy is the transaction 2; the leader L's second buy (transaction 3) follows him
    assert _pairs(day_counts(*_day(rows))) == {("L", "F"): 1, ("F", "L"): 1}


def test_wallet_code_zero_is_a_real_wallet():
    assert WALLETS.index("L") == 0
    assert _pairs(day_counts(*_day(_block(0, 10, ["L", "F"], 1)))) == {("L", "F"): 1}


def test_only_swaps_count():
    rows = [(0, 10, 1, "L", BIG, True, 0), (0, 10, 2, "F", BIG, True, 1)]  # L's row is a create
    dc = day_counts(*_day(rows))
    assert _pairs(dc) == {} and _coins(dc) == {"F": 1}


def _dc(pairs, coins):
    return DayCounts(
        leader=np.array([p[0] for p in pairs], dtype=str),
        follower=np.array([p[1] for p in pairs], dtype=str),
        n=np.array([p[2] for p in pairs], np.int64),
        coin_leader=np.array(list(coins), dtype=str),
        coins=np.array(list(coins.values()), np.int64),
    )


def test_threshold_is_max_five_or_half():
    d = _dc(
        [("A", "B", 5), ("A", "C", 4), ("D", "E", 5), ("D", "F", 6), ("G", "H", 40)],
        {"A": 10, "D": 12, "G": 100},
    )
    # A needs max(5, 5) = 5: B yes, C no. D needs max(5, 6) = 6: E no, F yes. G needs 50: no
    assert companion_keys([d]) == {("A", "B"), ("D", "F")}


def test_sums_over_days_only_given():
    d1 = _dc([("A", "B", 3)], {"A": 4})
    d2 = _dc([("A", "B", 3)], {"A": 4})
    assert companion_keys([d1]) == set()
    assert companion_keys([d1, d2]) == {("A", "B")}  # 6 >= max(5, 4)
    assert companion_keys([d2]) == set()
    assert companion_keys([]) == set()


def test_table_round_trip_and_empty_day():
    d = _dc([("A", "B", 5)], {"A": 10, "D": 2})
    tb = d.to_table()
    assert tb.schema == SCHEMA
    back = DayCounts.from_table(tb)
    assert _pairs(back) == {("A", "B"): 5} and _coins(back) == {"A": 10, "D": 2}
    e = day_counts(*_day([(0, 10, 1, "L", SMALL, True, 1)])).to_table()
    assert e.num_rows == 0 and e.schema == SCHEMA


def test_reference_pairs_on_slice():
    t = prep_curve(from_pumpfundata([FIX / "pfd_slice.parquet"]))
    got = day_counts(t, tx_index(t)).to_table()
    want = pq.read_table(FIX / "expected_day_counts.parquet")
    assert got.schema == want.schema
    assert want.num_rows == 605 + 697

    def rows(tb):
        return sorted((r["leader"], r["follower"] or "", r["n"]) for r in tb.to_pylist())

    assert rows(got) == rows(want)
