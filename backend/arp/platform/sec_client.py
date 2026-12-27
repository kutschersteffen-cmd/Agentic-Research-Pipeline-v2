"""Every request to SEC EDGAR: one rate limit per process, retries, and errors that say what to do. SEC allows 10 requests a second;
the API (4 processes by default), the worker and the command line each keep to 1."""

from __future__ import annotations

import asyncio
import threading
import time
from collections import deque
from typing import Protocol

import httpx

PER_SECOND = 1
WINDOW_SECONDS = 1.05  # a little over a second: a wait can end slightly early or late
WAITS = (1.0, 2.0, 4.0)  # before the second, third and fourth attempt
MAX_RETRY_AFTER = 60.0
_RETRY = {429, 500, 502, 503, 504}

UNREACHABLE = "SEC could not be reached. Try again later."
REFUSED = "SEC refused the request. Set ARP_EDGAR_USER_AGENT to a name and a contact address."

sleep = asyncio.sleep  # tests replace it


class SecUnavailable(httpx.ConnectError):
    """SEC gave no usable answer after all attempts."""

    def __init__(self) -> None:
        super().__init__(UNREACHABLE)


class SecRefused(httpx.HTTPError):
    """SEC answered 403: it blocks callers that do not name a contact."""

    def __init__(self) -> None:
        super().__init__(REFUSED)


class StandIn(Protocol):
    """Answers instead of SEC in tests that drive the running app (`arp.standins`)."""

    async def get(self, url: str) -> httpx.Response: ...

    async def wait(self, seconds: float) -> None: ...


_stand_in: StandIn | None = None


def use_stand_in(stand_in: StandIn | None) -> None:
    global _stand_in
    _stand_in = stand_in


def cache_allowed() -> bool:
    """Files kept from earlier SEC answers are not read or written while a stand-in answers."""
    return _stand_in is None


class _Limiter:
    """At most PER_SECOND starts in any second, shared by all threads and event loops of the process."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._starts: deque[float] = deque(maxlen=PER_SECOND)

    def reserve(self) -> float:
        """Books the next free start and returns the seconds until it."""
        with self._lock:
            now = time.monotonic()
            start = max(now, self._starts[0] + WINDOW_SECONDS) if len(self._starts) == PER_SECOND else now
            self._starts.append(start)
            return start - now


_limiter = _Limiter()


async def wait_turn() -> None:
    """Waits until this process may send its next request to SEC. For callers with their own client; SecClient does it itself."""
    await sleep(_limiter.reserve())


def _wait_before_retry(response: httpx.Response | None, attempt: int) -> float:
    asked = response.headers.get("Retry-After", "") if response is not None else ""
    return min(float(asked), MAX_RETRY_AFTER) if asked.isdigit() else WAITS[attempt]


class SecClient:
    def __init__(self, user_agent: str) -> None:
        self.headers = {"User-Agent": user_agent}

    async def get(self, url: str, *, client: httpx.AsyncClient | None = None) -> httpx.Response:
        """The answer to `url`, a 404 included. Raises SecRefused on a 403, SecUnavailable when every attempt failed."""
        if client is None:
            async with httpx.AsyncClient(headers=self.headers, timeout=60.0) as own:
                return await self.get(url, client=own)
        for attempt in range(len(WAITS) + 1):
            response = await self._try(client, url)
            if response is not None and response.status_code == 403:
                raise SecRefused
            if response is not None and response.status_code not in _RETRY:
                return response
            if attempt < len(WAITS):
                await self._pause(_wait_before_retry(response, attempt))
        raise SecUnavailable

    async def _try(self, client: httpx.AsyncClient, url: str) -> httpx.Response | None:
        """One attempt; None when no answer came."""
        try:
            if _stand_in is not None:
                return await _stand_in.get(url)
            await wait_turn()
            return await client.get(url, headers=self.headers)
        except httpx.TransportError:
            return None

    async def _pause(self, seconds: float) -> None:
        await (_stand_in.wait(seconds) if _stand_in is not None else sleep(seconds))
