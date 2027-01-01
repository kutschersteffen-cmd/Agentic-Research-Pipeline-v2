"""The controversial activities of one company (spec non-involvement-verdict, V1 to V5; spec nine-fact-schemas, V6): collections that run, fail or are asked
for twice, items added and rejected, fits corrected, rules saved and verdicts confirmed, in any order and also while a
collection runs. The language model, the published figures and the word search are stand-ins; the rest is the real code."""

from __future__ import annotations

import asyncio
from uuid import UUID, uuid4

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule, run_state_machine_as_test
from sqlalchemy import text

from arp.config import get_settings
from arp.db.companies import ensure_universe_company
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import transaction
from arp.domains.argus.involvement import collect as involvement
from arp.domains.argus.involvement import history, reading, review
from arp.domains.argus.involvement.facts import Published, Segment
from arp.domains.argus.involvement.model import Block, Item, RevenueAmount, SearchPassage, SearchRecord, TextSource
from arp.domains.argus.involvement.overview import overview
from arp.domains.argus.involvement.rules import newest_rules, save_rules
from arp.domains.argus.involvement.schema import build_involvement_schema
from arp.platform.llm.base import LLMUsage

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/domains/argus/involvement/collect.py", "arp/domains/argus/involvement/history.py", "arp/domains/argus/involvement/merge.py",
          "arp/domains/argus/involvement/review.py", "arp/domains/argus/involvement/verdict.py")
SYNC = "11de7832d"

YEAR, ACTIVITY = 2025, "gambling"
SOURCE = TextSource(doc_id="ar", doc_year=YEAR)
FACTS = Published(year=YEAR, group=RevenueAmount(value=100, unit="EUR"), consolidation=None, segments=[Segment("A", RevenueAmount(value=100, unit="EUR"), ["29.10"])],
                  revenue=[], profile="Cars.", profile_source=SOURCE)
ANSWERS = st.sampled_from(["stated", "denied", "possible", "unlikely"])
BLOCKS = st.sampled_from(["segment-1", "profile"])


def _key(item: Item) -> tuple:
    return item.doc_id, item.quote, item.note


