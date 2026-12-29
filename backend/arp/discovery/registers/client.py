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
import logging
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar
from urllib.parse import quote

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
# Registers with a key: (the host the key goes to, the query parameter that carries it, the setting that holds it, its name).
# A key is added to a request just before it is sent, never to the address ARP keeps, stores or logs.
KEYED = {"jp": ("api.edinet-fsa.go.jp", "Subscription-Key", "edinet_api_key", "ARP_EDINET_API_KEY")}
_EMBEDS_ERRORS = {"jp"}  # registers that report an error inside a 200 answer


def _should_retry(status: int) -> bool:
    return status == 429 or 500 <= status < 600


def embedded_status(content: bytes) -> int | None:
    """The error EDINET reports inside a 200 answer, `{"StatusCode": 429, ...}` or `{"metadata": {"status": "404"}}`; else None."""
    if len(content) > 4000 or b"tatus" not in content:
        return None
    try:
        data = json.loads(content)
        code = data.get("StatusCode") or data.get("statusCode") or (data.get("metadata") or {}).get("status")
        return int(code) if code and int(code) != 200 else None
    except (ValueError, TypeError, AttributeError):
        return None


def _meant_status(register: str, response: httpx.Response) -> int:
    """The status of an answer as the register meant it: an error inside a 200 answer counts as its status."""
    embedded = embedded_status(response.content) if register in _EMBEDS_ERRORS and response.status_code == 200 else None
    return embedded or response.status_code


