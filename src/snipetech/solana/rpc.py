"""Async Solana JSON-RPC client with rate limiting, retries and pagination helpers."""

from __future__ import annotations

import asyncio
import logging
import random
import re
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

log = logging.getLogger(__name__)

_VERSION_RE = re.compile(r'"maxSupportedTransactionVersion":\s*(\d+)')
_RETRY_RPC_CODES = {-32005, -32007, -32009, -32014, -32016, 429}
# getBlock for a slot without a block: skipped (-32007, -32009), not available (-32004), cleaned up (-32001)
_NO_BLOCK_CODES = frozenset({-32001, -32004, -32007, -32009})


class RpcError(Exception):
    def __init__(self, method: str, error: dict[str, Any]):
        self.method = method
        self.code = error.get("code")
        self.error = error
        super().__init__(f"{method}: {error.get('message', error)}")


class RateLimiter:
    """Adaptive token bucket shared by all requests from one client.

    Starts at the configured rate, halves it whenever the provider answers 429, and creeps
    back up on success — so a public or saturated RPC slows us down instead of failing."""

    def __init__(self, rate: float, burst: float | None = None, floor: float = 0.3):
        self.max_rate = max(rate, 0.1)
        self.rate = self.max_rate
        self.floor = min(floor, self.max_rate)
        self.capacity = burst if burst is not None else max(1.0, rate)
        self.tokens = self.capacity
        self.updated = time.monotonic()
        self.paused_until = 0.0
        self.lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self.lock:
            while True:
                now = time.monotonic()
                if now < self.paused_until:
                    await asyncio.sleep(self.paused_until - now)
                    continue
                self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
                self.updated = now
                if self.tokens >= 1:
                    self.tokens -= 1
                    return
                await asyncio.sleep((1 - self.tokens) / self.rate)

    def throttled(self, retry_after: float | None = None) -> None:
        self.rate = max(self.floor, self.rate / 2)
        self.tokens = 0.0
        pause = retry_after if retry_after is not None else 1.0 / self.rate
        self.paused_until = max(self.paused_until, time.monotonic() + min(pause, 30.0))

    def succeeded(self) -> None:
        if self.rate < self.max_rate:
            self.rate = min(self.max_rate, self.rate * 1.02 + 0.01)


