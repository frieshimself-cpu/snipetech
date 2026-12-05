"""The book's reading of the daily copy list (`copylist/list_<day>.json`, written by `snipetech copylist list`): the
wallets worth copying, one wallet per trader. This module reads the file and shapes it into the book's rows; the book
policy (book/policy.py) imports it, so it imports nothing from there."""

from __future__ import annotations

import math
from datetime import date, timedelta
from pathlib import Path

from ..config import BookConfig
from ..copylist import store as copylist_store

COPYLIST_SOURCE = "copylist"  # [book] source value that makes the book trade the copy list
COPYLIST_ARM = "copylist"  # the bid arm of the copy list's snipers; never handed out by verdict mode
COPYLIST_EXIT_NAME = "hold10-stop35"  # the exit the copy list's paper scored: sell all after 10 s, stop at -35 %
COPYLIST_EXIT_PARAMS: dict = {"max_hold_secs": 10.0, "stop_loss": 0.35, "copy_exit": False}


def latest_listing(folder: Path, today: date) -> tuple[date, dict] | None:
    """The newest of today's and yesterday's list, as (its day, the file). The newer file that exists decides: one that
    does not parse, or is not a dict with a `listed` list, gives None, never an older day's list."""
    for day in (today, today - timedelta(days=1)):
        try:
            listing = copylist_store.read_json(Path(folder), "list", day)
        except (ValueError, OSError):  # a broken or unreadable file is not read in part
            return None
        if listing is None:
            continue
        if not isinstance(listing, dict) or not isinstance(listing.get("listed"), list):
            return None
        return day, listing
    return None


def _listing_day(listing: dict) -> date:
    try:
        return date.fromisoformat(str(listing["day"]))
    except (KeyError, ValueError) as e:
        raise ValueError(f"the listing has no valid day: {listing.get('day')!r}") from e


def book_rows(listing: dict, min_leader_sol: float) -> list[dict]:
    """The book's rows from a listing: the best wallet of each trader (most copies, then the smallest address), best
    score first. Raises ValueError on an entry that cannot be read: a broken file is never used in part."""
    day = _listing_day(listing)
    plan = {"min_leader_sol": min_leader_sol, "lab_version": day.year * 10000 + day.month * 100 + day.day,
            "list_day": day.isoformat()}  # fmt: skip
    best: dict[str, tuple[int, str, dict]] = {}
    for entry in listing["listed"]:
        wallet = entry.get("wallet") if isinstance(entry, dict) else None
        if not wallet or not isinstance(wallet, str):
            raise ValueError(f"a listed entry has no wallet: {entry!r}")
        mean = entry.get("mean")
        if isinstance(mean, bool) or not isinstance(mean, (int, float)) or not math.isfinite(mean):
            raise ValueError(f"the mean of {wallet} is not a finite number: {mean!r}")
        copies = int(entry.get("copies") or 0)
        trader = str(entry.get("trader") or wallet)
        row = {"wallet": wallet, "score": float(mean), "trader": trader, "copies": copies, "copy_plan": dict(plan)}
        kept = best.get(trader)
        if kept is None or (copies, kept[1]) > (kept[0], wallet):  # more copies; on a tie the smaller address
            best[trader] = (copies, wallet, row)
    return sorted((v[2] for v in best.values()), key=lambda r: (-r["score"], r["wallet"]))


def trader_links(listing: dict) -> dict[str, list[str]]:
    """Each wallet of a trader with two or more listed wallets, mapped to that trader's other listed wallets (the
    `actors` input of BookInputs: no copy lands between one operator's own wallets)."""
    by_trader: dict[str, list[str]] = {}
    for entry in listing["listed"]:
        wallet = entry.get("wallet") if isinstance(entry, dict) else None
        if not wallet or not isinstance(wallet, str):
            raise ValueError(f"a listed entry has no wallet: {entry!r}")
        wallets = by_trader.setdefault(str(entry.get("trader") or wallet), [])
        if wallet not in wallets:
            wallets.append(wallet)
    return {w: [o for o in ws if o != w] for ws in by_trader.values() if len(ws) > 1 for w in ws}


def measured_arms(book: BookConfig) -> dict[str, dict]:
    """The bid arms the measure stage tells a fill's arm by: the book's arms, the copy list's own only while the book
    trades the copy list (else a verdict-mode send at that bid would be filed under an arm nobody runs)."""
    return {n: a for n, a in book.bid_arms.items() if n != COPYLIST_ARM or book.source == COPYLIST_SOURCE}
