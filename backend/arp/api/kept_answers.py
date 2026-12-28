"""Finished answers of read routes, kept in memory until the data they were made of changes.

Every request still signs in and asks the database for the current table versions (`arp.db.table_versions`) before a kept
answer goes out, so an answer is never older than the request: in this process, with several API workers, and after a write
by the worker, the CLI or psql. Only the routes in `KEPT_ROUTES` and `KEPT_QUESTIONS` take part. A route belongs there when its answer depends on
the database, the signed-in user, the day, the settings and the folders named beside it, and on nothing else: no running job, no lease, no
clock, no other file."""

from __future__ import annotations

import gzip
import hashlib
import os
import re
import time
from collections import OrderedDict
from collections.abc import Hashable, Iterator
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from pathlib import Path

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.requests import ClientDisconnect, Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from arp.api.auth import current_user
from arp.api.deps import settings_dep
from arp.api.kept_routes import KEPT_QUESTIONS, KEPT_ROUTES
from arp.config import Settings
from arp.core.errors import NotConfigured
from arp.db import reads, table_versions

MAX_BYTES = 128 * 1024 * 1024  # compressed, for all kept answers together
MAX_AGE_S = 600  # some answers show what happened "in the last 7 days"; the cut-off moves by this much at most
COMPRESS_FROM = 1000  # bytes, as in GZipMiddleware
COMPRESS_LEVEL = 3  # 14 MB in 40 ms instead of 155 ms at level 9, for half as many bytes again


@dataclass(frozen=True)
class Answer:
    status: int
    headers: list[tuple[bytes, bytes]]
    body: bytes
    compressed: bool
    versions: table_versions.Versions
    made_at: float  # time.monotonic()
    tables: frozenset[str] = frozenset()


class _Kept:
    """The answers by request, the least used one goes first. Only the event loop touches it."""

    def __init__(self) -> None:
        self._answers: OrderedDict[Hashable, Answer] = OrderedDict()
        self._bytes = 0

    def fresh(self, key: Hashable, versions: table_versions.Versions) -> Answer | None:
        answer = self._answers.get(key)
        if answer is None:
            return None
        if time.monotonic() - answer.made_at > MAX_AGE_S or not table_versions.same(answer.tables, answer.versions, versions):
            self._drop(key)
            return None
        self._answers.move_to_end(key)
        return answer

    def keep(self, key: Hashable, answer: Answer) -> None:
        self._drop(key)
        self._answers[key] = answer
        self._bytes += len(answer.body)
        while self._bytes > MAX_BYTES:
            self._drop(next(iter(self._answers)))

    def _drop(self, key: Hashable) -> None:
        if (answer := self._answers.pop(key, None)) is not None:
            self._bytes -= len(answer.body)


def _pattern(path: str) -> str:
    return re.sub(r"\\\{[^/]+?\\\}", "[^/]+", re.escape(path))


_FOLDERS = list(KEPT_ROUTES.values())
_ROUTES = re.compile("|".join(f"({_pattern(path)})" for path in KEPT_ROUTES))


_kept = _Kept()


def forget() -> None:
    """Drops every kept answer (tests that replace a function behind a route)."""
    _kept.__init__()  # type: ignore[misc]


