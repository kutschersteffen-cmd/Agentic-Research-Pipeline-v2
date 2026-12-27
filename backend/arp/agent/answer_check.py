"""Whether a written answer says what its reads hold (spec agent-layer-parity): every number must stand in a read, and beside
the company the sentence names. A sentence that fails is written again once and else left out, so a wrong figure never
reaches the person; the tables of the reads are shown either way."""
from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from arp.agent.narrative_check import checked_numbers, unverified_numbers
from arp.core.company_names import distinctive_words, words

_NAME_KEYS = ("company_name", "company", "label", "name", "key")
_SENTENCES = re.compile(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ*•-])|(?<=[)%]\.)\s+(?=\d)|\n+")
_HEADING = re.compile(r"^\s*#")


@dataclass(frozen=True)
class Unsupported:
    """A sentence with a number no read holds, or holds only for another company."""

    sentence: str
    numbers: tuple[float, ...]
    reason: str


def _rows(value: Any, name: str | None = None) -> Iterator[tuple[str | None, dict[str, Any]]]:
    """Every record in the reads with the name it belongs to; a record without a name takes the one around it."""
    if isinstance(value, dict):
        own = next((v for k in _NAME_KEYS if isinstance(v := value.get(k), str) and v.strip()), name)
        yield own, value
        yield from ((missing, {}) for missing in value.get("companies_without_value") or [])  # no figure is theirs
        for key, v in value.items():
            if key == "columns" and isinstance(v, list):  # a column's key names a figure ("Revenue"), not a company
                yield from ((None, column) for column in v if isinstance(column, dict))
            else:
                yield from _rows(v, own)
    elif isinstance(value, list):
        for v in value:
            yield from _rows(v, name)


def _flat(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if not isinstance(v, dict | list)}


def _list_lengths(value: Any) -> list[int]:
    if isinstance(value, dict):
        return [n for v in value.values() for n in _list_lengths(v)]
    return [len(value), *(n for v in value for n in _list_lengths(v))] if isinstance(value, list) else []


class _Names:
    """The names in the reads, each found in a text by the words that set it apart from the others."""

    def __init__(self, names: set[str]) -> None:
        self._words = {name: found for name in names if (found := distinctive_words(name, names))}

    def in_order(self, text: str) -> list[str]:
        """The names the text mentions, in the order of their mentions; one mention names the longest fitting name."""
        # "The bank" does not name BANK OF AMERICA: a name starts with a capital or a digit
        tokens = [(w, not token.islower()) for token in text.split() for w in words(token)]
        said = [w for w, _ in tokens]
        out, i = [], 0
        while i < len(said):
            hits = [(len(w), name) for name, w in self._words.items() if tokens[i][1] and said[i:i + len(w)] == w]
            if hits:
                longest = max(n for n, _ in hits)
                out.append(min(name for n, name in hits if n == longest))
                i += longest
            else:
                i += 1
        return out


def _belongs(number_text: str, names: list[str], records: list[tuple[str | None, dict[str, Any]]]) -> bool:
    """Some record of one of `names`, or a record without a name (a total), holds the number."""
    holders = [name for name, row in records if not unverified_numbers(number_text, row)]
    return not holders or any(h is None or h in names for h in holders)


def _misplaced(sentence: str, names: _Names, records: list[tuple[str | None, dict[str, Any]]]) -> list[float]:
    """The sentence's numbers that the reads hold only for companies it does not say them of."""
    said = names.in_order(sentence)
    numbers = checked_numbers(sentence)
    if not said or not numbers:
        return []
    paired = len(said) == len(numbers)  # "RWE 38.2 % and BASF 32.4 %": the first number is the first company's
    return [value for i, (text, value) in enumerate(numbers) if not _belongs(text, [said[i]] if paired else said, records)]


def unsupported(text: str, results: list[Any], question: str) -> list[Unsupported]:
    """The sentences of `text` that the reads do not bear out. A number from the question ("top 10") and the length of a
    list in a read ("the 7 companies") are known too."""
    records = [(name, _flat(row)) for r in results for name, row in _rows(r)]
    names = _Names({name for name, _ in records if name})
    known = [results, _list_lengths(results), [value for _, value in checked_numbers(question)]]
    out = []
    for sentence in filter(None, (s.strip() for s in _SENTENCES.split(text))):
        absent = unverified_numbers(sentence, known)
        if absent:
            out.append(Unsupported(sentence, tuple(absent), "not in the data"))
        elif wrong := _misplaced(sentence, names, records):
            out.append(Unsupported(sentence, tuple(wrong), "the data holds it for another company"))
    return out


def without(text: str, wrong: list[Unsupported]) -> str:
    """`text` without the sentences in `wrong`, and without headings that then stand over nothing."""
    for w in wrong:
        text = text.replace(w.sentence, "", 1)
    lines = [line.rstrip() for line in text.split("\n")]
    kept = [line for i, line in enumerate(lines) if not (_HEADING.match(line) and not _followed(lines[i + 1:]))]
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]{2,}", " ", "\n".join(kept))).strip()


def _followed(rest: list[str]) -> bool:
    line = next((x for x in rest if x.strip(" -*•")), None)
    return line is not None and not _HEADING.match(line)


def repair_request(text: str, wrong: list[Unsupported]) -> str:
    found = "\n".join(f'- "{w.sentence}": {", ".join(f"{n:g}" for n in w.numbers)} ({w.reason})' for w in wrong)
    return (f"Your answer was:\n{text}\n\nThese sentences are not borne out by the reads:\n{found}\n"
            "Write the whole answer again with route answer. Copy each number as it stands in the reads, beside the company it "
            "belongs to; leave out what the reads do not hold.")