class _HideKeys(logging.Filter):
    """httpx logs the full address of every request it sends, and a key is part of it while it is sent: the keys of the
    session are blanked in what httpx logs."""

    def __init__(self) -> None:
        super().__init__()
        self.keys: set[str] = set()

    def _hide(self, value):
        text = str(value)  # also the headers httpcore logs at DEBUG, where a redirect's Location could repeat the key
        for key in self.keys:
            text = text.replace(key, "***").replace(quote(key, safe=""), "***")
        return text if text != str(value) or isinstance(value, httpx.URL) else value

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self._hide(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(self._hide(a) for a in record.args)
        return True


_HIDE_KEYS = _HideKeys()
for _name in ("httpx", "httpcore.http11", "httpcore.connection"):  # a filter belongs to the logger the record is logged to
    logging.getLogger(_name).addFilter(_HIDE_KEYS)


class RegisterSession:
    """The state of one discovery run's requests to the registers: pauses, blocked hosts, the last status per address."""

    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None, sleep: Callable[[float], Awaitable] = asyncio.sleep) -> None:
        self.settings = settings
        self._transport, self._sleep = transport, sleep
        self._locks: dict[str, asyncio.Lock] = {}
        self._asked: set[str] = set()
        self._blocked: set[tuple[str, str]] = set()  # (register, host) that answered 403
        self._statuses: dict[str, int] = {}
        self._list_misses: dict[str, tuple[int, int]] = {}  # "register:host": (lists in a row that gave up, the last status)
        self._redirects: dict[str, str] = {}
        self._keys_refused: set[str] = set()
        self._key_locks: dict[str, asyncio.Lock] = {}
        self._memo: dict[str, object] = {}
        _HIDE_KEYS.keys |= {key for register in KEYED if (key := self.key(register))}
        self._inner: httpx.AsyncClient | None = None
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
        return await self.send(register, "GET", url)

    async def send(self, register: str, method: str, url: str, **body) -> tuple[int, httpx.Response | None]:
        """`get` with any method. The status is the one the register meant: an error it reports inside a 200 answer counts."""
        try:
            async with self.client(register) as client:
                response = await client.request(method, url, **body)
        except (httpx.HTTPError, UnsafeURLError):
            return 0, None
        return _meant_status(register, response), response

    def key(self, register: str) -> str | None:
        """The key of a register that needs one (the setting is empty: None)."""
        secret = getattr(self.settings, KEYED[register][2], None)
        return (secret.get_secret_value().strip() or None) if secret else None

    def key_refused(self, register: str) -> bool:
        return register in self._keys_refused

    def refuse_key(self, register: str) -> None:
        """The register refused the key: it gets no further request in this run."""
        self._keys_refused.add(register)

    async def once(self, key: str, make: Callable[[], Awaitable[T]]) -> T:
        """What `make` gives, made once per run however many companies ask."""
        async with self._key_lock(key):
            if key not in self._memo:
                self._memo[key] = await make()
            return self._memo[key]  # type: ignore[return-value]

    def _key_lock(self, key: str) -> asyncio.Lock:
        return self._key_locks.setdefault(key, asyncio.Lock())

    def turn(self, name: str) -> asyncio.Lock:
        """A lock for work that must not run twice at the same time, such as reading one day of a register."""
        return self._locks.setdefault(name, asyncio.Lock())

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

    def _standin_stamp(self) -> str | None:
        if (folder := self.settings.standins_dir) is None:
            return None
        path = folder / "registers.json"
        return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""

    async def download(self, company: CompanyRef, candidate: CandidateDocumentLink, register: str,
                       known: dict[str, DiscoveredDocument]) -> list[DiscoveredDocument]:
        return await download_documents(
            company, [candidate], self.settings.documents_dir, self.settings.discovery_user_agent, store=self._store,
            trigger="discovery", transport=RegisterTransport(self, register), known=known,
            max_bytes=self.settings.max_download_bytes, check_hosts=self.settings.standins_dir is None,
        )

    async def get_list(self, register: str, url: str, method: str = "GET", **body) -> tuple[int, httpx.Response | None]:
        """`get` for a company's list. Lists take turns: after two in a row that gave up, the next ones are not asked and
        get the status of the last one (checked in the turn, so companies that search at the same time are counted)."""
        host = f"{register}:{httpx.URL(url).host}"  # a host that fails (OpenFIGI) is not a reason to leave the register's own host alone
        async with self._list_lock(register):
            misses, status = self._list_misses.get(host, (0, 0))
            if misses >= _LISTS_IN_A_ROW:
                return status, None
            status, response = await self.send(register, method, url, **body)
            self._list_misses[host] = (0, 0) if status == 200 else (misses + 1, status)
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
            return self._refused(request, 403)
        async with session._lock(self._register):
            if blocked in session._blocked:  # a request before this one was refused
                return self._refused(request, 403)
            if self._carries_key(request) and session.key_refused(self._register):  # checked in the turn: companies that wait for it stop too
                return self._refused(request, 401)
            for wait in (None, *RETRY_SECONDS):
                await self._pause(wait)
                response = await self._ask(request)
                status = _meant_status(self._register, response)
                if status == 403:
                    session._blocked.add(blocked)
                if status == 401 and self._carries_key(request):
                    session.refuse_key(self._register)
                if status in (401, 403) or wait == RETRY_SECONDS[-1] or not _should_retry(status):
                    return response
        raise AssertionError("unreachable")  # the loop returns on its last wait

    def _refused(self, request: httpx.Request, status: int) -> httpx.Response:
        """The answer for a host or key that was refused: no request is made, and none is logged."""
        self._session.record(request.url, status)
        return httpx.Response(status, request=request)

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
        session, carries = self._session, self._carries_key(request)
        if folder := session.settings.standins_dir:
            standins.register_call(folder, self._register, str(request.url), carries)
            response = standins.register_answer(folder, str(request.url), request)
        else:
            if session._inner is None:
                session._inner = httpx.AsyncClient(transport=session._transport, timeout=30.0, follow_redirects=False)
            sent = await session._inner.send(await self._keyed(request) if carries else request, stream=True)
            response = await _buffered(sent, request, session.settings.max_download_bytes)  # bound to the request without the key
        if carries and response.status_code in _REDIRECTS:  # a request with a key is never followed: the address may repeat the key
            headers = [(k, v) for k, v in response.headers.multi_items() if k.lower() != "location"]
            response = httpx.Response(response.status_code, headers=headers, content=response.content, request=request)
        return response

    def _carries_key(self, request: httpx.Request) -> bool:
        """Does this request get the register's key: it has one, goes to the host it belongs to and is encrypted."""
        entry = KEYED.get(self._register)
        return bool(entry and request.url.host == entry[0] and request.url.scheme == "https" and self._session.key(self._register))

    async def _keyed(self, request: httpx.Request) -> httpx.Request:
        """A copy of `request` that carries the key; `request` itself, which the client logs and keeps, never does."""
        name, key = KEYED[self._register][1], self._session.key(self._register)
        return httpx.Request(request.method, request.url.copy_add_param(name, key), headers=request.headers, content=await request.aread())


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
