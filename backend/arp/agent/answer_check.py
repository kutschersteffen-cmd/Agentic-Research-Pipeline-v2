"""Whether a written answer says what its reads hold (spec agent-layer-parity): every number must stand in a read, and beside
the company the sentence names. A sentence that fails is written again once and else left out, so a wrong figure never
reaches the person; the tables of the reads are shown either way."""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from arp.agent.narrative_check import Figures, checked_numbers
from arp.core.company_names import distinctive_words, words

_NAME_KEYS = ("company_name", "company", "label", "name", "key")
_DIGIT = re.compile(r"\d")
_SENTENCES = re.compile(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ*•-])|(?<=[)%]\.)\s+(?=\d)|\n+")
_NOT_AN_END = re.compile(r"\b(?:Mrd|Mio|Tsd|Inc|Corp|Co|Ltd|Nr|No|St|Dr|bzw|ca|vs|approx|z\.\s?B|U\.S)\.$")  # "99,5 Mrd. EUR", "Apple Inc. had"
_IN_TURN = re.compile(r"\b(?:respectively|jeweils|beziehungsweise|bzw)\b", re.IGNORECASE)
_HEADING = re.compile(r"^\s*#")
# "lower" counts only after a percentage: "18,756, lower than Ford's" is no minus.
# "a net loss of 18,756" and "revenue fell by 5 %" say in words the minus the data holds
_MINUS_SAID = re.compile(
    r"\b(?:loss|losses|lost|loses|losing|negative|deficit|minus|down|fell|falls?|fallen|declin\w*|decreas\w*|drop(?:s|ped)?|shrank|shrunk"
    r"|\w*verlust\w*|verlor\w*|verlier\w*|negativ\w*|\w*fehlbetrag\w*|\w*rückgang\w*|sank|sanken|gesunken|fiel|fielen|gefallen|schrumpf\w*"
    r"|geschrumpft|zurückgegangen|in the red|rote[nr]? Zahlen|contract(?:s|ed|ing)"
    r"|(?<=% )(?:lower|less|niedriger|weniger))\b", re.IGNORECASE)
_NO_LOSS = re.compile(r"\b(?:no|not a|without an?|without|kein\w*|ohne)\s+(?:\w+\s+)?(?:loss|losses|decline|\w*verlust\w*|\w*rückgang\w*)\b", re.IGNORECASE)
# right before a number: the number itself is the loss, so it must be stored with a minus. "fell by" is not here: a
# reduction may be stored without one ("target reduction 38.2 %")
_IS_THE_MINUS = re.compile(
    r"\b(?:(?:net|operating|a) loss (?:of|amounting to|totall?ing)|(?:net|operating) loss(?: \w+){0,3} (?:was|were|came to|amounted to|stood at)"
    r"|\w*verlust (?:von|betrug|lag bei|(?:\w+ ){1,3}(?:betrug|lag bei)))\s+(?:(?:about|around|some|rund|etwa)\s+)?(?:USD |EUR |[$€£])?$", re.IGNORECASE)
_KEPT_AS_LOSS = re.compile(r"loss|verlust", re.IGNORECASE)  # a field that holds losses without a minus
_PLUS_SAID = re.compile(r"\b(?:earn\w*|profits?|gain\w*|rose|grew|increas\w*|verdien\w*|\w*gewinn\w*|stieg\w*|gestiegen|wuchs\w*|gewachsen)\b", re.IGNORECASE)
# what a record without a name may hold for a sentence about a company: "Ford is above the median of 5,879"
_OF_ALL = re.compile(r"\b(?:median\w*|averages?|mean|totals?|sum|together|combined|overall|all|\w*durchschnitt\w*|mittel\w*|summe|insgesamt|zusammen|gesamt\w*|alle[nr]?)\b", re.IGNORECASE)
_CLAUSE = re.compile(r"[,;:]\s|\b(?:while|whereas|but|and|während|aber|und)\b", re.IGNORECASE)
_POSSESSIVE = re.compile(r"['’]s\b|(?<=s)['’](?!\w)", re.IGNORECASE)


@dataclass(frozen=True)
class Unsupported:
    """A sentence with a number no read holds, or holds only for another company."""

    sentence: str
    numbers: tuple[float, ...]
    reason: str


def _sentences(text: str) -> list[str]:
    """The sentences and lines of `text`, each exactly as it stands there."""
    out, start = [], 0
    for end in _SENTENCES.finditer(text):
        if "\n" in end.group() or not _NOT_AN_END.search(text[start:end.start()]):
            out.append(text[start:end.start()])
            start = end.end()
    return [s.strip() for s in (*out, text[start:]) if s.strip()]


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
    """The record's own figures. Its rank is none: "the largest of the 3 companies" is not about the company on rank 3."""
    return {k: v for k, v in row.items() if k != "rank" and not isinstance(v, dict | list)}


def _quoted(value: Any) -> list[float]:
    """The numbers a read states in prose: a passage of a filing, the rationale of a vote, the text of a commitment."""
    if isinstance(value, dict):
        return [n for k, v in value.items() if k not in _NAME_KEYS for n in _quoted(v)]
    if isinstance(value, list):
        return [n for v in value for n in _quoted(v)]
    return [n for _, n in checked_numbers(value)] if isinstance(value, str) and " " in value and _DIGIT.search(value) else []


def _list_lengths(value: Any) -> list[int]:
    if isinstance(value, dict):
        return [n for v in value.values() for n in _list_lengths(v)]
    return [len(value), *(n for v in value for n in _list_lengths(v))] if isinstance(value, list) else []


