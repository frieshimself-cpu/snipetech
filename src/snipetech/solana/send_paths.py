"""How fast this machine reaches each place our own buy could be sent to (own fast bot, docs/own-buyer.md: which block
engine is nearest the machine that sends was never measured; `snipetech buy` sends to Amsterdam by a guess).

`probe` asks each Jito block engine for its tip accounts, at the very address the bundle client sends to, and pings
each Helius Sender region. It sends no transaction. Every endpoint is asked once a round, `n` rounds. A request that
has to open a connection (DNS, TCP, TLS) is cold: the first good one is `first_ms`. One that rides a connection already
open is warm (`warm_ms`): what a sender that stays connected pays on every buy, so the nearest of each kind is the one
with the lowest warm median. Which is which, httpx's own trace says (a request that starts a connection), never the
round: a first round that failed, a place that closes its connections, or one left idle while another place hung
would otherwise pass a handshake off as the road (review of 4 Dec). `reconnects` counts the connections opened after
the first. The probe's own client never drops an idle connection on its side and gives up on a request after
`TIMEOUT_SECS`. A refusal or a failed connection goes into the endpoint's `errors` and its time is not counted: a quick
"no" is not a short road. A block engine answers one request a second from one address (Jito's default limit), so a
round that ends sooner waits out the rest of `gap` before the next. Run it from the machine that will send: from
anywhere else it measures the wrong road (`snipetech doctor --send-paths 5`)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

from . import bundle
from . import laserstream as LS

JITO = dict(bundle.REGIONS)
# Helius Sender's regional addresses (plain HTTP, for servers) and its global one; /ping answers without a key
SENDER = {r: f"http://{r}-sender.helius-rpc.com/ping" for r in ("fra", "ams", "lon", "ewr", "slc", "sg", "tyo")}
SENDER["global"] = "https://sender.helius-rpc.com/ping"
TIP_ACCOUNTS = {"jsonrpc": "2.0", "id": 1, "method": "getTipAccounts", "params": []}
GAP_SECS = 1.05  # a round's least length: one request a second to each block engine, and a little over
TIMEOUT_SECS = 3.0  # a place that takes longer is no road to send by, and it must not keep the others idle long
MAX_ERROR_CHARS = 200
NEW_CONNECTION = "connection.connect_tcp.started"  # httpx's trace event (httpcore's) when a request opens a connection


def http_client():
    """The probe's own client: it never drops an idle connection on its side (the bundle client's go after 5 s idle,
    and one place that hung to its 10 s timeout made every other place reconnect) and gives up on a request after
    `TIMEOUT_SECS`."""
    import httpx

    return httpx.AsyncClient(timeout=httpx.Timeout(TIMEOUT_SECS),
                             limits=httpx.Limits(max_connections=100, max_keepalive_connections=20,
                                                 keepalive_expiry=None))  # fmt: skip


def _refusal(kind: str, answer: Any) -> str | None:
    """Why an answer is not a good one, or None: any status but 200; for a block engine also an answer that is no JSON,
    a JSON-RPC error, or no result."""
    status = getattr(answer, "status_code", None)
    if status != 200:
        return f"HTTP {status}"
    if kind == "sender":
        return None
    try:
        body = answer.json()
    except Exception as e:  # noqa: BLE001 - whatever the parser raises, the answer is no JSON
        return f"not JSON ({type(e).__name__})"
    if not isinstance(body, dict) or body.get("error") is not None or "result" not in body:
        return f"JSON-RPC error: {body.get('error') if isinstance(body, dict) else body}"
    return None


async def _ask(http: Any, kind: str, url: str) -> tuple[str | None, bool]:
    """One request: why its answer is not a good one (None: it is), and whether it opened a new connection."""
    opened = False

    async def trace(event: str, _info: dict[str, Any]) -> None:
        nonlocal opened
        if event == NEW_CONNECTION:
            opened = True

    ext = {"trace": trace}
    try:
        if kind == "jito":
            answer = await http.post(url, json=TIP_ACCOUNTS, extensions=ext)
        else:
            answer = await http.get(url, extensions=ext)
    except Exception as e:  # noqa: BLE001 - a timeout, a refused or reset connection, a bad name: all say "not here"
        return f"{type(e).__name__}: {e}", opened
    return _refusal(kind, answer), opened


def _nearest(group: dict[str, dict[str, Any]]) -> str | None:
    """The endpoint with the lowest warm median among those that answered warm at all."""
    warm = [(e["warm_ms"]["p50"], name) for name, e in group.items() if e["warm_ms"]]
    return min(warm)[1] if warm else None


async def probe(n: int = 5, *, http: Any = None, clock: Callable[[], float] = time.perf_counter,
                sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep, gap: float = GAP_SECS,
                jito: dict[str, str] | None = None, sender: dict[str, str] | None = None) -> dict[str, Any]:  # fmt: skip
    """`n` rounds over every block engine and Sender region, one request to each a round, one after another on one
    client (its connections stay open between rounds). Per endpoint: its url, `first_ms` (the first good answer that
    opened a connection, handshake and all; None when there was none), `warm_ms` (the spread of the good answers on a
    connection already open), `reconnects` (connections opened after the first) and `errors`; then the nearest of
    each kind."""
    if n < 2:
        raise ValueError("at least 2 requests an endpoint: the first opens the connection, the rest say how near it is")
    places = [("jito", name, url) for name, url in (JITO if jito is None else jito).items()]
    places += [("sender", name, url) for name, url in (SENDER if sender is None else sender).items()]
    first: dict[tuple[str, str], float | None] = {(k, name): None for k, name, _url in places}
    warm: dict[tuple[str, str], list[float]] = {(k, name): [] for k, name, _url in places}
    errors: dict[tuple[str, str], list[str]] = {(k, name): [] for k, name, _url in places}
    opened: dict[tuple[str, str], int] = {(k, name): 0 for k, name, _url in places}
    own = http is None
    client = http_client() if own else http
    try:
        for r in range(n):
            start = clock()
            for kind, name, url in places:
                key = (kind, name)
                t0 = clock()
                why, new = await _ask(client, kind, url)
                ms = (clock() - t0) * 1000
                opened[key] += new
                if why is not None:
                    errors[key].append(why[:MAX_ERROR_CHARS])
                elif not new:
                    warm[key].append(ms)
                elif first[key] is None:
                    first[key] = round(ms, 1)
            left = gap - (clock() - start)
            if r < n - 1 and left > 0:
                await sleep(left)
    finally:
        if own:
            await client.aclose()
    out: dict[str, Any] = {"n": n, "gap_secs": gap, "jito": {}, "sender": {}}
    for kind, name, url in places:
        key = (kind, name)
        out[kind][name] = {"url": url, "first_ms": first[key], "warm_ms": LS._spread(warm[key]),
                           "reconnects": max(0, opened[key] - 1), "errors": errors[key]}  # fmt: skip
    out["nearest_jito"], out["nearest_sender"] = _nearest(out["jito"]), _nearest(out["sender"])
    return out
