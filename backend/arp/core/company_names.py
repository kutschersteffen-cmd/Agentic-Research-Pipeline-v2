"""How well a typed company name fits a registry name. Deterministic, so a name never silently becomes another company:
"Apple" is Apple Inc., not Apple Hospitality REIT; "Total" is not Equus Total Return."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from enum import IntEnum

# Legal forms and share-line words that end a registry name. "N" (registered share) is not one: see REGISTERED_SHARE.
_ENDINGS = frozenset(
    ["inc", "incorporated", "corp", "corporation", "co", "company", "companies", "ltd", "limited", "plc", "llc", "lp", "ag", "se", "sa", "spa", "nv", "bv", "ab", "asa", "oyj", "kgaa", "gmbh", "as", "sab", "holding", "holdings", "group", "the", "adr", "reg"])
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "ø": "o", "æ": "ae", "å": "a"})
_PREFIX_CHARS = 4  # the last word typed may be the start of a longer one ("Rück" of "Rückversicherung")

# Names people use that the registry name does not contain, by ISIN.
_ALIASES = {
    "google": "US02079K3059", "facebook": "US30303M1027", "vw": "DE0007664039", "munich re": "DE0008430026",
    "tsmc": "TW0002330008", "ibm": "US4592001014", "gsk": "GB00BN7SWP63", "p g": "US7427181091",
    "procter and gamble": "US7427181091", "h m": "SE0000106270", "ab inbev": "BE0974293251",
}


class NameFit(IntEnum):
    """Lower is better."""

    LEGAL_NAME = 1  # equal once legal forms are left out
    REGISTERED_SHARE = 2  # the same plus "N": "Siemens" may be SIEMENS N AG as well as the Indian SIEMENS LTD
    LEADING_WORDS = 3  # the name starts with the typed words
    FIRST_LETTERS = 4  # the name starts with the typed letters ("Exxon" of "EXXONMOBIL")
    INNER_WORDS = 5  # the typed words stand somewhere in the name
    LETTERS = 6  # only the letters occur


def words(text: str) -> list[str]:
    """Lower-case words without accents. Dots and apostrophes join ("E.ON" is `eon`), everything else separates."""
    plain = unicodedata.normalize("NFC", text).casefold().translate(_UMLAUTS)
    plain = "".join(c for c in unicodedata.normalize("NFKD", plain) if not unicodedata.combining(c))
    return re.findall(r"[^\W_]+", re.sub(r"[.'’]", "", plain))


def _core(name_words: list[str]) -> list[str]:
    end = len(name_words)
    while end > 1 and name_words[end - 1] in _ENDINGS:
        end -= 1
    return name_words[:end]


def core_words(name: str) -> list[str]:
    """The words of the name without its legal form: "Apple Inc." is `apple`."""
    return _core(words(name))


def has_legal_form(typed: str) -> bool:
    """"Siemens AG", not "Siemens"."""
    return len(_core(words(typed))) < len(words(typed))


_FORMS = {"incorporated": "inc", "corporation": "corp", "company": "co", "companies": "co", "limited": "ltd"}
_NO_FORM = {"holding", "holdings", "group", "the", "adr", "reg"}


def _forms(name: str) -> set[str]:
    found = words(name)
    return {_FORMS.get(w, w) for w in found[len(_core(found)):]} - _NO_FORM


def other_legal_form(typed: str, name: str) -> bool:
    """"Merck KGaA" is not MERCK & CO INC. A name without a legal form contradicts nothing."""
    asked, have = _forms(typed), _forms(name)
    return bool(asked and have) and not asked & have


def _starts(have: list[str], wanted: list[str]) -> bool:
    if "".join(wanted) in {"".join(have[:n]) for n in range(1, len(have) + 1)}:  # "JP Morgan" of "JPMORGAN CHASE"
        return True
    if len(wanted) > len(have) or have[:len(wanted) - 1] != wanted[:-1]:
        return False
    last, found = wanted[-1], have[len(wanted) - 1]
    return found == last or (len(wanted) > 1 and len(last) >= _PREFIX_CHARS and found.startswith(last))


def fit(typed: str, name: str) -> NameFit:
    """How `typed` fits the registry name `name`; `LETTERS` when no whole word fits."""
    wanted, have = _core(words(typed)), words(name)
    if not wanted or not have:
        return NameFit.LETTERS
    core = _core(have)
    if core == wanted or "".join(core) == "".join(wanted):
        return NameFit.LEGAL_NAME
    if core == [*wanted, "n"]:
        return NameFit.REGISTERED_SHARE
    if _starts(have, wanted):
        return NameFit.LEADING_WORDS
    if any(have[i:i + len(wanted)] == wanted for i in range(1, len(have) - len(wanted) + 1)):
        return NameFit.INNER_WORDS
    if "".join(have).startswith("".join(wanted)):
        return NameFit.FIRST_LETTERS
    return NameFit.LETTERS


def best_fits(typed: str, names: dict[str, str]) -> list[str]:
    """The keys of the names `typed` fits best. "Siemens" fits SIEMENS LTD and SIEMENS N AG alike: both are the bare name."""
    fits = {key: NameFit.LEGAL_NAME if (f := fit(typed, name)) == NameFit.REGISTERED_SHARE else f for key, name in names.items()}
    best = min(fits.values(), default=None)
    return [key for key, f in fits.items() if f == best and not other_legal_form(typed, names[key])]


# First words of company names that a sentence also uses without meaning the company.
_ORDINARY = frozenset(
    ["the", "united", "target", "general", "first", "national", "american", "european", "global", "international", "world", "new", "best", "block", "gap",
     "match", "progressive", "public", "principal", "southern", "western", "northern", "eastern", "north", "south", "east", "west", "standard",
     "state", "capital", "energy", "power", "water", "air", "bank", "health", "home", "city", "life", "key", "total", "delta", "alpha", "edge",
     "next", "sector", "value", "revenue", "net", "data", "green", "industrial", "industries", "financial", "digital", "advanced", "applied",
     "consolidated", "universal", "summit", "core", "central", "pacific", "atlantic", "china", "india", "japan", "germany", "america", "europe",
     "us", "uk", "eu", "deutsche", "swiss", "royal", "union", "allied", "federal", "real", "trade", "old", "great", "super", "smart", "clean",
     "solar", "gas", "oil", "steel", "gold", "silver", "technology", "holding", "group", "in", "on", "at", "as", "we", "it", "all", "one", "two",
     "german", "french", "british", "italian", "spanish", "dutch", "swedish", "danish", "norwegian", "austrian", "belgian", "chinese", "japanese",
     "indian", "korean", "canadian", "mexican", "brazilian", "australian", "russian", "asian", "african", "arab", "israeli", "turkish", "nordic",
     "france", "italy", "spain", "canada", "mexico", "brazil", "australia", "korea", "taiwan", "asia", "africa", "israel", "sweden", "norway",
     "denmark", "finland", "austria", "belgium", "netherlands", "switzerland", "poland", "turkey", "ireland", "singapore"])


def is_ordinary(word: str) -> bool:
    """A word that a sentence uses without meaning the company it begins: "German revenue"."""
    return word in _ORDINARY


def distinctive_words(name: str, others: Iterable[str]) -> list[str]:
    """The fewest leading words that name this company among `others`: "rwe" of "RWE AG", "deutsche bank" beside
    "DEUTSCHE TELEKOM N AG", "united rentals" and not "united". Empty for a name that is an ordinary word ("TARGET CORP")."""
    own = _core(words(name))
    rest = [_core(words(o)) for o in others if o != name]
    for n in range(1, len(own) + 1):
        if len("".join(own[:n])) >= 2 and not (n == 1 and own[0] in _ORDINARY) and not any(o[:n] == own[:n] for o in rest):
            return own[:n]
    return [] if len(own) == 1 and own[0] in _ORDINARY else own


def alias_isin(typed: str) -> str | None:
    """The ISIN behind a name people use that no registry name contains ("Google")."""
    return _ALIASES.get(" ".join(words(typed)))
