"""`arp involvement seed-demo`: one fictional company whose evidence shows four different verdicts. No model call."""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import UUID

from arp.db import models as m
from arp.db.companies import resolve
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.observation_types import CitationIn, ObservationIn
from arp.db.observations import record
from arp.db.session import transaction
from arp.domains.argus.involvement.collect import NAMESPACE
from arp.domains.argus.involvement.facts import Published, published
from arp.domains.argus.involvement.items import all_items
from arp.domains.argus.involvement.model import Block, Evidence, Fit, SearchPassage, SearchRecord, TextSource
from arp.domains.argus.involvement.review import CONFIRMED
from arp.domains.argus.involvement.rules import Activity, VerdictRules, newest_rules, save_rules, standard_rules
from arp.schemas.company_profile_fields import DESCRIPTION
from arp.schemas.segment_fields import ACT_HIGH, ACT_LOW, EXTERNAL, GROUP, NACE_SHARE, OTHER
from arp.storage.document_store import DocumentContentStore

KEY, NAME, YEAR, REPORT = "involvement-demo", "Involvement Demo Motors", 2025, "involvement_demo_ar_2025"
_CARS = "The Cars segment develops, builds and sells passenger cars."
_PARTS = "The Parts segment makes and sells spare parts for passenger cars."
_PROFILE = "Involvement Demo Motors builds passenger cars and sells spare parts for them."
_COAL = "The sale of coal from a former mine brought revenue of EUR 7 million."
_NUCLEAR = "We do not operate nuclear power plants and sell nothing to them."
_TOBACCO = "The tobacco kiosk at the main plant is described in the annex."
_TEXT = "\n\n".join(["# Annual report 2025", _PROFILE, "## Segment information", _CARS, _PARTS, _COAL, "## Other information", _NUCLEAR, _TOBACCO])


def _company() -> UUID:
    with transaction() as s:
        found = resolve(s, [(m.IdScheme.INTERNAL, KEY), (m.IdScheme.UNIVERSE, KEY)], name=NAME, allow_create=True).company_id
        assert found is not None
        return found


def _report(store: DocumentContentStore) -> None:
    store.store(REPORT, key_kind="file_bytes", parser_version="demo", source_suffix=".md", byte_size=len(_TEXT), text=_TEXT, page_breaks=[])
    store.register_document(doc_id=REPORT, company_id=KEY, doc_type="annual_report", content_key=REPORT, title="Annual report 2025",
                            local_path=None, source_url=None)


def _facts(company_id: UUID) -> Published:
    """The published figures of 2025, in EUR million; written once."""
    if found := published(company_id):
        return found

    def fact(field_id: str, basis: str, value: float | str, quote: str, unit: str | None = "EUR million") -> ObservationIn:
        amount = value if isinstance(value, int | float) else None
        return ObservationIn(
            company_id=company_id, field_id=field_id, field_version=1, source_kind=m.SourceKind.EXTRACTION, period_end=date(YEAR, 12, 31),
            basis=basis, value=value, unit=unit, canonical_value=amount and (amount * 1e6 if unit else amount),
            canonical_unit=unit and "EUR", value_state=m.ValueState.FOUND, route=m.Route.AUTO_ACCEPT, method="demo",
            citations=[CitationIn(doc_id=REPORT, page=1, quote=quote)])

    with transaction() as s:
        record(s, [
            fact(GROUP, "", 1000, _CARS), fact(OTHER, "", 4, _PARTS),
            fact(EXTERNAL, "segment:Cars", 696, _CARS), fact(EXTERNAL, "segment:Parts", 300, _PARTS),
            fact(NACE_SHARE, "segment:Cars nace:29.10", 100, _CARS, None), fact(NACE_SHARE, "segment:Parts nace:29.32", 100, _PARTS, None),
            fact(ACT_LOW, "activity:thermal_coal_mining", 7, _COAL), fact(ACT_HIGH, "activity:thermal_coal_mining", 7, _COAL),
            fact(DESCRIPTION, "", _PROFILE, _PROFILE, None)])
    found = published(company_id)
    assert found is not None
    return found


def _search(activity: Activity) -> SearchRecord:
    passages = {
        "nuclear_power": [SearchPassage(chunk_id=f"{REPORT}_1", text=_NUCLEAR, source=TextSource(doc_id=REPORT, doc_year=YEAR, page=1), sort="denied", quote=_NUCLEAR)],
        "thermal_coal_trade": [SearchPassage(chunk_id=f"{REPORT}_0", text=_COAL, source=TextSource(doc_id=REPORT, doc_year=YEAR, page=1), sort="mention", quote=_COAL)],
        "tobacco": [SearchPassage(chunk_id=f"{REPORT}_2", text=_TOBACCO, source=TextSource(doc_id=REPORT, doc_year=YEAR, page=1))]}
    return SearchRecord(activity=activity.id, words=activity.search_words, documents=1, passages=passages.get(activity.id, []), search_complete=True)


def _evidence(company_id: UUID, facts: Published, activities: list[Activity]) -> Evidence:
    source = TextSource(doc_id=REPORT, doc_year=YEAR, page=1)
    texts = {"Cars": _CARS, "Parts": _PARTS}
    blocks = [Block(id=f"segment-{n}", kind="segment", segment=s.name, text=texts[s.name], source=source, nace=s.nace, amount=s.amount)
              for n, s in enumerate(facts.segments, 1)]
    blocks.append(Block(id="profile", kind="profile", text=facts.profile, source=facts.profile_source, nace=[c for s in facts.segments for c in s.nace]))
    evidence = Evidence(
        company_id=str(company_id), year=YEAR, collected_at=datetime.now(UTC).isoformat(), group_revenue=facts.group,
        consolidation=facts.consolidation, blocks=blocks, items=[], searches=[_search(a) for a in activities],
        fits=[Fit(block=b.id, activity=a.id, answer="unlikely", entailment=0.02) for b in blocks for a in activities],
        activity_hashes={a.id: a.content_hash for a in activities})
    evidence.items = all_items(evidence, facts.revenue, activities)
    found = next(s for s in evidence.searches if s.activity == "thermal_coal")  # after the items: the published revenue already is the item of this sentence
    found.passages.append(SearchPassage(chunk_id=f"{REPORT}_0", text=_COAL, source=source, sort="sells", quote=_COAL))
    return evidence


def seed_demo(dsn: str, store: DocumentContentStore) -> UUID:
    """Stores the company, or puts its evidence, its confirmations and the rules back to the start."""
    company_id = _company()
    _report(store)
    standard, newest = standard_rules(), newest_rules(dsn)
    if VerdictRules(**newest.model_dump(include=set(VerdictRules.model_fields))) != standard:
        save_rules(dsn, newest.version, standard, "arp involvement seed-demo")
    evidence = _evidence(company_id, _facts(company_id), standard.activities)
    JsonDocumentRepo(dsn, NAMESPACE).put(f"{company_id}:{YEAR}", evidence.model_dump(mode="json"))
    confirmed = JsonDocumentRepo(dsn, CONFIRMED)
    for key in confirmed.list_keys():
        if key.startswith(f"{company_id}:"):
            confirmed.delete(key)
    return company_id
