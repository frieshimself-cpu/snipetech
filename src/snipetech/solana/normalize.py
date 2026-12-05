"""Turn decoded pump.fun / PumpSwap events into normalized Launch/Trade records.

Semantics verified against mainnet transactions (see tests/test_decode.py):

* Bonding curve `TradeEvent`: `virtual_*_reserves` are *after* the trade. The trader
  pays `sol_amount + fee + creator_fee` on a buy and receives
  `sol_amount - fee - creator_fee` on a sell (buyback is a share *of* `fee`).
* PumpSwap `BuyEvent`/`SellEvent`: `pool_*_token_reserves` are *before* the trade and
  pricing uses effective quote reserves `pool_quote + virtual_quote_reserves` (signed).
  The LP fee stays in the pool and the protocol fee never does; the creator and buyback fees
  leave it in the v1 instructions and stay in its quote vault in the `*_v2` ones.
"""

from __future__ import annotations

from ..models import AMM, CURVE, LAUNCHLAB, Completion, Launch, Migration, Normalized, Trade
from .programs import SOL_QUOTES, WSOL_MINT
from .tx import RawEvent, TxEvents


def _ceil_div(a: int, b: int) -> int:
    return -(-a // b)


def normalize(
    tx: TxEvents,
    pos: int = 0,
    known_pools: dict[str, tuple[str, str]] | None = None,
    foreign: bool = False,
) -> Normalized:
    """`foreign`: also return trades quoted in another token (DJT, wXRP, PUMP...) in `.foreign`,
    in that token's units. They never appear in `.trades`, which stays SOL-denominated."""
    # the instruction's own accounts are authoritative (some pools are quoted in another token, not SOL): this
    # transaction's pools are looked up before the caller's. The caller's table is read by key and never copied or
    # changed: the recorder hands over every pool it knows (48,340 on 11 Nov), and a copy of them for every transaction,
    # freed on return, was 1.7 ms of the 2.7 ms an update cost it.
    own: dict[str, tuple[str, str]] = dict(tx.pool_mints)
    for p, (b, q, _) in tx.ll_pools.items():
        own[p] = (b, q)
    callers = known_pools if known_pools is not None else {}

    def pool_of(pool: str) -> tuple[str, str] | None:
        mapping = own.get(pool)
        return mapping if mapping is not None else callers.get(pool)

    out = Normalized([], [], [], [], {}, set())
    out.pools.update(own)

    for ev in tx.events:
        name, f = ev.name, ev.fields
        if name == "CreateEvent":
            out.launches.append(_launch(tx, f))
        elif name == "TradeEvent":
            t = _curve_trade(tx, ev, pos)
            if t is not None:
                out.trades.append(t)
            elif foreign:
                out.foreign.append(_foreign_curve_trade(tx, ev, pos))
        elif name == "PostCompleteBuyEvent":
            t = _post_complete_trade(tx, ev, pos)
            if t is not None:
                out.trades.append(t)
        elif name == "CompleteEvent":
            if f.get("quote_mint", WSOL_MINT) in SOL_QUOTES:
                out.completions.append(Completion(f["mint"], tx.slot, f.get("timestamp") or tx.block_time or 0, tx.signature))
        elif name == "CompletePumpAmmMigrationEvent":
            if f.get("quote_mint", WSOL_MINT) in SOL_QUOTES:
                out.migrations.append(
                    Migration(f["mint"], f["pool"], tx.slot, f.get("timestamp") or tx.block_time or 0, tx.signature)
                )
                own[f["pool"]] = (f["mint"], WSOL_MINT)
                out.pools[f["pool"]] = (f["mint"], WSOL_MINT)
        elif name == "CreatePoolEvent":
            out.pools[f["pool"]] = (f["base_mint"], f["quote_mint"])
            own[f["pool"]] = (f["base_mint"], f["quote_mint"])
        elif name == "LaunchLabPoolCreateEvent":
            mapping = pool_of(f["pool_state"])
            if mapping is None:
                out.unresolved_pools.add(f["pool_state"])
            else:
                out.launches.append(_launchlab_launch(tx, f, *mapping))
        elif name == "LaunchLabTradeEvent":
            mapping = pool_of(f["pool_state"])
            if mapping is None:
                out.unresolved_pools.add(f["pool_state"])
                continue
            t = _launchlab_trade(tx, ev, pos, mapping[0])
            if mapping[1] in SOL_QUOTES:
                out.trades.append(t)
            elif foreign:
                t.quote_mint = mapping[1]
                out.foreign.append(t)

    # PumpSwap trades need the pool -> mint mapping, which may come from this tx's
    # instruction accounts, a CreatePool/Migration event, or the caller's cache.
    for ev in tx.events:
        if ev.name in ("BuyEvent", "SellEvent"):
            pool = ev.fields["pool"]
            mapping = pool_of(pool)
            if mapping is None:
                out.unresolved_pools.add(pool)
                continue
            base_mint, quote_mint = mapping
            if quote_mint not in SOL_QUOTES:
                if foreign:
                    t = _amm_trade(tx, ev, pos, base_mint)
                    t.quote_mint = quote_mint
                    out.foreign.append(t)
                continue
            out.trades.append(_amm_trade(tx, ev, pos, base_mint))
    if tx.priority is not None or tx.tip is not None:  # the transaction's fee record, on each of its trades
        payer = tx.fee_payer
        for t in (*out.trades, *out.foreign):
            t.priority, t.tip, t.tip_learned = tx.priority, tx.tip, tx.tip_learned
            if payer and payer != t.user:
                t.payer = payer
    return out


def _launchlab_launch(tx: TxEvents, f: dict, mint: str, quote_mint: str) -> Launch:
    p = f.get("base_mint_param") or {}
    payer = tx.ll_pools.get(f["pool_state"], ("", "", ""))[2]
    return Launch(
        mint=mint, user=payer or f["creator"], creator=f["creator"], name=p.get("name", ""), symbol=p.get("symbol", ""),
        uri=p.get("uri", ""), bonding_curve=f["pool_state"], slot=tx.slot, ts=tx.block_time or 0, sig=tx.signature,
        quote_mint="" if quote_mint in SOL_QUOTES else quote_mint,
    )  # fmt: skip


def _launchlab_trade(tx: TxEvents, ev: RawEvent, pos: int, mint: str) -> Trade:
    """LaunchLab curve: constant product on virtual + real reserves. A buy's `amount_in` includes
    the fees; a sell's `amount_out` is what the trader receives after them."""
    f = ev.fields
    fee = int(f["protocol_fee"]) + int(f["platform_fee"]) + int(f["creator_fee"]) + int(f.get("share_fee") or 0)
    is_buy = f["trade_direction"] == "Buy"
    quote = int(f["amount_in"]) - fee if is_buy else int(f["amount_out"]) + fee
    return Trade(
        sig=tx.signature, ev=ev.index, slot=tx.slot, pos=pos, ts=tx.block_time or 0, mint=mint, venue=LAUNCHLAB,
        user=tx.ll_pools.get(f["pool_state"], ("", "", ""))[2], is_buy=is_buy, quote=quote,
        base=int(f["amount_out"]) if is_buy else int(f["amount_in"]), fee=fee, fee_bps=fee * 10_000 // max(quote, 1),
        q_after=int(f["virtual_quote"]) + int(f["real_quote_after"]),
        b_after=int(f["virtual_base"]) - int(f["real_base_after"]),
        r_base_after=int(f["total_base_sell"]) - int(f["real_base_after"]), ix=ev.ix_name,
    )  # fmt: skip


def _launch(tx: TxEvents, f: dict) -> Launch:
    return Launch(
        mint=f["mint"],
        user=f.get("user", ""),
        creator=f.get("creator") or f.get("user", ""),
        name=f.get("name", ""),
        symbol=f.get("symbol", ""),
        uri=f.get("uri", ""),
        bonding_curve=f.get("bonding_curve", ""),
        slot=tx.slot,
        ts=f.get("timestamp") or tx.block_time or 0,
        sig=tx.signature,
        token_program=f.get("token_program", ""),
        mayhem=bool(f.get("is_mayhem_mode", False)),
        holder_reward=bool(f.get("is_holder_reward", False)),
        quote_mint=f.get("quote_mint", ""),
    )


def _curve_trade(tx: TxEvents, ev: RawEvent, pos: int) -> Trade | None:
    f = ev.fields
    if f.get("quote_mint", WSOL_MINT) not in SOL_QUOTES:
        return None  # USDC / pump-coin paired curve: not SOL-denominated
    return _curve_trade_from(tx, ev, pos, int(f["sol_amount"]), int(f["virtual_sol_reserves"]))


def _real_sol(f: dict) -> int | None:
    """The curve's real SOL after the trade (the event's real_sol_reserves): 0 when a sale emptied the curve, None
    when the event has no such field (the layout before it): not recorded, never read as an emptied curve."""
    real = f.get("real_sol_reserves")
    return None if real is None else int(real)


def _curve_trade_from(tx: TxEvents, ev: RawEvent, pos: int, quote: int, q_after: int) -> Trade:
    f = ev.fields
    fee = int(f.get("fee") or 0) + int(f.get("creator_fee") or 0)
    fee_bps = int(f.get("fee_basis_points") or 0) + int(f.get("creator_fee_basis_points") or 0)
    return Trade(
        sig=tx.signature,
        ev=ev.index,
        slot=tx.slot,
        pos=pos,
        ts=f.get("timestamp") or tx.block_time or 0,
        mint=f["mint"],
        venue=CURVE,
        user=f["user"],
        is_buy=bool(f["is_buy"]),
        quote=quote,
        base=int(f["token_amount"]),
        fee=fee,
        fee_bps=fee_bps,
        q_after=q_after,
        b_after=int(f["virtual_token_reserves"]),
        r_base_after=int(f.get("real_token_reserves") or 0),
        ix=f.get("ix_name") or ev.ix_name,
        r_quote_after=_real_sol(f),
    )


def _foreign_curve_trade(tx: TxEvents, ev: RawEvent, pos: int) -> Trade:
    """A curve quoted in another token: same shape as a SOL trade, amounts in quote-token units."""
    f = ev.fields
    t = _curve_trade_from(tx, ev, pos, int(f.get("quote_amount") or 0), int(f.get("virtual_quote_reserves") or 0))
    t.quote_mint = f["quote_mint"]
    t.r_quote_after = None  # its real reserve is in the quote token's units: no real SOL to keep
    return t


def _post_complete_trade(tx: TxEvents, ev: RawEvent, pos: int) -> Trade | None:
    """The pool part of a synthetic-migration buy (v3 buy that empties the curve)."""
    f = ev.fields
    if f.get("quote_mint", WSOL_MINT) not in SOL_QUOTES:
        return None
    base_out = int(f["base_out"])
    if base_out <= 0:
        return None
    fee = int(f.get("fee") or 0) + int(f.get("creator_fee") or 0)
    fee_bps = int(f.get("fee_basis_points") or 0) + int(f.get("creator_fee_basis_points") or 0)
    return Trade(
        sig=tx.signature,
        ev=ev.index,
        slot=tx.slot,
        pos=pos,
        ts=f.get("timestamp") or tx.block_time or 0,
        mint=f["mint"],
        venue=AMM,
        user=f["user"],
        is_buy=True,
        quote=int(f["quote_in"]),
        base=base_out,
        fee=fee,
        fee_bps=fee_bps,
        q_after=int(f["pool_quote_reserves_after"]),
        b_after=int(f["pool_base_reserves_after"]),
        ix="post_complete_buy",
    )


def _amm_trade(tx: TxEvents, ev: RawEvent, pos: int, mint: str) -> Trade:
    f = ev.fields
    base_before = int(f["pool_base_token_reserves"])
    quote_before = int(f["pool_quote_token_reserves"]) + int(f.get("virtual_quote_reserves") or 0)
    lp_fee = int(f.get("lp_fee") or 0)
    fee = lp_fee + int(f.get("protocol_fee") or 0) + int(f.get("coin_creator_fee") or 0)
    fee_bps = (
        int(f.get("lp_fee_basis_points") or 0)
        + int(f.get("protocol_fee_basis_points") or 0)
        + int(f.get("coin_creator_fee_basis_points") or 0)
    )
    ix = f.get("ix_name") or ev.ix_name  # a SellEvent has no ix_name field: the instruction's own name
    # The *_v2 instructions keep the coin creator's fee and the buyback fee in the pool's quote vault, which prices the
    # next trade (audit 22 Nov: 5,481,969 lamports after a 0.57 SOL buy_exact_quote_in_v2); v1 pays both out.
    kept = int(f.get("coin_creator_fee") or 0) + int(f.get("buyback_fee") or 0) if (ix or "").endswith("_v2") else 0
    if ev.name == "BuyEvent":
        base = int(f["base_amount_out"])
        # Constant-product quote for the tokens received; exact for every buy flavour.
        quote = _ceil_div(quote_before * base, base_before - base) if base_before > base else int(f["quote_amount_in"])
        q_after, b_after = quote_before + quote + lp_fee + kept, base_before - base
        is_buy = True
    else:
        base = int(f["base_amount_in"])
        quote = int(f["quote_amount_out"])
        q_after, b_after = quote_before - quote + lp_fee + kept, base_before + base
        is_buy = False
    return Trade(
        sig=tx.signature,
        ev=ev.index,
        slot=tx.slot,
        pos=pos,
        ts=f.get("timestamp") or tx.block_time or 0,
        mint=mint,
        venue=AMM,
        user=f["user"],
        is_buy=is_buy,
        quote=quote,
        base=base,
        fee=fee,
        fee_bps=fee_bps,
        q_after=q_after,
        b_after=b_after,
        ix=ix,
    )
