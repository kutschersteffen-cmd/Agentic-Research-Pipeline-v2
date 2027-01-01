"""Spec nine-fact-schemas, slice 4: the schemas AI and Proxy statement ask for printed facts only."""

import hashlib
import json
from collections import Counter

import pytest

from arp.domains.stewardiq.vote_facts import voting_schema
from arp.normalise.value import typed_value
from arp.presets import fact_vocabulary
from arp.presets.registry import PRESETS
from arp.schemas.common import DocType
from arp.schemas.datapoints import PeriodValue
from arp.schemas.object_types import ObjectType
from tests.test_object_types import _document, _fact, _Models, _object, _page, _run

AI, PROXY = PRESETS["sch_ai"](), PRESETS["sch_proxy"]()
VOTING_ON_MAIN = "e06064bfcd4eb1487b0d1df949d41261cfcbc58686fe583d2eda2adac7a50ab0"  # voting_schema() on 909ff863
LEFT_OUT = ["non_audit_to_audit_fee_ratio", "women_on_board_pct", "ceo_pay_peer_percentile", "auditor_tenure_years", "min_vesting_years", "severance_multiple", "single_trigger", "targets_disclosed", "undisclosed_discretion", "dissent_addressed", "majority_proposal_ignored", "supermajority_required", "key_committees_exist", "incentive_caps_in_place", "individual_pay_disclosed", "bonus_exceeds_long_term", "ownership_guideline_in_place", "nonexec_supplement_share_pct", "auditor_retention_explained", "audit_fees_itemised", "auditor_change_unexplained", "lead_partner_disclosed"]


def _features(file_name: str) -> list[dict]:
    data = json.loads((fact_vocabulary._DATA / file_name).read_text(encoding="utf-8"))
    return [*data["fields"], *(f for t in data["object_types"] for f in t["features"])]


NEW = [*_features("facts_ai.json"), *_features("facts_proxy.json")]


def _per_list(schema) -> dict:
    return dict(Counter(f.object_type for f in schema.fields))


def test_the_ai_schema_has_four_lists():  # AC-12
    assert (AI.name, len(AI.fields)) == ("AI", 14)
    assert _per_list(AI) == {None: 4, "ai_application": 1, "ai_supplier": 1, "ai_risk": 4, "ai_measure": 4}


def test_the_proxy_schema_has_one_list_of_directors():  # AC-17
    ids = {f.field_id for f in PROXY.fields}
    assert (PROXY.name, len(ids)) == ("Proxy statement", 97)
    assert _per_list(PROXY) == {None: 86, "director": 11}
    assert len(LEFT_OUT) == 22 and not ids & set(LEFT_OUT) and not [i for i in ids if i.startswith("director_")]


def test_the_lists_have_no_year_of_their_own_and_are_searched_in_three_languages():
    types: list[ObjectType] = [*AI.object_types, *PROXY.object_types]
    assert all(not t.dated and 4 <= len(t.search_queries) <= 8 for t in types)
    assert [t.type_id for t in types if t.doc_types] == ["director"] and PROXY.object_types[0].doc_types == [DocType.PROXY_DEF14A]


def test_the_reading_of_the_proxy_desk_is_unchanged():  # AC-18
    dump = json.dumps([f.model_dump(mode="json") for f in voting_schema().fields], sort_keys=True)
    assert hashlib.sha256(dump.encode()).hexdigest() == VOTING_ON_MAIN


def test_the_shared_fields_are_those_of_the_proxy_desk():  # AC-35
    today = {f.field_id: f for f in voting_schema().fields}
    shared = [f for f in PROXY.fields if f.field_id in today]
    assert len(shared) == 50 and [f.field_id for f in shared if f != today[f.field_id]] == []


def test_each_new_field_has_its_own_search_words_in_three_languages():  # AC-37
    assert [f["id"] for f in NEW if list(f["keywords"]) != ["en", "de", "fr"] or not all(f["keywords"].values())] == []
    words = [json.dumps(f["keywords"]) for f in NEW]
    assert len(set(words)) == len(words) == 14 + 36 + 11


def test_the_new_texts_ask_for_no_calculation():  # AC-30
    texts = {f["id"]: f"{f['name']} {f['definition']}".lower() for f in NEW}
    assert [i for i, text in texts.items() if any(w in text for w in ("calculate", "estimate", "nace", "green_categories"))] == []


def test_every_sentence_of_what_not_to_use_stays_there():
    chair = next(f for f in PROXY.fields if f.field_id == "pxd_board_chair")
    assert chair.extraction_instructions == "The person chairs the board."
    assert chair.does_not_count.startswith("A committee chair. The lead director.")


@pytest.mark.usefixtures("pg", "reads_passages")
async def test_twelve_persons_are_twelve_objects():  # AC-19
    persons = {f"{first} {last}": 2000 + n for n, (first, last) in enumerate(
        (a, b) for a in ("Ana", "Ben", "Cleo", "Dan") for b in ("Archer", "Baker", "Cooper"))}
    lines = [f"{name} has been a director since {year}" for name, year in persons.items()]
    document = _document([_page("Nominees for election as directors", *lines[:6]), _page(*lines[6:])]).model_copy(update={"doc_type": DocType.PROXY_DEF14A})
    answer = [_object(_fact(year, f"{name} has been a director since {year}", "pxd_since", None, None, 1 + n // 6), name=name)
              for n, (name, year) in enumerate(persons.items())]
    only = PROXY.model_copy(update={"fields": [f for f in PROXY.fields if f.object_type]})
    rows = [r for r in await _run(_Models(lambda *_: answer), only, document) if r.value is not None]
    assert {r.object_name: r.value for r in rows} == persons
    assert len({r.basis for r in rows}) == 12 and all(r.basis.startswith("object:director:") for r in rows)


_AS_PRINTED = {"1": "women", "x": "times", "%": "%", "years": "years", "year": None}


def test_a_printed_number_of_every_new_field_reads():
    """A unit the number reader does not know ("count", "multiple") would fail the check of every value."""
    new = [f for s in (AI, PROXY) for f in s.fields if f.unit and f.field_id.startswith(("ai", "px"))]
    assert {f.field_id for f in new} >= {"px_women_count", "pxd_mandates", "px_severance_control"}
    for f in new:
        value = PeriodValue(value=3, raw_value_text="3", unit_text=_AS_PRINTED[f.unit], period_text="2025")
        assert typed_value(f, value, fiscal_year_end=None, decimal="point").canonical_value == 3, f.field_id


def test_a_single_field_tells_the_model_what_it_asks_for():
    """The checked reading shows a single field's instructions only, so the definition must stand there."""
    for f in (f for s in (AI, PROXY) for f in s.fields if not f.object_type and f.field_id.startswith(("ai_", "px_"))):
        assert f.description in f.model_instructions and "Do not use:" not in f.model_instructions, f.field_id
