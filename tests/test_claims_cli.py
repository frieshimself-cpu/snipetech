"""`snipetech claims`: the named plans, a plan scored on a claims file, and the OKTech settings of a plan (printed only:
the command never sends anything)."""

import json
from pathlib import Path

import pytest

from snipetech import cli
from snipetech.claims.events import load_claims
from snipetech.claims.plan import score
from snipetech.claims.plans import PLANS

FIXTURE = Path(__file__).parent / "fixtures" / "claims" / "claims_3.json"


def test_plans_lists_every_named_plan(capsys):
    assert cli.main(["claims", "plans", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert sorted(p["name"] for p in out["plans"]) == sorted(PLANS)
    assert all(p["layers"] for p in out["plans"])


def test_score_gives_each_claims_result_and_the_days(capsys):
    name = min(PLANS)
    assert cli.main(["claims", "score", "--claims", str(FIXTURE), "--plan", name, "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    want = {c.key: score(PLANS[name], c) for c in load_claims(FIXTURE)}
    got = {r["key"]: r["sol"] for r in out["claims"]}
    assert got == want
    assert out["summary"]["total"] == sum(v for v in want.values() if v is not None)
    assert out["plan"] == name and out["landing"] == PLANS[name].landing.name


def test_score_at_another_landing_and_world(capsys):
    name = min(PLANS)
    args = ["claims", "score", "--claims", str(FIXTURE), "--plan", name, "--landing", "claim-block", "--world", "A"]
    assert cli.main([*args, "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["landing"] == "claim block" and out["world"] == "A"


def test_oktech_prints_the_settings_and_sends_nothing(capsys):
    name = min(PLANS)
    assert cli.main(["claims", "oktech", "--plan", name, "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["snipers"] and all(s["config"]["mode"] == "claimsniper" for s in out["snipers"])
    assert cli.main(["claims", "oktech", "--plan", name]) == 0
    assert "nothing was sent" in capsys.readouterr().out


def test_oktech_defaults_to_a_cap_of_20_and_100k_compute_units(capsys):
    # The CLI must not put back the old cap of 10 over the plan's own defaults (research run of 3 Dec, T6, checked).
    assert cli.main(["claims", "oktech", "--plan", min(PLANS), "--json"]) == 0
    cfgs = [s["config"] for s in json.loads(capsys.readouterr().out)["snipers"]]
    assert all(c["totalSnipes"] == 20 and c["extraParams"]["computeUnits"] == 100_000 for c in cfgs)
    assert (
        cli.main(["claims", "oktech", "--plan", min(PLANS), "--max-buys", "12", "--compute-units", "0", "--json"]) == 0
    )
    cfgs = [s["config"] for s in json.loads(capsys.readouterr().out)["snipers"]]
    assert all(c["totalSnipes"] == 12 and "computeUnits" not in c["extraParams"] for c in cfgs)


def test_oktech_takes_the_plans_tip_unless_one_is_given(capsys):
    assert cli.main(["claims", "oktech", "--plan", "claims-10", "--json"]) == 0
    assert {s["config"]["tipAmount"] for s in json.loads(capsys.readouterr().out)["snipers"]} == {0.05}
    assert cli.main(["claims", "oktech", "--plan", "claims-10", "--tip", "0.002", "--json"]) == 0
    assert {s["config"]["tipAmount"] for s in json.loads(capsys.readouterr().out)["snipers"]} == {0.002}


def test_an_unknown_plan_is_an_error(capsys):
    assert cli.main(["claims", "oktech", "--plan", "no-such-plan"]) == 2
    assert "no-such-plan" in capsys.readouterr().err


def _claim_chain(monkeypatch) -> tuple[str, str]:
    """A claim, our buy 31 places behind it and the claim bot's behind ours, served as the node (read-only: the chain
    here is the tests' own). Returns our wallet and a start time a minute before."""
    from datetime import UTC, datetime

    from snipetech.claims.events import FIRST_OR_NOTHING
    from snipetech.solana.rpc import SolanaRpc

    from .chain import Chain, claim, distribute, key, noise, swap

    me, coin, pda, s = key("the test sniper"), key("a claimed coin"), key("its social fee address"), 480_000_100
    chain = Chain()
    chain.put(s - 300, distribute("payout", coin, pda, sol=0.8))
    chain.put(s, *(noise(f"n{i}", key(f"x{i}")) for i in range(100)))
    chain.put(s, claim("claim", key("a user"), pda, sol=0.8))
    chain.put(s, *(noise(f"m{i}", key(f"y{i}")) for i in range(30)))
    chain.put(s, swap("ours", me, coin, tokens=3_000_000_000, sol=0.1, priority=0.001, tip=0.002))
    chain.put(s, swap("bot", FIRST_OR_NOTHING[0], coin, tokens=150_000_000_000, sol=20.0))
    chain.put(s, *(noise(f"k{i}", key(f"z{i}")) for i in range(168)))

    async def close():
        return None

    chain.close = close
    monkeypatch.setattr(SolanaRpc, "from_config", classmethod(lambda cls, cfg: chain))
    return me, datetime.fromtimestamp(chain.ts(s) - 60, UTC).strftime("%Y-%m-%d %H:%M:%S")


def test_check_grades_the_wallets_buys_off_the_chain(capsys, monkeypatch):
    """`snipetech claims check`: the landing test's buys, each in milliseconds after its claim, and the verdict so far."""
    from snipetech.claims.events import FIRST_OR_NOTHING

    me, since = _claim_chain(monkeypatch)
    assert cli.main(["claims", "check", "--wallet", me, "--since", since, "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    (row,) = out["rows"]
    assert row["class"] == "A" and row["claim"]["linked"] and row["bots_after_us"] == [FIRST_OR_NOTHING[0]]
    assert out["grade"]["verdict"] == "so far" and out["grade"]["within_25ms"] == 1 and out["wallet"] == me
    from snipetech.claims.landing_check import value_share

    assert out["grade"]["ahead_in_claim_block"] == 1  # in the claim's block, let through, the claim bot behind it
    assert out["grade"]["value_share"] == value_share(row["ms"])  # 22 ms after the claim keeps nearly all of it
    assert cli.main(["claims", "check", "--wallet", me, "--since", since]) == 0
    assert "1 of 10 buys so far" in capsys.readouterr().out


def test_check_needs_a_start(capsys):
    assert cli.main(["claims", "check", "--wallet", "x"]) == 2
    assert "--since" in capsys.readouterr().err


def test_check_splits_the_buys_into_the_arms_of_a_two_tip_test(capsys, monkeypatch):
    """`--arm "<UTC time>=<name>"`, once per switch: from that time on, buys belong to that arm (a test of two tips
    alternates them on a schedule written in docs/live-recipe.md before it starts); each arm is graded on its own."""
    me, since = _claim_chain(monkeypatch)
    args = ["claims", "check", "--wallet", me, "--since", since, "--arm", f"{since}=tip 0.002", "--arm",
            "2030-01-01 00:00=tip 0.05"]  # fmt: skip
    assert cli.main([*args, "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    (row,) = out["rows"]
    assert row["arm"] == "tip 0.002" and row["bid"]["tip_sol"] == 0.002 and row["bid"]["tip_to"] == "nozomi"
    assert list(out["arms"]) == ["tip 0.002", "tip 0.05"]
    assert out["arms"]["tip 0.002"]["buys"] == 1 and out["arms"]["tip 0.05"]["buys"] == 0
    assert cli.main(args) == 0
    text = capsys.readouterr().out
    assert "1 of 10 buys so far" in text and "tip 0.002: 1 buys" in text and "tip 0.05: 0 buys" in text


@pytest.mark.parametrize("arm", ["tip 0.05", "2026-12-05 00:00=", "the fifth=tip 0.05"])
def test_an_arm_needs_a_utc_time_and_a_name(capsys, arm):
    assert cli.main(["claims", "check", "--wallet", "x", "--since", "2026-12-05 00:00", "--arm", arm]) == 2
    assert "--arm" in capsys.readouterr().err
