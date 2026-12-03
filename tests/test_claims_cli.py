"""`snipetech claims`: the named plans, a plan scored on a claims file, and the OKTech settings of a plan (printed only:
the command never sends anything)."""

import json
from pathlib import Path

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


def test_an_unknown_plan_is_an_error(capsys):
    assert cli.main(["claims", "oktech", "--plan", "no-such-plan"]) == 2
    assert "no-such-plan" in capsys.readouterr().err
