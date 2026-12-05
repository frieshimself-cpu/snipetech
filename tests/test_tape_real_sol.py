"""The recorder keeps the curve's real SOL (5 Dec 2026, the copy list's tape reader).

A pump.fun curve's TradeEvent carries the curve's real SOL after the trade (`real_sol_reserves`,
solana/idl/pump.json). On a standard curve it is the virtual SOL less 30 SOL. On a mayhem curve it is not: its virtual
SOL is re-set at every swap (vs - rs runs from 0.01 to 2,000 SOL), and summing a coin's trades since its create gave
the real SOL back on 94 % of them only. The tape kept the real coins and not the real SOL; it keeps both now:
`Trade.r_quote_after`, the last column of `trades`. NULL (None) where it is not recorded (an event without the field,
a row written before, a PumpSwap or LaunchLab trade, a curve quoted in another token); 0 is a curve a sale emptied,
which holds no SOL (fix round 2)."""

import json
import sqlite3
from pathlib import Path

from snipetech.models import Trade
from snipetech.solana.normalize import normalize
from snipetech.solana.programs import PUMP_PROGRAM
from snipetech.solana.tx import RawEvent, TxEvents, extract_from_transaction
from snipetech.store import SCHEMA, Store, table_columns
from tests.test_decode import by_prefix

EVENT = json.loads((Path(__file__).parent / "fixtures" / "pump_buy_v3_template.json").read_text())["trade_event"]
FOREIGN_QUOTE = "XsDoVfqeBukxuZHWhdvWHBhgEHjGNst4MLodqsJHzoB"  # the tokenized stock of tests/fixtures/tx/5a9f4Bh3...


def _normalized(fields: dict):
    """One TradeEvent in a transaction of its own, as the recorder normalizes it (foreign trades kept apart)."""
    tx = TxEvents(
        "S" * 64, 471_000_000, 1_763_868_121, fields["user"], [RawEvent(PUMP_PROGRAM, "TradeEvent", fields, 0)]
    )
    return normalize(tx, 3, {}, foreign=True)


def test_curve_trade_keeps_real_sol():
    """The landed 23 Nov buy of tests/fixtures/pump_buy_v3_template.json: its real SOL is 11,397,777,774 lamports, the
    virtual SOL less 30 SOL. A sale that empties the curve leaves it no SOL: recorded 0, a real zero. The rows of
    another venue and a curve quoted in another token record none (None)."""
    buy = {**EVENT, "is_buy": True}
    (t,) = _normalized(buy).trades
    assert t.r_quote_after == EVENT["real_sol_reserves"] == 11_397_777_774
    assert t.q_after - t.r_quote_after == 30_000_000_000  # a standard curve
    assert (t.r_base_after, t.q_after) == (EVENT["real_token_reserves"], EVENT["virtual_sol_reserves"])
    emptied = {**EVENT, "is_buy": False, "real_sol_reserves": 0, "virtual_sol_reserves": 30_000_000_000}
    (t,) = _normalized(emptied).trades
    assert t.r_quote_after == 0 and t.q_after == 30_000_000_000
    # a curve quoted in another token: amounts in that token's units, never SOL, whatever the event's real SOL says
    foreign = {**buy, "quote_mint": FOREIGN_QUOTE, "quote_amount": 5_000, "virtual_quote_reserves": 9_000}
    out = _normalized(foreign)
    assert out.trades == [] and [(x.quote_mint, x.r_quote_after) for x in out.foreign] == [(FOREIGN_QUOTE, None)]
    # PumpSwap: three buys through a router (test_decode's pre-trade reserves)
    sig, tx = by_prefix("3kz7PFEU")
    amm = normalize(extract_from_transaction(tx, sig)).trades
    assert amm and {(x.venue, x.r_quote_after) for x in amm} == {("amm", None)}
    assert Trade.__dataclass_fields__["r_quote_after"].default is None


