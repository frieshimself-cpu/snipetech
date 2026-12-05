"""The two readers compared on a day: its copies built from the vendor's files and from the tape (copylist check)."""

from __future__ import annotations

import math

import pyarrow as pa

KEY = ("wallet", "mint", "slot", "landing")  # one copy: a leader's buy in a coin's slot, at a landing
SAME = 0.001  # net1 values this close, SOL, are the same
EXAMPLES = 5  # keys shown of the copies on one side only
GROUPS = ("plain", "grad", "may")  # a matched copy's group: may on either side, else grad on either side, else plain


def _rows(t: pa.Table) -> dict[tuple, tuple]:
    """key -> (net1 or None for an unpriced copy, grad, may)."""
    cols = [t[c].to_pylist() for c in (*KEY, "net1", "grad", "may")]
    return {
        (w, m, int(s), land): (None if n is None or math.isnan(n) else float(n), bool(g), bool(y))
        for w, m, s, land, n, g, y in zip(*cols)
    }


def _num(x: float | None) -> float | None:
    return None if x is None else round(x, 6)


def keys(t: pa.Table) -> set[tuple]:
    """The copies' keys (KEY), as compare matches them."""
    return {(w, m, int(s), land) for w, m, s, land in zip(*(t[c].to_pylist() for c in KEY))}


def without(t: pa.Table, gone: set[tuple]) -> pa.Table:
    """The copies whose key is not in `gone` (check takes out of both sides what either source left out)."""
    if not gone or not t.num_rows:
        return t
    cols = (t[c].to_pylist() for c in KEY)
    return t.filter(pa.array([(w, m, int(s), land) not in gone for w, m, s, land in zip(*cols)], pa.bool_()))


def compare(a: pa.Table, b: pa.Table, top: int = 10) -> dict:
    """Copies `a` and `b` (day_copies tables of one day) matched by (wallet, mint, slot, landing).

    Gives the rows of each, how many match and how many are on one side only (with up to EXAMPLES keys each, in key
    order), and per group of the matched rows (`may`: a mayhem coin on either side, whose real SOL the tape does not
    keep; `grad`: else sold on the coin's pool on either side; `plain`: the rest, which the two readers price alike):
    its rows, how many have net1 more than SAME apart (an unpriced side counts, and is counted apart too) and the
    `top` largest differences (key, both values, a - b), an unpriced side first. Plain Python types only.
    """
    ra, rb = _rows(a), _rows(b)
    both = sorted(ra.keys() & rb.keys())
    only_a, only_b = sorted(ra.keys() - rb.keys()), sorted(rb.keys() - ra.keys())
    found: dict[str, dict] = {g: {"rows": 0, "null_one_side": 0, "diffs": []} for g in GROUPS}
    for k in both:
        (na, ga, ya), (nb, gb, yb) = ra[k], rb[k]
        g = found["may" if ya or yb else "grad" if ga or gb else "plain"]
        g["rows"] += 1
        if (na is None) != (nb is None):
            g["null_one_side"] += 1
            g["diffs"].append((math.inf, k, na, nb))
        elif na is not None and abs(na - nb) > SAME:
            g["diffs"].append((abs(na - nb), k, na, nb))
    groups = {}
    for name, g in found.items():
        diffs = sorted(g["diffs"], key=lambda d: (-d[0], d[1]))[: max(int(top), 0)]
        groups[name] = {
            "rows": g["rows"],
            "net1_differ": len(g["diffs"]),
            "net1_null_one_side": g["null_one_side"],
            "top": [
                {"key": list(k), "a": _num(na), "b": _num(nb), "diff": None if d == math.inf else _num(na - nb)}
                for d, k, na, nb in diffs
            ],
        }
    return {
        "rows_a": a.num_rows,
        "rows_b": b.num_rows,
        "matched": len(both),
        "only_a": len(only_a),
        "only_b": len(only_b),
        "examples_only_a": [list(k) for k in only_a[:EXAMPLES]],
        "examples_only_b": [list(k) for k in only_b[:EXAMPLES]],
        "groups": groups,
    }
