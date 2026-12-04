"""How fast this machine reaches each place our own buy could be sent to (own fast bot; docs/own-buyer.md, "Not done
yet": which block engine is nearest the machine that sends was never measured). It sends no transaction: a block engine
is asked for its tip accounts, Helius Sender is pinged. The first request to each opens the connection; the ones after
it ride the open connection, which is what a resident sender pays on every buy, so the nearest is the lowest of those."""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from snipetech.solana import bundle
from snipetech.solana import send_paths as SP


class _Clock:
    def __init__(self):
        self.t, self.slept = 100.0, []

    def __call__(self) -> float:
        return self.t

    async def sleep(self, secs: float) -> None:
        self.slept.append(secs)
        self.t += secs


class _Answer:
    def __init__(self, status: int, body: object):
        self.status_code, self._body = status, body

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


class _HTTP:
    """Each request to a URL takes the next of its delays (seconds on the fake clock) and gives the next of its answers
    (the last one again when they run out); an exception among the answers is raised, as a refused connection is. A
    request opens a connection, and tells its trace so as httpx does, when its URL has none open: at its first
    request, after a request that raised (the connection failed), and after the requests `drop` names (their numbers
    from 1: the place closed the connection after answering)."""

    def __init__(self, clock: _Clock, delays: dict[str, list[float]], answers: dict[str, list[object]] | None = None,
                 drop: dict[str, set[int]] | None = None):  # fmt: skip
        self.clock, self.delays, self.answers, self.calls = clock, delays, answers or {}, []
        self.drop, self.open, self.count = drop or {}, set(), {}

    async def _take(self, method: str, url: str, body: object = None, extensions: dict | None = None):
        self.calls.append((method, url, body))
        k = self.count[url] = self.count.get(url, 0) + 1
        if url not in self.open:
            trace = (extensions or {}).get("trace")
            if trace is not None:
                await trace("connection.connect_tcp.started", {"host": url})
            self.open.add(url)
        self.clock.t += self.delays[url].pop(0)
        answers = self.answers.get(url) or [None]
        a = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(a, BaseException) or k in self.drop.get(url, ()):
            self.open.discard(url)
        if isinstance(a, BaseException):
            raise a
        if a is None:
            a = _Answer(200, {"jsonrpc": "2.0", "id": 1, "result": ["tip"]}) if method == "post" else _Answer(200, "ok")
        return a

    async def post(self, url: str, json: object = None, extensions: dict | None = None):
        return await self._take("post", url, json, extensions)

    async def get(self, url: str, extensions: dict | None = None):
        return await self._take("get", url, None, extensions)


def _run(http, n: int = 4, **kw):
    return asyncio.run(SP.probe(n, http=http, clock=http.clock, sleep=http.clock.sleep, **kw))


def test_each_block_engine_is_timed_cold_then_warm_and_the_nearest_is_the_fastest_warm_one():
    """Four rounds, each asking every engine once: the first request opens the connection (DNS, TCP, TLS: `first_ms`),
    the other three ride it (`warm_ms`, their spread). The nearest engine is the one with the lowest warm median: a cold
    first request says more about the handshake than about the road."""
    jito = {"frankfurt": "https://fra/x", "amsterdam": "https://ams/x", "ny": "https://ny/x"}
    clock = _Clock()
    http = _HTTP(clock, {"https://fra/x": [0.120, 0.004, 0.005, 0.003], "https://ams/x": [0.040, 0.012, 0.011, 0.013],
                         "https://ny/x": [0.300, 0.090, 0.088, 0.091]})  # fmt: skip
    out = _run(http, jito=jito, sender={})
    fra = out["jito"]["frankfurt"]
    assert fra["url"] == "https://fra/x" and fra["first_ms"] == pytest.approx(120.0) and fra["errors"] == []
    assert fra["warm_ms"] == {"n": 3, "p10": 3.0, "p50": 4.0, "p90": 5.0, "max": 5.0} and fra["reconnects"] == 0
    assert out["jito"]["amsterdam"]["warm_ms"]["p50"] == pytest.approx(12.0)
    assert out["nearest_jito"] == "frankfurt"  # though Amsterdam's first answer came three times sooner
    assert out["nearest_sender"] is None
    method, _url, body = http.calls[0]
    assert method == "post" and body == {"jsonrpc": "2.0", "id": 1, "method": "getTipAccounts", "params": []}
    assert [u for _m, u, _b in http.calls] == ["https://fra/x", "https://ams/x", "https://ny/x"] * 4