def _spellings(token: str) -> list[set[str]]:
    """The words of a token, each with what it may be without a genitive: "SAP's", "Siemens'", "BMWs"; but "McDonald's" is a name."""
    whole, plain = words(token), words(_POSSESSIVE.sub("", token))
    found = [{w} for w in whole]
    if found and len(plain) == len(whole):
        found[-1] |= {plain[-1]} | ({whole[-1][:-1]} if whole[-1].endswith("s") and len(whole[-1]) > 3 else set())
    return found


class _Names:
    """The names in the reads, each found in a text by the words that set it apart from the others."""

    def __init__(self, names: set[str]) -> None:
        alike: defaultdict[str, list[str]] = defaultdict(list)  # only names with the same first word can be mixed up
        for name in names:
            alike[next(iter(words(name)), "")].append(name)
        self._words = {name: found for group in alike.values() for name in group if (found := distinctive_words(name, group))}

    def in_order(self, text: str) -> list[tuple[int, str]]:
        """The names the text mentions with their places, in order; one mention names the longest fitting name."""
        # "The bank" does not name BANK OF AMERICA: a name starts with a capital or a digit
        tokens = [(w, not token[0].islower(), token.start()) for token in re.finditer(r"\S+", text) for w in _spellings(token[0])]
        said = [w for w, *_ in tokens]
        out, i = [], 0
        while i < len(said):
            hits = [(len(w), name) for name, w in self._words.items() if tokens[i][1] and len(w) <= len(said) - i and all(x in s for x, s in zip(w, said[i:], strict=False))]
            if hits:
                longest = max(n for n, _ in hits)
                out.append((tokens[i][2], min(name for n, name in hits if n == longest)))
                i += longest
            else:
                i += 1
        return out


def _belongs(number_text: str, names: list[str], records: list[tuple[str | None, Figures]], of_all: bool) -> bool:
    """A record of one of `names` holds the number, or no other company's does. A record without a name (a median, a total)
    settles it only in a sentence that speaks of all: the median is also the figure of the company in the middle."""
    holders = [name for name, figures in records if not figures.missing(number_text)]
    return all(h is None for h in holders) or any(h in names or (h is None and of_all) for h in holders)


def _alternate(names_at: list[int], sentence: str, numbers: list[tuple[str, float]]) -> bool:
    """"RWE 38.2 % and BASF 32.4 %", or the numbers first: each number stands beside a name of its own. "Apple grew from 383 to
    391, ahead of Microsoft" does not say which number is whose."""
    at, places = 0, []
    for text, _ in numbers:
        found = sentence.find(text.rstrip("%").rstrip(), at)
        if found < 0:
            return False
        places.append((found, "number"))
        at = found + 1
    order = [kind for _, kind in sorted([*places, *((n, "name") for n in names_at)])]
    return all(a != b for a, b in zip(order, order[1:], strict=False))


def _as_meant(sentence: str, numbers: list[tuple[str, float]], known: Figures, losses_without_minus: bool) -> list[str]:
    """The numbers of `sentence` as the data writes them: with a minus where the words say it ("a net loss of 18,756"), unless
    the number's own clause says the opposite ("Ford earned 5,879"). A gain told as "a net loss of 5,879" gets the minus too,
    and is then not in the data."""
    sentence = _NO_LOSS.sub(lambda m: " " * len(m[0]), sentence)
    if not _MINUS_SAID.search(sentence):
        return [text for text, _ in numbers]
    out, at = [], 0
    for text, value in numbers:
        start = max(sentence.find(text.rstrip("%").rstrip(), at), at)
        at = start + 1
        clause = sentence[max((m.end() for m in _CLAUSE.finditer(sentence, 0, start)), default=0):]
        if end := _CLAUSE.search(clause, len(text)):
            clause = clause[:end.start()]
        rises = _PLUS_SAID.search(clause) and not _MINUS_SAID.search(clause)
        is_minus = not losses_without_minus and _IS_THE_MINUS.search(sentence[:start])
        out.append(f"-{text}" if value > 0 and (is_minus or not rises and not known.missing(f"-{text}")) else text)
    return out


def _misplaced(sentence: str, numbers: list[tuple[str, float]], meant: list[str], names: _Names, records: list[tuple[str | None, Figures]], about: str) -> list[float]:
    """The sentence's numbers that the reads hold only for companies it does not say them of. One that names no company speaks of `about`."""
    mentions = names.in_order(sentence)
    said = [name for _, name in mentions] or [name for _, name in names.in_order(about)]
    if not said or not numbers:
        return []
    paired = len(said) == len(numbers) and (_IN_TURN.search(sentence) or _alternate([at for at, _ in mentions], sentence, numbers))
    of_all = _OF_ALL.search(sentence) is not None
    return [value for i, (_, value) in enumerate(numbers) if not _belongs(meant[i], [said[i]] if paired else said, records, of_all)]


def unsupported(text: str, results: list[Any], question: str, *, about: str = "") -> list[Unsupported]:
    """The sentences of `text` that the reads do not bear out. A number from the question ("top 10") and the length of a
    list in a read ("the 7 companies") are known too. `about` is the company of a text that is about one."""
    records = [(name, Figures([_flat(row), _quoted(_flat(row))])) for r in results for name, row in _rows(r)]
    names = _Names({name for name, _ in records if name})
    known = Figures([results, _quoted(results), _list_lengths(results), [value for _, value in checked_numbers(question)]])
    losses_without_minus = _MINUS_SAID.search(text) is not None and _KEPT_AS_LOSS.search(str(results)) is not None
    out = []
    for sentence in _sentences(text):
        numbers = checked_numbers(sentence)
        meant = _as_meant(sentence, numbers, known, losses_without_minus)
        absent = [value for (_, value), text in zip(numbers, meant, strict=True) if known.missing(text)]
        if absent:
            out.append(Unsupported(sentence, tuple(absent), "not in the data"))
        elif wrong := _misplaced(sentence, numbers, meant, names, records, about):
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