class KeptAnswers:
    """The innermost middleware: host, size limit, CORS and the stand-ins header apply to a kept answer as to any other."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        folders = _folders(scope)
        settings, user = await _signed_in(scope) if folders is not None else (None, None)
        if folders is None or settings is None or user is None:
            await self.app(scope, receive, send)
            return
        asked = b""
        if scope["method"] == "POST":
            try:
                body = await Request(scope, receive).body()
            except ClientDisconnect:
                return
            asked, receive = hashlib.sha256(body).digest(), _again(body, receive)  # a body may be 20 MB, too large for a key
        versions, files = await run_in_threadpool(_state, settings, folders)
        today = date.today(), datetime.now(UTC).date()
        key = (scope["path"], scope["query_string"], asked, user, hash(settings.model_dump_json()), today, files)
        answer = _kept.fresh(key, versions)
        if answer is None:
            with reads.noted() as words:
                messages = await _call(self.app, scope, receive)
            answer = await run_in_threadpool(_answer, messages, versions)
            tables = table_versions.tables_among(settings.postgres_dsn, words)
            if messages[0]["status"] == 200 and tables is not None:
                _kept.keep(key, replace(answer, tables=tables))
        await _send(answer, scope, send)


def _folders(scope: Scope) -> tuple[str, ...] | None:
    """The folders the asked route reads; None when its answer is not kept."""
    if scope["type"] != "http":
        return None
    if scope["method"] == "POST":
        return () if scope["path"] in KEPT_QUESTIONS else None
    route = _ROUTES.fullmatch(scope["path"]) if scope["method"] == "GET" else None
    return _FOLDERS[route.lastindex - 1] if route else None


def _again(body: bytes, receive: Receive) -> Receive:
    """Hands the route the body that was already read, then whatever else comes in."""
    read = [{"type": "http.request", "body": body}]

    async def replay() -> Message:
        return read.pop() if read else await receive()

    return replay


async def _signed_in(scope: Scope) -> tuple[Settings | None, str | None]:
    """The settings and the user of the request, or nothing where the route itself has to say what is wrong. Another
    replaced dependency than the settings means a test that brings its own store: the route answers."""
    overrides = scope["app"].dependency_overrides
    if overrides.keys() - {settings_dep}:
        return None, None
    settings = overrides.get(settings_dep, settings_dep)()
    if not settings.postgres_dsn:
        return None, None
    try:
        return settings, (await current_user(Request(scope), settings)).model_dump_json()
    except (HTTPException, NotConfigured):
        return None, None


def _state(settings: Settings, folders: tuple[str, ...]) -> tuple[table_versions.Versions, Hashable]:
    """The table versions, and the files below the folders the route reads: written, replaced or removed ones change it. So does a setting."""
    paths = [getattr(settings, name) / below for name, _, below in (folder.partition("/") for folder in folders)]
    files = tuple(tuple(sorted(_files(path))) for path in paths)
    return table_versions.read_versions(settings.postgres_dsn), (files, _settings_now())


def _settings_now() -> Hashable:
    """What `Settings()` would be read from: a few routes read it on every request, so that a changed setting applies at once."""
    env_file = Path(str(Settings.model_config["env_file"]))
    written = env_file.stat().st_mtime_ns if env_file.exists() else None
    return written, frozenset((name, value) for name, value in os.environ.items() if name.upper().startswith("ARP_"))


def _files(folder: Path | str) -> Iterator[tuple[str, int, int]]:
    try:
        entries = list(os.scandir(folder))
    except FileNotFoundError:
        return
    for entry in entries:
        if entry.is_dir():
            yield from _files(entry.path)
        try:
            stat = entry.stat()
        except FileNotFoundError:  # removed since the folder was listed
            continue
        yield entry.path, stat.st_mtime_ns, stat.st_size


async def _call(app: ASGIApp, scope: Scope, receive: Receive) -> list[Message]:
    messages: list[Message] = []

    async def collect(message: Message) -> None:
        messages.append(message)

    await app(scope, receive, collect)
    return messages


def _answer(messages: list[Message], versions: table_versions.Versions) -> Answer:
    body = b"".join(m.get("body", b"") for m in messages[1:])
    compressed = len(body) >= COMPRESS_FROM
    if compressed:
        body = gzip.compress(body, COMPRESS_LEVEL)
    headers = [(k, v) for k, v in messages[0]["headers"] if k.lower() != b"content-length"]
    return Answer(messages[0]["status"], headers, body, compressed, versions, time.monotonic())


async def _send(answer: Answer, scope: Scope, send: Send) -> None:
    headers, body, asked = [*answer.headers], answer.body, Headers(scope=scope)
    etag = dict(headers).get(b"etag", b"").decode()
    if etag and etag in asked.get("if-none-match", ""):  # the reader has it already
        await send({"type": "http.response.start", "status": 304, "headers": [h for h in headers if h[0] != b"content-type"]})
        await send({"type": "http.response.body", "body": b""})
        return
    if answer.compressed:
        headers.append((b"vary", b"Accept-Encoding"))
        if "gzip" in asked.get("accept-encoding", ""):
            headers.append((b"content-encoding", b"gzip"))
        else:
            body = await run_in_threadpool(gzip.decompress, body)
    headers.append((b"content-length", str(len(body)).encode()))
    await send({"type": "http.response.start", "status": answer.status, "headers": headers})
    await send({"type": "http.response.body", "body": body})
