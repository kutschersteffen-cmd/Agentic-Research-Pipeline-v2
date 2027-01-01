"""Fixed checks on the numbers a report prints, before a model reads them: which of them can be the value a schema field asks for.

Everything about the topic comes from the field: what the number is called (`seed_keywords`, `name`), what it is not
(`exclusion_keywords`, and the keywords of the schema's other number fields), its unit and its type. A number that contradicts
the field goes to the end of the list; one whose year, unit or level is not printed beside it stays, further back, and nothing is guessed."""

from __future__ import annotations

import functools
import json
import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from arp.extraction.printed_numbers import PrintedNumber
from arp.normalise.units import dimensions_in, names_money
from arp.retrieval.financial_tokens import uk_us_variants
from arp.schemas.datapoints import FieldDataType, FieldDefinition

NUMBER_TYPES = frozenset({FieldDataType.NUMBER, FieldDataType.CURRENCY_AMOUNT, FieldDataType.PERCENTAGE})
SAME_VALUE = 0.006  # relative: 10,563.9 in a table and $10.6 billion in a sentence are one value
CLEAR_POINTS, CLEAR_LEAD = 5.0, 1.0  # set on 40 reports; see `clear`
NEAREST = 0.5  # set on 80 reports; see `nearness`

_RATE = re.compile(r"\bintensity\b|\bratio\b|adjusted for|\bper (?!cent\b|annum\b|year\b)\w|[a-z] ?/ ?(?:revenue|turnover|fte|employee)", re.IGNORECASE)
AHEAD = re.compile(r"\btargets?\b|\bgoals?\b|\breduc|\bavoid|\bsaved?\b|\bsavings?\b|\bbaseline\b|\bbase year\b|\bby 20[3-9]\d", re.IGNORECASE)
_CHANGE = re.compile(r"\bchange\b|\bvariance\b|\bincrease|\bdecrease|\bgrowth\b|\byoy\b|year[- ]on[- ]year|\bvs\b", re.IGNORECASE)
PART = re.compile(r"\bof which\b|\bsegment|\bdivision|\bregion|\bcountry\b|\bsites?\b|\bsubsidiar|\bjoint venture|\bassociates?\b|\bbusiness unit|"
                   r"\bcategory\b|\bexcluding\b|\bless\b|\bdiscontinued\b|\bquarter\b|\bper share\b", re.IGNORECASE)
WHOLE = re.compile(r"\btotal\b|\bgroup\b|\bgross\b|\bconsolidated\b|\boverall\b", re.IGNORECASE)
_TOTAL_WORDS = re.compile(r"\b(?:total|sub-?total|grand|group|sum|in|of|metric|tonn?e?s?|gigajoules?|kilolit\w+|\w{1,3})\b|[\W\d_]", re.IGNORECASE)
_BARE = re.compile(r"\W*\d{1,2}\W*")  # a day, a note or the number of a chapter, unless a unit stands behind it
_LOWERED = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_LETTERS = re.compile(r"[^\W\d_]{2,}")
_LONE_NUMBER = re.compile(r"(?<!\w)\d+(?!\w)")  # the 1 of "Scope 1", not the 2 of "CO2"
_NAME_AND_NUMBER = re.compile(r"([^\W\d_]+)[\s:‐‑–-]+(\d+)(?!\w)")  # "scope 1", "scope-1"
_PERCENT = re.compile(r"\s*%")
_DECLARED_AHEAD = re.compile(r"target|goal|reduc|planned|baseline|base year|avoid|saving", re.IGNORECASE)


@dataclass(frozen=True)
class Checked:
    number: PrintedNumber
    points: float
    against: tuple[str, ...] = ()  # why it cannot be the value


@dataclass(frozen=True)
class Found:
    """One value and the places that print it, the best first."""

    points: float
    places: tuple[Checked, ...]


@dataclass(frozen=True)
class Wording:
    """What `nearness` compares: the words of a text, and the numbers that stand alone in it."""

    words: frozenset[str]
    numbers: frozenset[str]
    named: frozenset[tuple[str, str]]  # a word and the number behind it: scope, 1