def test_an_event_without_real_sol_is_not_recorded(tmp_path):
    """An event of the layout before the field (older events end early: test_decode) carries no real SOL: its trade
    records None and the store NULL, which the copy list's tape reader takes as not recorded, never as a curve a sale
    emptied (0)."""
    old = {k: v for k, v in {**EVENT, "is_buy": True}.items() if k != "real_sol_reserves"}
    (t,) = _normalized(old).trades
    assert t.r_quote_after is None and t.q_after == EVENT["virtual_sol_reserves"]
    st = Store(tmp_path / "t.db")
    try:
        st.add_trades([t])
        assert st._q("SELECT q_after, r_quote_after FROM trades") == [(EVENT["virtual_sol_reserves"], None)]
    finally:
        st.close()


def test_trades_gain_real_sol_column(tmp_path):
    """`r_quote_after INTEGER`, nullable with no default: the last column of `trades` in a new file and in one made
    before it, where opening the file adds it (a schema change alone, as for the fee record's columns: the server's
    table is tens of GB). The rows written before read NULL, not recorded (0 is a curve a sale emptied). `add_trades`
    writes it, NULL where a trade has none; the readers that build a Trade from a row keep their places (the column is
    not one of theirs) and leave it None."""
    cols = table_columns()["trades"]
    assert cols[-1] == "r_quote_after"
    new = Store(tmp_path / "new.db")
    try:
        info = new._q("PRAGMA table_info(trades)")
        assert [r[1] for r in info] == list(cols)
        assert tuple(info[-1][1:5]) == ("r_quote_after", "INTEGER", 0, None)  # nullable, no default
    finally:
        new.close()
    # the server's file: the trades table as created, the fee record's columns added since, no real SOL
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.executescript(SCHEMA)
    for col, typ in (("payer", "TEXT"), ("priority", "INTEGER"), ("tip", "INTEGER"), ("tip_learned", "INTEGER")):
        con.execute(f"ALTER TABLE trades ADD COLUMN {col} {typ}")
    assert "r_quote_after" not in {r[1] for r in con.execute("PRAGMA table_info(trades)")}
    con.execute("INSERT INTO trades (sig, ev, slot, pos, ts, mint, venue, user, is_buy, quote, base, fee, fee_bps, "
                "q_after, b_after) VALUES ('old', 0, 1, 0, 1, 'M', 'curve', 'U', 1, 5, 5, 0, 125, 9, 9)")  # fmt: skip
    con.commit()
    con.close()
    st = Store(db)
    try:
        assert [r[1] for r in st._q("PRAGMA table_info(trades)")] == list(cols)  # the places of a new file
        assert st._q("SELECT sig, r_quote_after FROM trades") == [("old", None)]

        def made(sig, slot, real):
            return Trade(sig=sig, ev=0, slot=slot, pos=0, ts=slot, mint="M", venue="curve", user="U", is_buy=True,
                         quote=5, base=5, fee=0, fee_bps=125, q_after=31_000_000_005, b_after=9, r_base_after=7,
                         ix="buy", r_quote_after=real)  # fmt: skip

        st.add_trades([made("new", 2, 1_000_000_005), made("emptied", 3, 0), made("none", 4, None)])
        got = st._q("SELECT sig, r_quote_after FROM trades ORDER BY slot")
        assert got == [("old", None), ("new", 1_000_000_005), ("emptied", 0), ("none", None)]
        back = [x for x in st.trades_for_mint("M") if x.sig == "new"]
        assert [(x.q_after, x.r_base_after, x.ix, x.r_quote_after) for x in back] == [(31_000_000_005, 7, "buy", None)]
        assert st.schema_gaps() == []
    finally:
        st.close()
    # an hourly copy taken before the column still serves the labs: the copy list's tape reader alone reads it, and
    # it reads a copy without it as not recorded
    Store(tmp_path / "copy.db").close()
    con = sqlite3.connect(tmp_path / "copy.db")
    con.execute("ALTER TABLE trades DROP COLUMN r_quote_after")
    con.commit()
    con.close()
    copy = Store(tmp_path / "copy.db", readonly=True)
    try:
        assert copy.schema_gaps() == [] and copy.has_columns("trades", ("r_quote_after",)) is False
    finally:
        copy.close()