def test_each_round_waits_out_the_second_a_block_engine_allows_one_address_before_the_next():
    """Jito's block engines answer one request a second from one address and refuse the rest (HTTP 429), and a refused
    request says nothing about the road. So a round that took less than `gap` seconds waits out the rest of it before
    the next round; a round that took longer goes straight on, and the last round waits for nothing."""
    jito = {"frankfurt": "https://fra/x", "ny": "https://ny/x"}
    clock = _Clock()
    http = _HTTP(clock, {"https://fra/x": [0.100, 0.010, 0.010, 0.010], "https://ny/x": [0.300, 1.500, 0.090, 0.090]})
    out = _run(http, n=4, jito=jito, sender={}, gap=1.05)
    assert clock.slept == pytest.approx([0.65, 0.95])  # after rounds 1 (0.4 s) and 3 (0.1 s); round 2 took 1.51 s
    assert out["n"] == 4 and out["gap_secs"] == 1.05


def test_an_engine_that_refuses_or_fails_is_reported_with_its_errors_and_never_named_nearest():
    """A refusal (an HTTP status other than 200, a JSON-RPC error, an answer that is no JSON) or a connection that
    fails is written in the endpoint's `errors` and its time is not counted: an engine that answers fast with an error
    is not near, it is shut. With no warm answer there is no warm spread."""
    jito = {"frankfurt": "https://fra/x", "tokyo": "https://tyo/x"}
    clock = _Clock()
    refused = _Answer(429, {"error": "rate limited"})
    http = _HTTP(clock, {"https://fra/x": [0.010, 0.001, 0.001], "https://tyo/x": [0.200, 0.180, 0.170]},
                 {"https://fra/x": [_Answer(200, {"jsonrpc": "2.0", "id": 1, "error": {"message": "nope"}}), refused,
                                    ConnectionError("connection refused")]})  # fmt: skip
    out = _run(http, n=3, jito=jito, sender={})
    fra = out["jito"]["frankfurt"]
    assert fra["first_ms"] is None and fra["warm_ms"] is None and len(fra["errors"]) == 3
    assert "nope" in fra["errors"][0] and "429" in fra["errors"][1] and "connection refused" in fra["errors"][2]
    assert out["nearest_jito"] == "tokyo"


def test_a_request_that_had_to_open_a_new_connection_is_never_counted_warm():
    """Review of 4 Dec: every good answer after the first round counted as warm, so a request that opened a new
    connection (the first round's failed, the place closed it, or it sat idle past the client's expiry while another
    place hung) passed its handshake off as the road, with nothing in the output to say so. A request is warm only if
    no connection was opened for it (httpx's trace says when one is); `first_ms` is the first good answer that opened
    one, and `reconnects` counts the connections opened after the first."""
    jito = {"frankfurt": "https://fra/x", "amsterdam": "https://ams/x"}
    clock = _Clock()
    http = _HTTP(clock, {"https://fra/x": [0.010, 0.100, 0.004, 0.005], "https://ams/x": [0.040, 0.012, 0.050, 0.011]},
                 {"https://fra/x": [ConnectionError("connection reset by peer"), None]},
                 drop={"https://ams/x": {2}})  # fmt: skip
    out = _run(http, n=4, jito=jito, sender={})
    fra, ams = out["jito"]["frankfurt"], out["jito"]["amsterdam"]
    assert fra["first_ms"] == pytest.approx(100.0) and fra["reconnects"] == 1 and len(fra["errors"]) == 1
    assert fra["warm_ms"] == {"n": 2, "p10": 4.0, "p50": 4.0, "p90": 5.0, "max": 5.0}
    assert ams["first_ms"] == pytest.approx(40.0) and ams["reconnects"] == 1 and ams["errors"] == []
    assert ams["warm_ms"] == {"n": 2, "p10": 11.0, "p50": 11.0, "p90": 12.0, "max": 12.0}  # never its 50 ms reconnect
    assert out["nearest_jito"] == "frankfurt"


def test_an_answer_that_is_no_json_is_a_refusal_too():
    clock = _Clock()
    http = _HTTP(clock, {"https://fra/x": [0.010, 0.002]}, {"https://fra/x": [_Answer(200, ValueError("not json"))]})
    out = _run(http, n=2, jito={"frankfurt": "https://fra/x"}, sender={})
    assert out["jito"]["frankfurt"]["warm_ms"] is None and len(out["jito"]["frankfurt"]["errors"]) == 2
    assert out["nearest_jito"] is None


