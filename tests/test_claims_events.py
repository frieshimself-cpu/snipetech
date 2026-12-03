"""Claims and their trades (snipetech.claims.events): the compact research file, and world C, where a sniper that only
ever buys first does not buy once we are in ahead of it (taken out with its sells, the later spots rebuilt)."""

import math
from pathlib import Path

import pytest

from snipetech.claims.events import FIRST_OR_NOTHING, Claim, Trade, load_claims, without_late_first_buyers
from snipetech.claims.model import pool_k

FIXTURE = Path(__file__).parent / "fixtures" / "claims" / "claims_3.json"
BOT = "8GRAFGxfEWsqFpwe6yWDVeZ5hZWgPnZ4w4ew9DVD7Hf4"


def test_the_three_first_or_nothing_snipers():
    assert set(FIRST_OR_NOTHING) == {
        BOT,
        "Aq3hx2wxPVNKdfvcGmvieYDHkAMt8ng84MFThSFNwxd8",
        "3nG9zBc6fTne3j9kkS1CB5quyt25CS29GEjvMGNKmDSz",
    }


def test_load_claims_reads_the_compact_file():
    claims = load_claims(FIXTURE)
    assert [c.key[:12] for c in claims] == ["29LzdSByberA", "6eRwZA7oy59f", "GRefb6jDuth9"]
    c = claims[0]
    assert c.month == "2026-09" and c.split == "test" and c.claim_ix == 1283
    assert c.claim_sol == pytest.approx(138.57, abs=0.01)
    assert c.time.startswith("2026-09")
    assert len(c.trades) == 89 and isinstance(c.trades[0], Trade)
    assert all((a.block, a.ix) <= (b.block, b.ix) for a, b in zip(c.trades, c.trades[1:]))
    assert {t.side for t in c.trades} <= {1, -1}


def _market(p0: float, moves: list[tuple[str, int, float]], claim_ix: int = 10) -> Claim:
    """Trades whose spots follow the constant product from p0: (wallet, side, SOL), one per block-0 index from 20."""
    k = pool_k(p0)
    x = math.sqrt(p0 * k)
    trades = []
    for i, (wallet, side, sol) in enumerate(moves):
        x += side * sol
        trades.append(Trade(block=0, ix=20 + i, side=side, sol=sol, tokens=0.0, wallet=wallet, sec=i, spot=x * x / k))
    return Claim(key="pda:mint", time="2026-11-01T00:00:00Z", month="2026-11", split="test", claim_sol=5.0, p0=p0,
                 claim_ix=claim_ix, trades=tuple(trades))  # fmt: skip


def test_without_late_first_buyers_takes_out_the_bot_and_its_sells():
    moves = [("ahead", 1, 1.0), (BOT, 1, 10.0), ("a", 1, 2.0), (BOT, -1, 6.0), ("b", -1, 1.5), (BOT, -1, 4.5)]
    claim = _market(3e-8, moves)
    world_c = without_late_first_buyers(claim, n_ahead=1)
    assert world_c is not None
    assert [t.wallet for t in world_c.trades] == ["ahead", "a", "b"]
    expected = _market(3e-8, [m for m in moves if m[0] != BOT])
    for got, want in zip(world_c.trades, expected.trades):
        assert got.spot == pytest.approx(want.spot, rel=1e-12)
    assert world_c.trades[0] == claim.trades[0]  # what lands ahead of us is not touched


def test_a_first_or_nothing_sniper_that_bought_ahead_of_us_stays():
    claim = _market(3e-8, [(BOT, 1, 10.0), ("a", 1, 2.0), (BOT, -1, 10.0)])
    assert without_late_first_buyers(claim, n_ahead=1) is None


def test_nothing_to_take_out_when_no_such_sniper_buys():
    claim = _market(3e-8, [("a", 1, 2.0), ("b", -1, 1.0)])
    assert without_late_first_buyers(claim, n_ahead=0) is None


def test_a_claim_carries_its_venue_when_the_file_names_it(tmp_path):
    import json

    data = json.loads(FIXTURE.read_text())
    data["claims"][0]["venue"] = "amm"
    path = tmp_path / "claims.json"
    path.write_text(json.dumps(data))
    claims = load_claims(path)
    assert claims[0].venue == "amm" and claims[1].venue is None  # an older file has none: the price rule decides


def test_world_c_rebuilds_spots_in_the_claims_own_pool():
    moves = [("ahead", 1, 1.0), (BOT, 1, 10.0), ("a", 1, 2.0)]
    curve = _market(3e-8, moves)
    amm = Claim(**{**curve.__dict__, "venue": "amm"})
    got_curve, got_amm = without_late_first_buyers(curve, 1), without_late_first_buyers(amm, 1)
    assert got_amm.trades[1].spot != pytest.approx(got_curve.trades[1].spot, rel=1e-6)
