"""Shared synthetic day tables of the copylist tests."""

import pyarrow as pa

SIZES = ("02", "1", "2")
F32 = pa.float32()


def table(rows) -> pa.Table:
    """A day's table from dicts; unnamed columns get defaults (a non-launch C1 row, no race, nets null)."""
    d = {
        "wallet": pa.string(),
        "mint": pa.string(),
        "slot": pa.int64(),
        "ts": pa.float64(),
        "landing": pa.string(),
        "between": pa.int64(),
        "launch": pa.bool_(),
        "race_gap0": pa.bool_(),
    }
    cols = {
        k: [r.get(k, v) for r in rows]
        for k, v in {
            "wallet": "w",
            "mint": "m",
            "slot": 100,
            "ts": 0.0,
            "landing": "C1",
            "between": 0,
            "launch": False,
            "race_gap0": False,
        }.items()
    }
    out = {k: pa.array(cols[k], t) for k, t in d.items()}
    for s in SIZES:
        for tag in (s, s + "m"):
            out[f"net{tag}"] = pa.array([r.get(f"net{tag}") for r in rows], F32)
    return pa.table(out)


def c1(wallet, net1, mint="m", slot=100, **kw):
    return {"wallet": wallet, "mint": mint, "slot": slot, "net1": net1, "net1m": net1, **kw}
