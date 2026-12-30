"""The ways a run finds a company by, and the rule that says whether the model reads a report (spec theme-lab-wide-search).

A way is `words` (a report holds a search word), `code` (the industry code), `meaning`, `segments` (a reported segment holds a
search word) or `chain` (a supplier or customer of a company in the theme). Each is off, "can find" or "must match". The hits of
`code`, `segments` and `chain` are worked out when the list is built and stored with the run, so a resumed run reads the same. The hits
of `meaning` are worked out when the run starts (arp/research/meaning_search.py) and kept apart from the params.

What ARP already stores (spec theme-lab-known-data): a reported segment, a text of the Company Page or an earlier result that holds a search word is a
stored hit. With a report it counts as a hit of the search words; without one a person decides (`known_only`)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from arp.schemas.thematic import FunnelRecord

Way = Literal["words", "code", "meaning", "segments", "chain"]
WAYS: tuple[Way, ...] = ("words", "code", "meaning", "segments", "chain")
WAY_NAMES: dict[str, str] = {
    "words": "search words", "code": "industry code", "meaning": "similar meaning", "segments": "reported segments", "chain": "supply chain"}
_WITHOUT_REPORT: tuple[Way, ...] = ("code", "segments", "chain")  # the ways whose hits the list knows before any report is read
Place = Literal["segments", "pages", "earlier"]  # what ARP already stores, in the order of `find_in`
PLACES: tuple[Place, ...] = ("segments", "pages", "earlier")
PLACE_NAMES: dict[str, str] = {"segments": "its reported segments", "pages": "its Company Page", "earlier": "an earlier theme"}


def way_names(ways: list[str] | tuple[str, ...]) -> str:
    """The names of these ways in the order of `WAYS`."""
    return ", ".join(WAY_NAMES[w] for w in WAYS if w in ways)


class StoredHit(BaseModel):
    """The first stored text that holds a search word of an activity, cut to a few lines."""

    activity_id: str
    text: str


class Hits(BaseModel):
    """What the list found for one company, by the ways that need no report."""

    code: bool = False
    chain: bool = False
    segments: list[str] = Field(default_factory=list)  # the ids of the activities whose search words a reported segment holds
    segment_names: list[StoredHit] = Field(default_factory=list)  # the places of what ARP stores: one entry per activity
    pages: list[StoredHit] = Field(default_factory=list)
    earlier: list[StoredHit] = Field(default_factory=list)

    def stored(self, find_in: list[str], activity_id: str | None = None) -> tuple[Place, str] | None:
        """The first place in `find_in` with a stored hit (for this activity, or any) and its text; none without."""
        for place in PLACES:
            if place not in find_in:
                continue
            found = self.segment_names if place == "segments" else getattr(self, place)
            if hit := next((h for h in found if activity_id in (None, h.activity_id)), None):
                return place, hit.text
        return None


class WideSearch(BaseModel):
    """The ways of one run, as stored in its params. The defaults are the behaviour of a run without them: the search words decide."""

    can_find: list[Way] = Field(default_factory=list)
    must_match: list[Way] = Field(default_factory=list)  # `meaning`, `segments`, `chain`; the words and the code have their own settings
    meaning_top: Literal[25, 50, 100] = 50
    find_in: list[Place] = Field(default_factory=list)  # the places of stored data that count; a run from before has none
    near_words: bool = False
    whole_report: bool = False  # the model gets the whole text of the newest usable report, not passages (spec theme-lab-three-pages)  # a search word of several words is also found where its words stand a little apart
    small_models: bool | None = None
    code_must_match: bool = False  # the scope has industry codes and `code` is not in `can_find`
    check_anyway: list[str] = Field(default_factory=list)
    hits: dict[str, Hits] = Field(default_factory=dict)  # by company id: the real hits, not the ones `check_anyway` implies
    meaning_companies: list[str] = Field(default_factory=list)  # the companies Similar meaning ranks: the list's rows that have a report
    meaning_from: str | None = None  # a repeated run takes the scores of this run
    scores: dict[str, dict[str, FunnelRecord]] = Field(default_factory=dict, exclude=True)  # company id -> activity id -> the small models' score of the run a repeated run copies
    meaning: dict[str, list[str]] = Field(default_factory=dict, exclude=True)  # company id -> the ids of the activities it has a hit by meaning for

    @classmethod
    def from_params(cls, params: dict) -> WideSearch:
        return cls.model_validate({k: params[k] for k in cls.model_fields if params.get(k) is not None})

    def _real(self, company_id: str, activity_id: str) -> set[Way]:
        hit = self.hits.get(company_id) or Hits()
        return {w for w, found in (
            ("code", hit.code), ("meaning", self.meaning_hit(company_id, activity_id)), ("segments", activity_id in hit.segments),
            ("chain", hit.chain)) if found}  # type: ignore[misc]

    def meaning_hit(self, company_id: str, activity_id: str) -> bool:
        return activity_id in self.meaning.get(company_id, ())

    def _on(self, search_words: bool) -> set[Way]:
        """The ways that are not off."""
        on = {*self.can_find, *self.must_match}
        if search_words:
            on.add("words")
        if self.code_must_match:
            on.add("code")
        return on

    def words_on(self, search_words: bool) -> bool:
        return search_words or "words" in self.can_find

    def stored_hit(self, company_id: str, activity_id: str, *, search_words: bool) -> tuple[Place, str] | None:
        """The place and text of what ARP stores that holds a search word of this pair; none while the search words are off.
        `check_anyway` implies none."""
        if not self.words_on(search_words):
            return None
        hit = self.hits.get(company_id)
        return hit.stored(self.find_in, activity_id) if hit else None

    def found_by(self, company_id: str, activity_id: str, *, search_words: bool, words_hit: bool) -> list[str]:
        """The ways with a hit for this pair among those that are not off, then the places of stored data with one; `check_anyway` adds nothing."""
        hit = self._real(company_id, activity_id) | ({"words"} if words_hit else set())
        stored = self.hits.get(company_id) if self.words_on(search_words) else None
        places = [p for p in ("pages", "earlier") if stored and p in self.find_in and any(h.activity_id == activity_id for h in getattr(stored, p))]
        by_segment = bool(stored and "segments" in self.find_in and any(h.activity_id == activity_id for h in stored.segment_names))
        return [w for w in WAYS if w in self._on(search_words) and w in hit or (w == "segments" and by_segment)] + places

    def reads(self, company_id: str, activity_id: str, *, search_words: bool, words_hit: bool) -> bool:
        """Rules 4 to 6 of the spec: whether the model reads a report that has a document and passed the search-words rule."""
        if search_words or self.code_must_match or self.must_match or not self.can_find:
            return True
        hit = {"words"} if words_hit else set()
        hit |= set(_WITHOUT_REPORT) if company_id in self.check_anyway else self._real(company_id, activity_id)
        return bool(hit & set(self.can_find))
