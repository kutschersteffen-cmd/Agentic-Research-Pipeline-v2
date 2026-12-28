"""Which tables were named while an answer was made. Whoever keeps the answer needs them to know when it is out of date.

A name counts when it stands anywhere in a statement of this process, whichever thread sent it: too many tables only make a
kept answer go sooner, one too few would leave an old one standing. Leaf module: `arp.db.engine` imports it."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from functools import lru_cache
from typing import NamedTuple

_open: list[set[str]] = []  # one set per answer being made now; append, remove and iterating a copy are safe across threads


DOCUMENTS = "app_documents"  # one table for many features: each namespace of it counts its changes for itself
_IN_DOCUMENTS = re.compile(rf"(?:from|join|into|update|,)\s+{DOCUMENTS}\b(?!\.)", re.I)  # not the columns of a select list
_NAMESPACE = re.compile(r"\bnamespace\s*(?:=|\bIN\b)\s*(\([^)]*\)+[^)]*\)|\([^)]*\)|%\(\w+\)s|'[^']*')", re.I)
_NAMED = re.compile(r"%\((\w+)\)s|'([^']*)'")


class _Statement(NamedTuple):
    words: frozenset[str]
    parameters: tuple[str, ...]  # those that name a namespace


@lru_cache(maxsize=4096)
def _read(statement: str) -> _Statement:
    words = frozenset(re.findall(r"[a-z_][a-z0-9_]*", statement.lower()))
    filters = _NAMESPACE.findall(statement) if DOCUMENTS in words else []
    if not filters or len(filters) < len(_IN_DOCUMENTS.findall(statement)):
        return _Statement(words, ())  # no documents, or perhaps all of them
    named = [name for found in filters for name in _NAMED.findall(found)]
    literals = {document_counter(literal) for parameter, literal in named if not parameter}
    return _Statement(words - {DOCUMENTS} | literals, tuple(parameter for parameter, _ in named if parameter))


def document_counter(namespace: str) -> str:
    return f"{DOCUMENTS}:{namespace}"


def note_statement(statement: str, parameters: object) -> None:
    if not _open:
        return
    words, named = _read(statement)
    if named and not isinstance(parameters, Mapping):  # a bulk write
        note([DOCUMENTS])
    elif named:
        note([document_counter(str(parameters[name])) for name in named])  # type: ignore[index]
    note(words)


def note(tables: Iterable[str]) -> None:
    """For a value taken from memory: the tables it was made of."""
    for names in list(_open):
        names.update(tables)


@contextmanager
def noted() -> Iterator[set[str]]:
    """Collects every word of the statements sent inside the block; `table_versions.tables_among` keeps the tables among them."""
    names: set[str] = set()
    _open.append(names)
    try:
        yield names
    finally:
        _remove(names)


def _remove(names: set[str]) -> None:
    for i, other in enumerate(_open):
        if other is names:  # two empty sets are equal, so not `list.remove`
            del _open[i]
            return
