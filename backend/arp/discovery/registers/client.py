"""The one client every filing register is asked through: its manners are the same for all registers.

One request at a time per register, a fixed pause before each request but the first of a run (whichever host of the
register it goes to, report files included), a wait and a new try on 429 and 5xx, and no further request to a host that
answered 403. Lists and report files both go through `RegisterTransport`, so `download_documents` keeps its stored files,
captures and change events. With ARP_STANDINS_DIR set, the answers come from registers.json and waits are logged, not slept
(arp/standins.py)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar

import httpx

from arp import standins
from arp.config import Settings
from arp.core.atomic_io import atomic_write_bytes, atomic_write_text
from arp.discovery.crawler import CandidateDocumentLink
from arp.discovery.downloader import download_documents
from arp.net_safety import UnsafeURLError, ssrf_guard_request_hook
from arp.platform.storage.document_blob_store import blob_store_for
from arp.platform.storage.indexing_config import IndexingConfig
from arp.schemas.common import CompanyRef
from arp.schemas.discovery import DiscoveredDocument

PAUSE_SECONDS = {"fr": 1.0, "br": 10.0, "jp": 3.0, "kr": 1.0}  # between two requests to a register
RETRY_SECONDS = (5, 10, 20)  # after a 429 or 5xx, in place of the pause
_LISTS_IN_A_ROW = 2  # lists that gave up before a register gets no further request in the run
_REDIRECTS = {301, 302, 303, 307, 308}
T = TypeVar("T")


def _should_retry(status: int) -> bool:
    return status == 429 or 500 <= status < 600


class RegisterSession:
    """The state of one discovery run's requests to the registers: pauses, blocked hosts, the last status per address."""

    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None, sleep: Callable[[float], Awaitable] = asyncio.sleep) -> None:
        self.settings = settings
        self._transport, self._sleep = transport, sleep
        self._locks: dict[str, asyncio.Lock] = {}
        self._asked: set[str] = set()
        self._blocked: set[tuple[str, str]] = set()  # (register, host) that answered 403
        self._statuses: dict[str, int] = {}
        self._list_misses: dict[str, tuple[int, int]] = {}  # register: (lists in a row that gave up, the last status)
        self._redirects: dict[str, str] = {}
        self._inner: httpx.AsyncClient | None = None
        self._key_locks: dict[str, asyncio.Lock] = {}
        self._memo: dict[str, object] = {}
        self._store = blob_store_for(IndexingConfig.from_settings(settings))

    async def aclose(self) -> None:
        if self._inner is not None:
            await self._inner.aclose()

    def client(self, register: str) -> httpx.AsyncClient:
        hooks = [] if self.settings.standins_dir else [ssrf_guard_request_hook]
        return httpx.AsyncClient(
            transport=RegisterTransport(self, register), headers={"User-Agent": self.settings.discovery_user_agent},
            timeout=30.0, follow_redirects=True, event_hooks={"request": hooks},
        )

    async def get(self, register: str, url: str) -> tuple[int, httpx.Response | None]:
        """`(status, response)`; status 0 and no response when the register could not be reached."""
        try:
            async with self.client(register) as client:
                response = await client.get(url)
        except (httpx.HTTPError, UnsafeURLError):
            return 0, None
        return response.status_code, response

    async def get_kept(self, register: str, url: str, keep_days: float, readable: Callable[[bytes], bool] = bool) -> tuple[int, bytes | None]:
        """`(status, body)` of a list file: the copy kept in the cache folder when it is younger than `keep_days`, else
        asked and kept. Only a 200 that `readable` accepts is kept (a maintenance page is not), and an answer it does not accept
        is status 0. Under stand-ins a kept copy counts only while registers.json is unchanged."""
        async with self._key_lock(url):
            stem = hashlib.sha256(url.encode()).hexdigest()
            folder = self.settings.cache_dir / "registers"
            body_path, meta_path = folder / f"{stem}.bin", folder / f"{stem}.json"
            stamp = self._standin_stamp()
            try:
                meta = json.loads(meta_path.read_text())
                if meta["stamp"] == stamp and time.time() - meta["at"] < keep_days * 86400 and readable(kept := body_path.read_bytes()):
                    return 200, kept
            except (OSError, ValueError, KeyError):
                pass
            status, response = await self.get(register, url)
            if status != 200 or response is None:
                return status, None
            if not readable(response.content):
                return 0, None
            folder.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(body_path, response.content)
            atomic_write_text(meta_path, json.dumps({"at": time.time(), "stamp": stamp}))
            return 200, response.content

    async def once(self, key: str, make: Callable[[], Awaitable[T]]) -> T:
        """What `make` gives, made once per run however many companies ask."""
        async with self._key_lock(key):
            if key not in self._memo:
                self._memo[key] = await make()
            return self._memo[key]  # type: ignore[return-value]

    def _standin_stamp(self) -> str | None:
        if (folder := self.settings.standins_dir) is None:
            return None
        path = folder / "registers.json"
        return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""

    def _key_lock(self, key: str) -> asyncio.Lock:
        return self._key_locks.setdefault(key, asyncio.Lock())

    async def download(self, company: CompanyRef, candidate: CandidateDocumentLink, register: str,
                       known: dict[str, DiscoveredDocument]) -> list[DiscoveredDocument]:
        return await download_documents(
            company, [candidate], self.settings.documents_dir, self.settings.discovery_user_agent, store=self._store,
            trigger="discovery", transport=RegisterTransport(self, register), known=known,
            max_bytes=self.settings.max_download_bytes, check_hosts=self.settings.standins_dir is None,
        )

    async def get_list(self, register: str, url: str) -> tuple[int, httpx.Response | None]:
        """`get` for a company's list. Lists take turns: after two in a row that gave up, the next ones are not asked and
        get the status of the last one (checked in the turn, so companies that search at the same time are counted)."""
        async with self._list_lock(register):
            misses, status = self._list_misses.get(register, (0, 0))
            if misses >= _LISTS_IN_A_ROW:
                return status, None
            status, response = await self.get(register, url)
            self._list_misses[register] = (0, 0) if status == 200 else (misses + 1, status)
            return status, response

    def last_status(self, url: str) -> int | None:
        """The status the register gave for `url`, after its redirects; 0 when nothing came back, None when it was not asked."""
        url = str(httpx.URL(url))
        for _ in range(10):
            status = self._statuses.get(url)
            if status in _REDIRECTS and url in self._redirects:
                url = self._redirects[url]
                continue
            return status
        return None

    def _lock(self, register: str) -> asyncio.Lock:
        return self._locks.setdefault(register, asyncio.Lock())

    def _list_lock(self, register: str) -> asyncio.Lock:
        return self._locks.setdefault(f"{register}:lists", asyncio.Lock())  # always taken before the register's own lock

    def record(self, url: httpx.URL, status: int, location: str | None = None) -> None:
        self._statuses[str(url)] = status
        if status in _REDIRECTS and location:
            self._redirects[str(url)] = str(url.join(location))