@dataclass(frozen=True)
class Wanted:
    field: FieldDefinition
    label: re.Pattern
    wordings: tuple[Wording, ...]  # of each phrase of the label
    others: re.Pattern | None  # labels of other number fields that are no part of this one's
    excluded: re.Pattern | None
    dimensions: frozenset[str]
    money: bool
    percent: bool
    rate: bool
    ahead: bool  # the field itself asks for a target, a reduction or a base year
    change: bool  # or for a change
    whole: bool  # the figure of the whole company
    part: re.Pattern | None  # the names of the part of the company it is about
    either: bool  # the whole or a part, the answer says which


def _phrases(words: Iterable[str]) -> re.Pattern | None:
    """Any of the phrases as whole words: in singular and plural, in UK and US spelling, with any sign or space between the words."""
    parts = []
    for phrase in sorted({p.strip().lower().translate(_LOWERED) for p in words if p.strip()}, key=len, reverse=True):
        if tokens := re.findall(r"[^\W_]+", phrase):
            parts.append(r"[\W_]*".join(_spellings(t) for t in tokens))
    return re.compile(rf"(?<![^\W_])(?:{'|'.join(parts)})(?![^\W_])", re.IGNORECASE) if parts else None


def _spellings(word: str) -> str:
    forms = {v[:-1] if len(v) > 4 and v.endswith("s") and not v.endswith("ss") else v for v in (word, *uk_us_variants(word))}
    return f"(?:{'|'.join(sorted(map(re.escape, forms)))})(?:s|es)?"


def _is_unit(text: str) -> bool:
    return bool(dimensions_in(text)) and len(text.split()) == 1


@functools.lru_cache(maxsize=1)
def _field_words() -> dict[str, list[str]]:
    """How English, German and French reports print the value of a shipped field, by its id. Kept beside the schemas, as the glossary of
    the search is: a word added here makes no new version of a field, so nothing is read again."""
    listed = json.loads(Path(__file__).with_name("field_words.json").read_text(encoding="utf-8"))
    return {field_id: [w for language in ("en", "de", "fr") for w in entry.get(language, [])]
            for entry in listed.values() for field_id in entry["fields"]}


def wanted(field: FieldDefinition, siblings: Sequence[FieldDefinition] = ()) -> Wanted | None:
    """What the schema says about the number; None for a field that asks for no number. Where the field leaves `whose` or `value_kind`
    open, its name and description decide."""
    if field.data_type not in NUMBER_TYPES:
        return None
    own = [w for w in (*field.seed_keywords, field.name) if not _is_unit(w)]
    phrases = [*own, *_field_words().get(field.source_field_id or field.field_id, [])]
    label = _phrases(phrases)
    if label is None:
        return None
    others = [w for s in siblings if s.field_id != field.field_id and s.data_type in NUMBER_TYPES for w in s.seed_keywords
              if not _is_unit(w) and not label.search(w) and not any(w.lower() in o.lower() for o in own)]
    asked = f"{field.name} {field.description}"
    unit = " ".join(filter(None, [field.unit, *(w for w in field.seed_keywords if _is_unit(w))]))
    kind, whose = field.value_kind, field.whose
    return Wanted(field=field, label=label, wordings=tuple(map(_wording, phrases)), others=_phrases(others),
                  excluded=_phrases([*field.exclusion_keywords, *field.check_config.stop_words]),
                  dimensions=frozenset() if field.unit_as_printed else frozenset(dimensions_in(unit)), money=field.data_type == FieldDataType.CURRENCY_AMOUNT,
                  percent=field.data_type == FieldDataType.PERCENTAGE, rate=bool(_RATE.search(f"{field.name} {field.unit or ''}")),
                  ahead=kind in ("target", "base_year", "either") if kind else bool(_DECLARED_AHEAD.search(field.name)),
                  change=kind == "change" if kind else bool(_CHANGE.search(field.name)),
                  whole=whose == "company" if whose else bool(WHOLE.search(asked)) and not PART.search(asked),
                  part=_phrases([*field.part_words, field.part or ""]) if whose == "part" else None, either=whose == "either")


def _wording(text: str) -> Wording:
    text = text.lower().translate(_LOWERED)
    return Wording(frozenset(map(_singular, _LETTERS.findall(text))), frozenset(_LONE_NUMBER.findall(text)),
                   frozenset((_singular(word), number) for word, number in _NAME_AND_NUMBER.findall(text)))