class InvolvementMachine(RuleBasedStateMachine):
    def __init__(self, dsn: str, monkeypatch: pytest.MonkeyPatch) -> None:
        super().__init__()
        self.dsn, self.settings = dsn, get_settings()
        with transaction(dsn) as s:
            s.execute(text("DELETE FROM jobs"))
            s.execute(text("DELETE FROM app_documents"))
            self.company: UUID = ensure_universe_company(s, uuid4().hex, name="Acme")
        self.running = False
        self.read, self.found, self.during, self.text = {}, None, lambda: None, "We make cars."
        self.added: set[str] = set()  # ids of the items a person added
        self.rejected: set[tuple] = set()  # what a person rejected and did not take back
        self.confirmed: list[str] = []
        self.replaced: dict[int, dict] = {}  # version -> the collection as it was when a newer one replaced it
        monkeypatch.setattr(involvement, "published", lambda company: FACTS)
        monkeypatch.setattr(involvement, "with_entailment", lambda fits, blocks, activities: [f.model_copy(update={"entailment": 0.1}) for f in fits])
        monkeypatch.setattr(involvement, "_blocks", self._blocks)
        monkeypatch.setattr(involvement, "_searches", self._searches)

    # --- stand-ins

    async def _blocks(self, *_) -> tuple[list[Block], list]:
        return ([Block(id="segment-1", kind="segment", segment="A", text=self.text, source=SOURCE, nace=["29.10"], amount=RevenueAmount(value=100, unit="EUR")),
                Block(id="profile", kind="profile", text="Cars.", source=SOURCE, nace=["29.10"])], [])

    async def _searches(self, name, documents, year, activities, tools) -> list[SearchRecord]:
        passages = [SearchPassage(chunk_id="1", text="Casino night.", source=SOURCE, sort=self.found)] if self.found != "nothing" else []
        return [SearchRecord(activity=a.id, words=a.search_words, documents=1, passages=passages if a.id == ACTIVITY else [], search_complete=True) for a in activities]

    async def complete_structured(self, **_):
        self.during()
        quotes = {"segment-1": self.text, "profile": "Cars."}
        return reading.FitDraft(fits=[reading.FitLine(block=b, activity=ACTIVITY, answer=a, quote=quotes[b]) for b, a in self.read.items()]), LLMUsage()

    # --- what is stored

    def items(self) -> list[Item]:
        evidence, _ = review.load(self.dsn, self.company, YEAR)
        return [i for i in evidence.items if i.activity == ACTIVITY] if evidence else []

    def stored(self) -> tuple[int | None, dict | None]:
        evidence, version = review.load(self.dsn, self.company, YEAR)
        return version, evidence and evidence.model_dump()

    # --- steps

    @initialize(collected=st.sampled_from([True, True, True, False]), segment=st.sampled_from(["unlikely", "denied"]), found=st.sampled_from([None, "nothing"]))
    def begin(self, collected, segment, found):
        """Mostly with evidence that shows no involvement: from there the steps are worth trying."""
        if collected:
            self.start()
            self.finish(segment, "unlikely", found, False, False)

    @rule()
    def ask(self):
        self.start()

    def start(self):
        try:
            with involvement.may_start(self.company, self.dsn):
                involvement.start(self.company, self.settings)
        except involvement.CannotCollect:
            assert self.running, "V5: a collection was refused although none runs"
            return
        assert not self.running, "V5: a second collection started"
        self.running = True

    @rule(segment=ANSWERS, profile=ANSWERS, found=st.sampled_from([None, "sells", "mention", "nothing"]), fails=st.booleans(), adds=st.booleans())
    def run(self, segment, profile, found, fails, adds):
        if not self.running:
            self.start()
        self.finish(segment, profile, found, fails, adds)

    @rule(found=st.sampled_from([None, "nothing"]), corrected=st.sampled_from([None, "stated", "possible"]))
    def run_without_a_sign(self, found, corrected):
        """The model finds no involvement, and the segment has another text: a correction of it, also one made just before, is dropped."""
        if corrected:
            self.correct("segment-1", corrected)
        if not self.running:
            self.start()
        self.text = "We build cars." if self.text == "We make cars." else "We make cars."
        self.finish("unlikely", "unlikely", found, False, False)

    def finish(self, segment, profile, found, fails, adds):
        """The queued collection runs. A person may add an item meanwhile; the model may fail after that."""

        before = self.stored()

        def during():
            nonlocal before
            if adds and self.items():
                self.add("for", YEAR)
            before = self.stored()
            if fails:
                raise RuntimeError("model down")

        self.read, self.found, self.during = {"segment-1": segment, "profile": profile}, found, during
        try:
            asyncio.run(involvement.collect(self.company, involvement.Tools(self.settings, self, None, build_involvement_schema())))
        except RuntimeError:
            assert fails, "V5: a collection failed by itself"
        else:
            version, collection = before
            if version is not None:
                self.replaced[version] = collection
        with transaction(self.dsn) as s:
            s.execute(text("UPDATE jobs SET status = :s"), {"s": "failed" if fails else "done"})
        self.running = False

    @rule(effect=st.sampled_from(["for", "against", "neutral", "open"]), year=st.sampled_from([None, YEAR - 1, YEAR]))
    def add(self, effect, year):
        new = review.NewItem(activity=ACTIVITY, effect=effect, note=f"added {len(self.added)}", url="https://example.com", doc_year=year)
        try:
            self.added.add(review.add_item(self.dsn, self.company, YEAR, new, "Ana").id)
        except review.Refused:
            assert review.load(self.dsn, self.company, YEAR) == (None, None), "V2: an item was refused although there is evidence"

    @rule(which=st.integers(0, 9), rejected=st.booleans())
    def reject(self, which, rejected):
        if not (items := self.items()):
            return
        item = items[which % len(items)]
        review.reject_item(self.dsn, self.company, YEAR, item.id, rejected, "Ana")
        (self.rejected.add if rejected else self.rejected.discard)(_key(item))

    @rule(block=BLOCKS, answer=ANSWERS)
    def correct(self, block, answer):
        note = f"{block} is {answer}"
        try:
            review.correct_fit(self.dsn, self.company, YEAR, block, ACTIVITY, review.FitCorrection(answer=answer, note=note), "Ana")
        except review.Refused:
            return
        self.rejected.discard(("ar", None, note))  # said again by a person: it counts again

    @rule(limit=st.sampled_from([0, 1]), word=st.sampled_from(["casino", "poker"]))
    def save_new_rules(self, limit, word):
        now = newest_rules(self.dsn)
        activities = [a.model_copy(update={"search_words": [word]}) if a.id == ACTIVITY else a for a in now.activities]
        save_rules(self.dsn, now.version, now.model_copy(update={"max_unexplained_pct": limit, "activities": activities}), "Ana")

    @rule(old=st.booleans())
    def confirm(self, old):
        now = overview(self.dsn, self.company, YEAR)
        verdict = next(a for a in now.activities if a.activity == ACTIVITY).verdict
        seen = review.SeenVerdict(verdict=verdict, rules_version=now.rules_version - old, evidence_version=now.evidence_version)
        try:
            review.confirm(self.dsn, self.company, YEAR, ACTIVITY, seen, "Ana")
        except review.Refused:
            return
        assert not old, "V1: a verdict read with older rules was confirmed"
        self.confirmed.append(verdict)

    # --- rules

    @invariant()
    def v1_confirmations_only_grow(self):
        stored = JsonDocumentRepo(self.dsn, review.CONFIRMED).get(f"{self.company}:{YEAR}:{ACTIVITY}")
        verdicts = [c["verdict"] for c in stored["confirmations"]] if stored else []
        assert verdicts == self.confirmed, "V1: a confirmation changed without a new one"

    @invariant()
    def v2_added_items_stay(self):
        assert self.added <= {i.id for i in self.items()}, "V2: an item a person added is gone"

    @invariant()
    def v3_a_rejected_item_does_not_count(self):
        assert all(i.rejected_by for i in self.items() if _key(i) in self.rejected), "V3: a rejected item counts again"

    @invariant()
    def v4_no_sign_beside_not_involved(self):
        evidence, _ = review.load(self.dsn, self.company, YEAR)
        now = next(a for a in overview(self.dsn, self.company, YEAR).activities if a.activity == ACTIVITY)
        signs = [i for i in now.items if i.effect in ("for", "open") and not i.rejected_by]
        assert not (now.verdict.startswith("not_involved") and signs), "V4: not involved beside a sign of involvement"
        if evidence and now.verdict.startswith("not_involved"):
            assert all(d.answer in ("denied", "unlikely") for d in evidence.dropped_corrections), "V4: not involved although a correction was dropped"
        if evidence and now.verdict == "not_involved_derived":
            for fit in evidence.fits:
                own = [i for i in now.items if i.kind == "fit" and i.block == fit.block]
                taken_back = fit.activity == ACTIVITY and fit.answer == "denied" and own and all(i.rejected_by for i in own)
                assert not taken_back, "V4: not involved, derived from a rejected denial"

    @invariant()
    def v5_one_collection_at_most(self):
        with transaction(self.dsn) as s:
            active = s.scalar(text("SELECT count(*) FROM jobs WHERE status IN ('queued', 'running')"))
        assert active == self.running, "V5: more than one collection of the company"

    @invariant()
    def v6_a_replaced_collection_stays_readable(self):
        listed = history.collections(self.dsn, self.company, YEAR)
        assert [c.version for c in listed if not c.current] == sorted(self.replaced, reverse=True), "V6: a replaced collection is not listed"
        for version, collection in self.replaced.items():
            kept = history.one_collection(self.dsn, self.company, YEAR, version).model_dump(exclude={"version", "current"})
            assert kept == collection, "V6: a replaced collection changed"


def test_involvement(pg, monkeypatch):
    monkeypatch.setenv("ARP_JOBS_IN_PROCESS", "false")
    get_settings.cache_clear()
    run_state_machine_as_test(lambda: InvolvementMachine(pg, monkeypatch), settings=settings.get_profile("state-models"))
