"""The landing test of the live copier: did the copy list's first buys land first or one behind the copied wallet?

Pure: `landing_verdict` judges the arm's buy fills (measure/ wrote them); `snipetech copylist landing` reads them.
It trades nothing and writes nothing."""

from statistics import median
from typing import Any

NEED = 10  # buys the test judges
PASS_AT = 7  # of them that must land first or one behind
LANDED_BEHIND = 1  # trades_behind of 0 (first) or 1 (one behind) counts as landed


def landing_verdict(rows: list[dict[str, Any]], need: int = NEED, pass_at: int = PASS_AT) -> dict[str, Any]:
    """`rows`: the arm's buy fills in time order (`ts`, `sig`, `wallet_copied`, `trades_behind`, None when unknown).
    Judges the first `need`. A None place is unknown and never counts as landed. verdict: `waiting` while fewer than
    `need` fills exist, `pass` at `pass_at` or more landed, `fail` otherwise."""
    judged = rows[:need]
    known = [r["trades_behind"] for r in judged if r.get("trades_behind") is not None]
    landed = sum(1 for b in known if b <= LANDED_BEHIND)
    if len(rows) < need:
        verdict = "waiting"
    else:
        verdict = "pass" if landed >= pass_at else "fail"
    return {
        "fills": len(rows),
        "judged": len(judged),
        "first_or_one_behind": landed,
        "unknown": len(judged) - len(known),
        "median_behind": median(known) if known else None,
        "verdict": verdict,
        "rows": judged,
    }