def _singular(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def nearness(n: PrintedNumber, want: Wanted) -> float:
    """How much of its wording the number's row shares with the field's nearest phrase, from 0 to 1. It also finds "provided by (used in)
    operating activities", which holds no phrase word for word. The text at the number may be a unit alone, so the whole row counts too."""
    texts = _wording(n.near), _wording(n.left[-110:])
    if any(_names_another(text, want.wordings) for text in texts):
        return 0.0
    return max(_shared(text, phrase) for text in texts for phrase in want.wordings)


def _shared(text: Wording, phrase: Wording) -> float:
    both = text.words & phrase.words
    if sum(len(word) > 2 for word in both) < 2 or not phrase.numbers <= text.numbers:  # "total" alone fits everything
        return 0.0
    return 2 * len(both) / (len(text.words) + len(phrase.words))


def _names_another(text: Wording, phrases: Sequence[Wording]) -> bool:
    """Scope 2 is not Scope 1, whichever phrase of the field fits otherwise."""
    asked = {pair for phrase in phrases for pair in phrase.named} if text.named else set()
    unlike = {word for word, _ in text.named - asked} & {word for word, _ in asked}
    return bool(unlike - {word for word, _ in text.named & asked})


def asks_for_the_company(field: FieldDefinition) -> bool:
    """Whether the number has to be the one of the whole company: the schema says so, or names no part. A field of an object (a plant,
    a project, an executive) without a word on it belongs to that object."""
    return field.whose == "company" or (field.whose is None and not field.object_type and not PART.search(f"{field.name} {field.description}"))


def check(n: PrintedNumber, want: Wanted, fiscal_year: int | None) -> Checked:
    against = _against(n, want, fiscal_year)
    return Checked(n, _points(n, want, fiscal_year), tuple(against))


def _against(n: PrintedNumber, want: Wanted, fiscal_year: int | None) -> Iterable[str]:
    beside = n.left[-110:]
    if not want.label.search(n.around):
        yield "label"
    if n.value < 100 and n.value == int(n.value) and any(m.end() > len(n.left) for m in want.label.finditer(f"{n.left} {n.text}")):
        yield "part of the label"  # the 1 of "Scope 1"
    if fiscal_year and n.year and n.year < fiscal_year and not want.ahead:
        yield "year"
    if want.percent and not want.change and not 0 <= n.value <= max(100, want.field.check_config.max_value or 0):
        yield "size"
    if not want.percent and n.percent and not want.rate:
        yield "unit"
    if not want.percent and n.value == int(n.value) and 1990 <= n.value <= 2060 and not re.search(r"\d[,. ]\d{3}", n.text):
        yield "a year"
    if not want.rate and not want.percent and _RATE.search(beside):
        yield "rate"
    if want.excluded and want.excluded.search(beside):
        yield "excluded keyword"
    limits = want.field.check_config
    if want.percent and ((limits.min_value is not None and n.value < limits.min_value) or (limits.max_value is not None and n.value > limits.max_value)):  # any other number may be printed at another scale
        yield "range"


def is_bare(n: PrintedNumber) -> bool:
    return bool(_BARE.fullmatch(n.text)) and not n.percent and not dimensions_of(n.right[:20])


def _points(n: PrintedNumber, want: Wanted, fiscal_year: int | None) -> float:
    beside, near = n.left[-110:], n.near[-90:]
    label = _label_points(n, want, beside)
    points = label + (1.0 if _has_unit(n, want) else 0.0)
    if want.others and want.others.search(near):
        points -= 1.5
    if want.others and want.others.search(n.column):
        points -= 1.0
    if not want.ahead:
        points -= 1.5 * bool(AHEAD.search(f"{beside} {n.column}"))
    points -= not want.change and bool(_CHANGE.search(f"{n.column} {beside[-40:]}"))
    points += _whose_points(n, want, near)
    this_year = fiscal_year is not None and n.year in (fiscal_year, fiscal_year + 1)  # a year to March 2026 is called 2025 or 2026
    points += this_year
    points += 0.7 if n.place == 0 else 0.0 if this_year else -0.8  # without a year the first number of a row is the current one
    if is_bare(n):
        points -= 2.0
    elif len(re.sub(r"\D", "", n.text).strip("0")) < 2:
        points -= 0.7
    return points


def _whose_points(n: PrintedNumber, want: Wanted, near: str) -> float:
    if want.either:
        return 0.0
    if want.part:
        return 2.0 if want.part.search(n.around) else -1.5 * bool(WHOLE.search(f"{near} {n.column}"))
    return 0.4 * bool(WHOLE.search(near)) - bool(PART.search(f"{near} {n.column}"))


def _label_points(n: PrintedNumber, want: Wanted, beside: str) -> float:
    if want.label.search(beside):
        return 2.0
    above = any(want.label.search(h) for h in n.headings)
    only_total = WHOLE.search(n.near) and not _TOTAL_WORDS.sub("", n.near)
    if want.label.search(n.column) or (above and only_total):  # "Total (A+B+C)" is named by the heading of its table
        return 1.5
    return 0.5 * (above or bool(want.label.search(n.above)))


def _has_unit(n: PrintedNumber, want: Wanted) -> bool:
    if want.percent:
        return n.percent or "%" in n.column
    places = (f"{n.text} {n.right[:25]}", n.near, n.column, n.above, *n.headings[:3])
    if want.money:
        return any(names_money(p) for p in places)
    if want.rate:
        return any(_RATE.search(p) for p in places)
    found = set().union(*(dimensions_of(p) for p in places))
    return bool(found & want.dimensions) or ("emissions" in want.dimensions and "mass" in found)


@functools.lru_cache(maxsize=65536)
def dimensions_of(text: str) -> frozenset[str]:
    return frozenset(dimensions_in(text))


def prints(text: str, value: float) -> bool:
    """Whether the text prints this number: its digits, whatever the separators and the scale (1,200 and 1.2 thousand). A percentage has
    no scale: 70% is not 70,000, but may be stored as 0.7."""
    digits = _digits(f"{value:.12g}")
    for run in re.finditer(r"\d(?:[\d.,'’\u00a0\u202f ]*\d)?", text):
        parts = [run[0], *run[0].split()]
        if _PERCENT.match(text, run.end()):
            last = parts.pop()  # "2025 70%": only the number at the sign
            if any(math.isclose(read, v) for read in _readings(last) for v in (value, 100 * value)):
                return True
            parts = parts[1:]
        if digits in map(_digits, parts):
            return True
    return False


def _readings(number: str) -> list[float]:
    """A number with a point and with a comma as its decimal mark, where the text allows it."""
    texts = (number.replace(",", ""), number.replace(".", "").replace(",", "."))
    return [float(t) for t in texts if re.fullmatch(r"\d+(?:\.\d+)?", t)]


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text).strip("0")


