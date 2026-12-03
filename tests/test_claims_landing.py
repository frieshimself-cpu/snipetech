"""Where our buy lands after a claim (snipetech.claims.landing): in the claim's own block within 50 transactions of it,
or first in the next block, and the price we buy at."""

import json
from pathlib import Path

import pytest

from snipetech.claims.events import Claim, Trade, load_claims
from snipetech.claims.landing import CLAIM_BLOCK, NEXT_BLOCK_FIRST, Landing, entry, slot_seconds

FIXTURES = Path(__file__).parent / "fixtures" / "claims"


def _claim(trades: list[tuple[int, int, float]], p0: float = 3e-8, claim_ix: int = 10) -> Claim:
    return Claim(key="pda:mint", time="2026-11-01T00:00:00Z", month="2026-11", split="test", claim_sol=5.0, p0=p0,
                 claim_ix=claim_ix,
                 trades=tuple(Trade(block=b, ix=ix, side=1, sol=1.0, tokens=0.0, wallet="w", sec=b, spot=s)
                              for b, ix, s in trades))  # fmt: skip


def test_the_two_landings():
    assert (CLAIM_BLOCK.block, CLAIM_BLOCK.gap) == (0, 50)
    assert (NEXT_BLOCK_FIRST.block, NEXT_BLOCK_FIRST.at_start) == (1, True)


def test_claim_block_landing_counts_the_trades_within_the_gap():
    claim = _claim([(0, 30, 3.1e-8), (0, 59, 3.2e-8), (0, 61, 3.3e-8), (1, 0, 3.4e-8)])
    e = entry(claim, CLAIM_BLOCK)
    assert e.n_ahead == 2 and e.spot == 3.2e-8 and e.t_in == 0.0
    assert e.rise == pytest.approx(3.2 / 3.0 - 1)


def test_next_block_first_lands_behind_the_whole_claim_block():
    claim = _claim([(0, 30, 3.1e-8), (0, 900, 3.3e-8), (1, 0, 3.4e-8), (2, 5, 3.5e-8)])
    e = entry(claim, NEXT_BLOCK_FIRST)
    assert e.n_ahead == 2 and e.spot == 3.3e-8
    assert e.t_in == pytest.approx(slot_seconds("2026-11"))


def test_the_end_of_a_later_block():
    claim = _claim([(0, 30, 3.1e-8), (1, 0, 3.4e-8), (2, 5, 3.5e-8)])
    e = entry(claim, Landing("end of next block", 1))
    assert e.n_ahead == 2 and e.spot == 3.4e-8


def test_no_trade_ahead_buys_at_the_claim_price():
    e = entry(_claim([(1, 4, 3.4e-8)]), CLAIM_BLOCK)
    assert e.n_ahead == 0 and e.spot == 3e-8 and e.rise == 0.0


def test_slot_seconds_of_a_month_past_the_table_is_the_last_known():
    assert slot_seconds("2027-03") == slot_seconds("2026-12")


def test_real_claims_land_where_the_research_put_them():
    research = json.loads((FIXTURES / "claims_3_research.json").read_text())["landings"]
    for claim in load_claims(FIXTURES / "claims_3.json"):
        for landing in (CLAIM_BLOCK, NEXT_BLOCK_FIRST):
            want = research[f"{claim.key[:12]}|{landing.name}"]
            e = entry(claim, landing)
            assert e.n_ahead == want["n_ahead"]
            assert e.rise == pytest.approx(want["rise"], abs=1e-12)
            assert e.t_in == pytest.approx(want["t_in"], abs=1e-12)