class RegisterTransport(httpx.AsyncBaseTransport):
    """What a client of `RegisterSession` sends through: the manners of the module docstring, then the real or stand-in answer."""

    def __init__(self, session: RegisterSession, register: str) -> None:
        self._session, self._register = session, register

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        session, host = self._session, request.url.host
        blocked = (self._register, host)
        if blocked in session._blocked:
            return self._refused(request)
        async with session._lock(self._register):
            if blocked in session._blocked:  # a request before this one was refused
                return self._refused(request)
            for wait in (None, *RETRY_SECONDS):
                await self._pause(wait)
                response = await self._ask(request)
                if response.status_code == 403:
                    session._blocked.add(blocked)
                if response.status_code == 403 or wait == RETRY_SECONDS[-1] or not _should_retry(response.status_code):
                    return response
        raise AssertionError("unreachable")  # the loop returns on its last wait

    def _refused(self, request: httpx.Request) -> httpx.Response:
        """The answer for a host that refused us: no request is made, and none is logged."""
        self._session.record(request.url, 403)
        return httpx.Response(403, request=request)

    async def _pause(self, wait: float | None) -> None:
        session = self._session
        if wait is None:  # the first try: the pause, except before the first request of the run
            wait = PAUSE_SECONDS[self._register] if self._register in session._asked else 0
        session._asked.add(self._register)
        if wait == 0:
            return
        if folder := session.settings.standins_dir:
            standins.register_wait(folder, wait)
        else:
            await session._sleep(wait)

    async def _ask(self, request: httpx.Request) -> httpx.Response:
        session = self._session
        try:
            response = await self._answer(request)
        except httpx.TransportError:
            session.record(request.url, 0)
            raise
        session.record(request.url, response.status_code, response.headers.get("location"))
        return response

    async def _answer(self, request: httpx.Request) -> httpx.Response:
        session = self._session
        if folder := session.settings.standins_dir:
            standins.register_call(folder, self._register, str(request.url), False)
            return standins.register_answer(folder, str(request.url), request)
        if session._inner is None:
            session._inner = httpx.AsyncClient(transport=session._transport, timeout=30.0, follow_redirects=False)
        sent = await session._inner.send(request, stream=True)
        return await _buffered(sent, request, session.settings.max_download_bytes)


async def _buffered(sent: httpx.Response, request: httpx.Request, max_bytes: int) -> httpx.Response:
    """The answer read to its end, so the register is not asked again while a body still streams in."""
    raw = bytearray()
    try:
        async for chunk in sent.aiter_raw():
            raw += chunk
            if len(raw) > max_bytes:
                raise httpx.ReadError(f"larger than {max_bytes} bytes", request=request)
    finally:
        await sent.aclose()
    return httpx.Response(sent.status_code, headers=sent.headers, content=bytes(raw), request=request, extensions=sent.extensions)