class SolanaRpc:
    def __init__(
        self,
        url: str,
        max_rps: float = 8.0,
        max_concurrency: int = 8,
        timeout: float = 30.0,
        max_retries: int = 6,
        commitment: str = "confirmed",
    ):
        self.url = url
        self.commitment = commitment
        self.max_retries = max_retries
        self.limiter = RateLimiter(max_rps)
        self.semaphore = asyncio.Semaphore(max_concurrency)
        self.client = httpx.AsyncClient(timeout=timeout, http2=False)
        self.max_tx_version = 1
        self._id = 0
        self.calls = 0

    @classmethod
    def from_config(cls, cfg) -> "SolanaRpc":
        r = cfg.rpc
        return cls(r.http_url, r.max_rps, r.max_concurrency, r.timeout_secs, r.max_retries, r.commitment)

    async def close(self) -> None:
        await self.client.aclose()

    async def __aenter__(self) -> "SolanaRpc":
        return self

    async def __aexit__(self, *exc) -> None:
        await self.close()

    async def call(self, method: str, params: list[Any] | None = None, final: frozenset[int] = frozenset()) -> Any:
        """One request, retried while the node says to try again. `final`: error codes that are the answer for this
        request and never retried (a slot that has no block)."""
        delay = 0.5
        last_exc: Exception | None = None
        throttles = 0
        attempt = 0
        while attempt <= self.max_retries:
            await self.limiter.acquire()
            self._id += 1
            body = {"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or []}
            try:
                async with self.semaphore:
                    self.calls += 1
                    resp = await self.client.post(self.url, json=body)
                if resp.status_code == 429:
                    retry_after = resp.headers.get("retry-after")
                    self.limiter.throttled(float(retry_after) if retry_after and retry_after.isdigit() else None)
                    throttles += 1
                    last_exc = httpx.HTTPStatusError("HTTP 429 (rate limited)", request=resp.request, response=resp)
                    if throttles <= self.max_retries * 4:
                        continue  # rate limits are waited out, not counted as failures
                    raise last_exc
                if not resp.is_success:  # its own words, never httpx's: they name the address, and so the key
                    raise httpx.HTTPStatusError(f"HTTP {resp.status_code} {resp.reason_phrase}".strip(),
                                                request=resp.request, response=resp)  # fmt: skip
                payload = resp.json()
                if "error" in payload:
                    raise RpcError(method, payload["error"])
                self.limiter.succeeded()
                return payload.get("result")
            except RpcError as exc:
                if exc.code not in _RETRY_RPC_CODES or exc.code in final:
                    raise
                if exc.code in (429, -32005):
                    self.limiter.throttled()
                last_exc = exc
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                last_exc = exc
                status = getattr(getattr(exc, "response", None), "status_code", None)
                if status is not None and 400 <= status < 500:
                    raise
            attempt += 1
            if attempt <= self.max_retries:
                sleep = delay * (1 + random.random() * 0.5)
                log.debug("rpc %s retry %d in %.2fs: %s", method, attempt, sleep, last_exc)
                await asyncio.sleep(sleep)
                delay = min(delay * 2, 16.0)
        assert last_exc is not None
        raise last_exc

    # -- typed helpers -------------------------------------------------------

    async def get_slot(self) -> int:
        return await self.call("getSlot", [{"commitment": self.commitment}])

    async def get_signatures(
        self, address: str, before: str | None = None, until: str | None = None, limit: int = 1000
    ) -> list[dict[str, Any]]:
        opts: dict[str, Any] = {"limit": min(limit, 1000), "commitment": self.commitment}
        if before:
            opts["before"] = before
        if until:
            opts["until"] = until
        return await self.call("getSignaturesForAddress", [address, opts]) or []

    async def iter_signatures(
        self,
        address: str,
        before: str | None = None,
        until: str | None = None,
        max_sigs: int = 10_000,
        stop_before_ts: int | None = None,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Yield pages newest -> oldest until `until`, `max_sigs`, or a block time < stop_before_ts."""
        fetched = 0
        cursor = before
        while fetched < max_sigs:
            page = await self.get_signatures(address, before=cursor, until=until, limit=min(1000, max_sigs - fetched))
            if not page:
                return
            if stop_before_ts is not None:
                kept = [s for s in page if (s.get("blockTime") or 0) >= stop_before_ts or s.get("blockTime") is None]
                if kept:
                    yield kept
                if len(kept) < len(page):
                    return
            else:
                yield page
            fetched += len(page)
            cursor = page[-1]["signature"]
            if len(page) < 1000 and fetched < max_sigs:
                return

    async def get_transaction(self, signature: str) -> dict[str, Any] | None:
        for _ in range(3):
            try:
                return await self.call(
                    "getTransaction",
                    [
                        signature,
                        {
                            "encoding": "json",
                            "maxSupportedTransactionVersion": self.max_tx_version,
                            "commitment": self.commitment,
                        },
                    ],
                )
            except RpcError as exc:
                match = _VERSION_RE.search(str(exc.error.get("message", "")))
                if exc.code == -32015 and match and int(match.group(1)) > self.max_tx_version:
                    self.max_tx_version = int(match.group(1))
                    continue
                raise
        return None

    async def get_block(self, slot: int) -> dict[str, Any] | None:
        """One block with every transaction in full, in the order the block ran them (each as getTransaction gives it,
        without its slot); None for a slot that has no block (skipped, or not kept by the node). A block is a few
        megabytes: a study asks for the few it needs."""
        for _ in range(3):
            try:
                return await self.call(
                    "getBlock",
                    [
                        int(slot),
                        {
                            "encoding": "json",
                            "transactionDetails": "full",
                            "rewards": False,
                            "maxSupportedTransactionVersion": self.max_tx_version,
                            "commitment": self._block_commitment(),
                        },
                    ],
                    final=_NO_BLOCK_CODES,
                )
            except RpcError as exc:
                if exc.code in _NO_BLOCK_CODES:
                    return None
                match = _VERSION_RE.search(str(exc.error.get("message", "")))
                if exc.code == -32015 and match and int(match.group(1)) > self.max_tx_version:
                    self.max_tx_version = int(match.group(1))
                    continue
                raise
        return None

    async def get_block_signatures(self, slot: int) -> list[str] | None:
        """A block's transaction signatures in the order it ran them, and nothing else (a block in full is a few
        megabytes, this a few dozen kilobytes); None for a slot that has no block."""
        try:
            res = await self.call(
                "getBlock",
                [int(slot), {"encoding": "json", "transactionDetails": "signatures", "rewards": False,
                             "maxSupportedTransactionVersion": self.max_tx_version,
                             "commitment": self._block_commitment()}],
                final=_NO_BLOCK_CODES,
            )  # fmt: skip
        except RpcError as exc:
            if exc.code in _NO_BLOCK_CODES:
                return None
            raise
        return list((res or {}).get("signatures") or []) if res else None

    async def get_slot_leaders(self, start_slot: int, limit: int) -> list[str]:
        """The validator that led each slot from `start_slot` on, `limit` of them (5,000 at most a request); a node
        answers only for epochs whose leader schedule it still holds."""
        return [str(v) for v in await self.call("getSlotLeaders", [int(start_slot), int(limit)]) or []]

    async def get_blocks(self, start_slot: int, end_slot: int) -> list[int]:
        """The slots from `start_slot` to `end_slot` that have a block (a slot whose leader produced none has not)."""
        res = await self.call("getBlocks", [int(start_slot), int(end_slot), {"commitment": self._block_commitment()}])
        return [int(s) for s in res or []]

    def _block_commitment(self) -> str:
        """Blocks are served confirmed or finalized, never processed."""
        return "confirmed" if self.commitment == "processed" else self.commitment

    async def get_transactions(self, signatures: list[str]) -> dict[str, dict[str, Any] | None]:
        async def one(sig: str) -> tuple[str, dict[str, Any] | None]:
            # A transaction that cannot be fetched now is left unseen and retried next run.
            try:
                return sig, await self.get_transaction(sig)
            except (RpcError, httpx.HTTPError) as exc:
                log.warning("getTransaction %s failed: %s", sig, exc)
                return sig, None

        results = await asyncio.gather(*(one(s) for s in signatures))
        return dict(results)

    async def get_account_data(self, address: str) -> bytes | None:
        import base64

        res = await self.call("getAccountInfo", [address, {"encoding": "base64", "commitment": self.commitment}])
        value = (res or {}).get("value")
        if not value:
            return None
        return base64.b64decode(value["data"][0])