def same_value(a: float, b: float) -> bool:
    """Equal, or equal at another scale: 10,563.9 (million) and 10.6 (billion)."""
    if not a or not b:
        return a == b
    ratio = max(a, b) / min(a, b)
    return abs(ratio / 10 ** (3 * round(math.log10(ratio) / 3)) - 1) < SAME_VALUE


def rank(numbers: Iterable[PrintedNumber], want: Wanted, fiscal_year: int | None, keep: int = 60) -> list[Found]:
    """The values beside the field's words, best first; one that contradicts the field stands behind all that do not. A value printed on
    several pages gains a little."""
    checked = [check(n, want, fiscal_year) for n in numbers if want.label.search(n.around)]
    groups: list[list[Checked]] = []
    for c in sorted(checked, key=lambda c: (len(c.against), -c.points))[:keep]:
        group = next((g for g in groups if same_value(g[0].number.value, c.number.value)), None)
        if group:
            group.append(c)
        else:
            groups.append([c])
    found = [Found(g[0].points + 0.5 * min(2, len({c.number.page for c in g if c.against == g[0].against}) - 1), tuple(g)) for g in groups]
    return sorted(found, key=lambda f: (len(f.places[0].against), -f.points))


def clear(found: Sequence[Found]) -> Found | None:
    """The one value the checks alone settle: enough points, and no other value close behind."""
    found = [f for f in found if not f.places[0].against]
    if not found or found[0].points < CLEAR_POINTS or (len(found) > 1 and found[0].points - found[1].points < CLEAR_LEAD):
        return None
    return found[0]
