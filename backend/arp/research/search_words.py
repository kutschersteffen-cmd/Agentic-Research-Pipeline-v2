"""Decides without a model whether a company's reports are worth reading for an activity.

In a broad index about nine of ten companies never mention a narrow theme. Their reports hold none of the activity's
search words, so three model calls per company could only answer "none". Such a company is reported as not read.
The rule skips only where it is safe: the activity needs a plain search word ("electrolyser", not only "PEM electrolysis"
or "SOEC"), and every report must be English, because the search words usually are."""

from __future__ import annotations

import re
from collections import Counter

from arp.normalise.locale import detect_language
from arp.schemas.common import SourceDocument

# Plain replacements: on a report of a million characters several times faster than a regex or a translation table.
_ONE_SPELLING = [("-\n", ""), ("\u2010\n", ""), ("\u00ad", ""), *((dash, " ") for dash in "-\u2010\u2011\u2012\u2013\u2014"), ("z", "s"),
                 ("aluminium", "aluminum"), ("fibre", "fiber"), ("centre", "center")]
_PLAIN_LENGTH = 4
_LONG_LENGTH = 6  # a word this long also counts inside another one ("electrolysers", "Wasserelektrolyse")
_LANGUAGE_SAMPLE = 200_000


def _normalised(text: str) -> str:
    """One spelling for "Electrolyzer", "electro-\\nlyser" and "electrolyser"."""
    text = text.casefold()
    for found, spelling in _ONE_SPELLING:
        text = text.replace(found, spelling)
    return " ".join(text.split())


def _is_plain(word: str) -> bool:
    return len(word) >= _PLAIN_LENGTH and not word.isupper() and " " not in _normalised(word)


def plain_words(words: list[str]) -> list[str]:
    """The search words that name the activity on their own ("electrolyser", not "PEM electrolysis" or "SOEC")."""
    return [w for w in words if _is_plain(w)]


def _in(text: str, word: str) -> bool:
    if len(word) >= _LONG_LENGTH:
        return re.sub(r"(ies|y|s)$", "", word) in text  # "batteries" also finds "battery"
    return word in text and re.search(rf"\b{re.escape(word)}(?:e?s)?\b", text) is not None


def _near(text: str, word: str) -> bool:
    """A search word of several words is found where all its words stand, in any order, within `n + 3` words of the text (`n`: its words),
    each by the rule for single words. "hydrogen generation" finds "hydrogen based energy generation", not a text where the two are far apart."""
    parts = Counter(p for part in word.split() if (p := re.sub(r"^\W+|\W+$", "", part)))
    size = parts.total()
    if size < 2 or any(_stem(part) not in text for part in parts):  # most reports lack one of the words
        return False
    events: list[tuple[int, str]] = []  # the place of each found word, counted in words of the text
    seen: Counter[str] = Counter()
    low = position = last = 0
    for start, part in sorted((m.start(), p) for p in parts for m in _matches(text, p)):
        position += text.count(" ", last, start)  # one space between two words, see `_normalised`
        last = start
        events.append((position, part))
        seen[part] += 1
        while position - events[low][0] > size + 2:  # a window of n + 3 consecutive words
            seen[events[low][1]] -= 1
            low += 1
        if seen >= parts:  # "end to end" needs two "end"
            return True
    return False


def _stem(word: str) -> str:
    """The part of a word that stands in a text whatever its ending."""
    return re.sub(r"(ies|y|s)$", "", word) if len(word) >= _LONG_LENGTH else word


def _matches(text: str, word: str) -> list[re.Match]:
    """Where a single word is found in a text, by the rule of `_in`."""
    if len(word) >= _LONG_LENGTH:
        return list(re.finditer(re.escape(_stem(word)), text))
    return list(re.finditer(rf"\b{re.escape(word)}(?:e?s)?\b", text)) if word in text else []


def _found(text: str, word: str, near: bool) -> bool:
    return _in(text, word) or (near and _near(text, word))


def _is_english(document: SourceDocument) -> bool:
    return (document.language or detect_language(document.full_text[:_LANGUAGE_SAMPLE])) == "en"


def prepared(texts: list[str]) -> list[str]:
    """Search words or names in the one spelling a report is compared in, to prepare them once for many comparisons."""
    return [t for text in texts if (t := _normalised(text))]


def names_hold_word(names: list[str], words: list[str], near: bool = False) -> bool:
    """A name (of a reported segment or product line) holds one of the search words, found as in a report: "robot" finds
    "Industrial robots", not "Robotics". Both lists are as `prepared` gives them. `near`: words that stand apart count."""
    return any(_found(name, word, near) for name in names for word in words)


def words_not_found(documents: list[SourceDocument], activity_words: list[str], more_words: tuple[str, ...] = (), near: bool = False) -> list[str]:
    """The words that were looked for when no report holds any of them; empty when the model should read the reports."""
    words = [w for w in dict.fromkeys([*activity_words, *more_words]) if _normalised(w)]
    if not documents or not plain_words(activity_words):
        return []
    wanted = [_normalised(w) for w in words]
    for document in documents:
        text = _normalised(document.full_text)
        if any(_found(text, w, near) for w in wanted) or not _is_english(document):
            return []
    return words