def test_helius_sender_is_pinged_and_the_engines_are_jitos_own_regions():
    """Sender is asked with a plain GET of its ping address (it answers without a key); the block engines are the
    regions the bundle client sends to, at the very address it sends to, so the nearest one can be handed straight to
    `snipetech buy --region`."""
    sender = {"fra": "http://fra-sender/ping"}
    clock = _Clock()
    http = _HTTP(clock, {"http://fra-sender/ping": [0.030, 0.002]})
    out = _run(http, n=2, jito={}, sender=sender)
    assert out["sender"]["fra"]["warm_ms"]["p50"] == pytest.approx(2.0) and out["nearest_sender"] == "fra"
    assert http.calls == [("get", "http://fra-sender/ping", None)] * 2
    assert SP.JITO == bundle.REGIONS
    assert SP.SENDER and all(u.startswith("http") and u.endswith("/ping") for u in SP.SENDER.values())


def test_without_a_client_given_the_probe_opens_its_own_and_closes_it(monkeypatch):
    clock = _Clock()
    http, closed = _HTTP(clock, {"https://fra/x": [0.010, 0.002]}), []

    async def aclose():
        closed.append(True)

    http.aclose = aclose
    monkeypatch.setattr(SP, "http_client", lambda: http)
    out = asyncio.run(SP.probe(2, clock=clock, sleep=clock.sleep, jito={"frankfurt": "https://fra/x"}, sender={}))
    assert out["nearest_jito"] == "frankfurt" and closed == [True]


def test_the_probes_own_client_keeps_idle_connections_and_gives_up_on_a_request_after_three_seconds(monkeypatch):
    """Review of 4 Dec: the bundle client drops a connection after 5 s idle, and its 10 s timeout let one place that
    never answers keep every other place idle that long, so they all reconnected every round. The probe's own client
    never drops an idle connection on its side and gives up on a request after 3 s."""
    import httpx

    made = {}
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: made.update(kw) or "client")
    assert SP.http_client() == "client"
    assert made["timeout"] == httpx.Timeout(3.0) and made["limits"].keepalive_expiry is None


class _Place(BaseHTTPRequestHandler):
    """A place on this machine that answers every request with a block engine's JSON, keeping the connection open
    (HTTP/1.1) unless its server says to close it after every answer; its server counts the connections it took."""

    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        self.server.connections += 1

    def _answer(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": ["tip"]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if self.server.closes:
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = _answer

    def log_message(self, *_args):
        pass


def _place(closes: bool) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Place)
    server.connections, server.closes = 0, closes
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_with_the_real_client_a_place_that_keeps_its_connection_is_warm_and_one_that_closes_it_never_is():
    """End to end on this machine's own loopback, with the probe's own client: a place that keeps the connection open
    is asked on it from the second request on (one connection, every later answer warm, no reconnect), and one that
    closes it after every answer is never warm (a connection a request, each opened again) and never named nearest."""
    keeps, closes = _place(closes=False), _place(closes=True)
    try:
        out = asyncio.run(SP.probe(3, gap=0.0, jito={"keeps": f"http://127.0.0.1:{keeps.server_port}/api/v1/bundles"},
                                   sender={"closes": f"http://127.0.0.1:{closes.server_port}/ping"}))  # fmt: skip
    finally:
        for server in (keeps, closes):
            server.shutdown()
            server.server_close()
    k, c = out["jito"]["keeps"], out["sender"]["closes"]
    assert k["errors"] == [] and k["first_ms"] is not None and k["warm_ms"]["n"] == 2 and k["reconnects"] == 0
    assert c["errors"] == [] and c["first_ms"] is not None and c["warm_ms"] is None and c["reconnects"] == 2
    assert (keeps.connections, closes.connections) == (1, 3)
    assert out["nearest_jito"] == "keeps" and out["nearest_sender"] is None


def test_the_probe_needs_two_requests_an_endpoint_to_say_anything_warm():
    with pytest.raises(ValueError, match="at least 2"):
        _run(_HTTP(_Clock(), {}), n=1, jito={}, sender={})


def test_doctor_runs_the_send_path_check_only_when_asked(tmp_path, capsys, monkeypatch):
    from snipetech.cli import main

    seen = {}

    async def probe(n, **kw):
        seen["n"] = n
        return {"jito": {}, "sender": {}, "nearest_jito": None, "nearest_sender": None}

    monkeypatch.setattr(SP, "probe", probe)
    assert main(["--db", str(tmp_path / "t.db"), "doctor", "--send-paths", "6"]) == 0
    assert json.loads(capsys.readouterr().out)["nearest_jito"] is None and seen == {"n": 6}
