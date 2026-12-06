"""The book's reading of the daily copy list (`copylist/list_<day>.json`, written by `snipetech copylist list`): the
wallets worth copying, one wallet per trader. This module reads the file and shapes it into the book's rows; the book
policy (book/policy.py) imports it, so it imports nothing from there."""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable
from datetime import date, timedelta
from pathlib import Path

from ..config import BookConfig
from ..copylist import store as copylist_store

COPYLIST_SOURCE = "copylist"  # [book] source value that makes the book trade the copy list
COPYLIST_ARM = "copylist"  # the bid arm of the copy list's snipers; never handed out by verdict mode
COPYLIST_EXIT_NAME = "hold10-stop35"  # the exit the copy list's paper scored: sell all after 10 s, stop at -35 %
COPYLIST_EXIT_PARAMS: dict = {"max_hold_secs": 10.0, "stop_loss": 0.35, "copy_exit": False}
DROPPED_SELF = "dropped by the owner"  # why a wallet the owner dropped gets no sniper (dropped_traders)


def list_file(folder: Path, day: date) -> Path:
    """The list file of `day`, named as `copylist list` writes it (copylist/store.py)."""
    return copylist_store._path(Path(folder), "list", day, "json")


def latest_listing(folder: Path, today: date) -> tuple[date, dict] | None:
    """The newest of today's and yesterday's list, as (its day, the file). The newer file that exists decides: one that
    does not parse, or is not a dict with a `listed` list (JSON null among them), gives None, never an older day's
    list."""
    for day in (today, today - timedelta(days=1)):
        try:
            if not list_file(folder, day).exists():
                continue
            listing = copylist_store.read_json(Path(folder), "list", day)
        except (ValueError, OSError):  # a broken or unreadable file is not read in part
            return None
        if not isinstance(listing, dict) or not isinstance(listing.get("listed"), list):
            return None
        return day, listing
    return None


def window_short(listing: dict, min_days: int) -> str | None:
    """Why a copy list is not traded for the days it was chosen from, or None: it is traded only when its days found
    (`window_days.found`, written by `copylist list`; a partial day counts as found) hold at least min(its rule's
    window, `min_days`: [book] copylist_min_window_days) days. One that does not say its window (no rule window, no
    list of days found) is not whole. The copy list's paper scored lists chosen from whole windows."""
    rule, days = listing.get("rule"), listing.get("window_days")
    window = rule.get("window") if isinstance(rule, dict) else None
    found = days.get("found") if isinstance(days, dict) else None
    if isinstance(window, bool) or not isinstance(window, int) or window <= 0 or not isinstance(found, list):
        return "it does not say which days it was chosen from"
    need, n = min(window, int(min_days)), len({str(d) for d in found})
    return f"it was chosen from {n} of {need} days" if n < need else None


def _listing_day(listing: dict) -> date:
    try:
        return date.fromisoformat(str(listing["day"]))
    except (KeyError, ValueError) as e:
        raise ValueError(f"the listing has no valid day: {listing.get('day')!r}") from e


def book_rows(listing: dict, min_leader_sol: float, leave_out: Collection[str] = (),
              named_day: date | None = None) -> list[dict]:  # fmt: skip
    """The book's rows from a listing: the best wallet of each trader (most copies, then the smallest address), best
    score first, chosen among the wallets not in `leave_out` (dropped_traders). Raises ValueError on an entry that
    cannot be read, a left-out one included, and on a listing whose day is not `named_day` (the day in its file's
    name: an older day's list copied or renamed into it): a broken file is never used in part."""
    day = _listing_day(listing)
    if named_day is not None and day != named_day:
        raise ValueError(f"the file of {named_day.isoformat()} holds the list of {day.isoformat()}")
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
        copies = entry.get("copies")
        if isinstance(copies, bool) or not isinstance(copies, (int, float)) or not math.isfinite(copies):
            raise ValueError(f"the copies of {wallet} are not a number: {copies!r}")
        copies = int(copies)
        trader = str(entry.get("trader") or wallet)
        row = {"wallet": wallet, "score": float(mean), "trader": trader, "copies": copies, "copy_plan": dict(plan)}
        if wallet in leave_out:
            continue
        kept = best.get(trader)
        if kept is None or (copies, kept[1]) > (kept[0], wallet):  # more copies; on a tie the smaller address
            best[trader] = (copies, wallet, row)
    return sorted((v[2] for v in best.values()), key=lambda r: (-r["score"], r["wallet"]))


def trader_links(*listings: dict) -> dict[str, list[str]]:
    """Each wallet of a trader with two or more listed wallets, mapped to that trader's other listed wallets, in the
    order first listed (the `actors` input of BookInputs: no copy lands between one operator's own wallets). Given
    several listings (the traded list and yesterday's), two wallets are one trader when they share a trader id in any
    of them, or are joined through a wallet listed in more than one: a trader whose list names another wallet overnight
    keeps one sniper. Raises ValueError on an entry without a wallet, in any listing."""
    root: dict[tuple[str, str], tuple[str, str]] = {}  # a wallet ("w", address) or a trader id ("t", id) -> its group

    def find(node: tuple[str, str]) -> tuple[str, str]:
        root.setdefault(node, node)
        while root[node] != node:
            node = root[node]
        return node

    wallets: list[str] = []
    for listing in listings:
        for entry in listing["listed"]:
            wallet = entry.get("wallet") if isinstance(entry, dict) else None
            if not wallet or not isinstance(wallet, str):
                raise ValueError(f"a listed entry has no wallet: {entry!r}")
            if ("w", wallet) not in root:
                wallets.append(wallet)
            a, b = find(("w", wallet)), find(("t", str(entry.get("trader") or wallet)))
            if a != b:
                root[a] = b
    groups: dict[tuple[str, str], list[str]] = {}
    for w in wallets:
        groups.setdefault(find(("w", w)), []).append(w)
    return {w: [o for o in ws if o != w] for ws in groups.values() if len(ws) > 1 for w in ws}


def dropped_traders(dropped: Collection[str], listed: Iterable[str], actors: dict[str, list[str]]) -> dict[str, str]:
    """The wallets the owner's drops (book/state.owner_drops) take out of the book, each with why in the owner's words:
    a dropped wallet, when the list traded names it (`listed`) or it is tied to a wallet there (`actors`: trader_links
    of the lists read), and every wallet one trader with it, so no other wallet of its trader stands in for it."""
    out: dict[str, str] = {}
    for w in dict.fromkeys([*listed, *actors]):
        if w in dropped:
            out[w] = DROPPED_SELF
            for m in actors.get(w, []):
                out.setdefault(m, f"{w[:6]}, a wallet of this trader, was dropped by the owner")
    return out


def measured_arms(book: BookConfig) -> dict[str, dict]:
    """The bid arms the measure stage tells a fill's arm by: the book's arms, the copy list's own only while the book
    trades the copy list (else a verdict-mode send at that bid would be filed under an arm nobody runs)."""
    return {n: a for n, a in book.bid_arms.items() if n != COPYLIST_ARM or book.source == COPYLIST_SOURCE}
