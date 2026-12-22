"""`accepted_field`: what a person accepted of an extracted value (the helper the run walkthrough and the project grid use)."""

from arp.argus.ledger import accepted_field
from arp.schemas.review import results_field_key

RECORD = {"company_id": "c", "issuer_key": "k", "run_id": "r"}


def _field(**more):
    return {"field_id": "f", "field_name": "F", "value": 1234, "unit": "t", "period_end": "2024-12-31", "route": "review",
            "canonical_value": 1234.0, "canonical_unit": "t", **more}


def _accepted(f, decision, **edit):
    return accepted_field(RECORD, f, {results_field_key(RECORD, f): {"decision": decision, **edit}}, set(), set())


def test_a_correction_as_the_review_form_sends_it_becomes_a_number_with_its_unit_and_period():
    got = _accepted(_field(), "correct", corrected_value={"value": "1100", "unit": "kt", "period_end": "2023-12-31"})
    assert got["value"] == 1100 and isinstance(got["value"], int)
    assert (got["unit"], got["period_end"], got["canonical_value"], got["canonical_unit"]) == ("kt", "2023-12-31", None, None)
    assert _accepted(_field(), "edit", edited_value={"value": "12.5"})["value"] == 12.5


def test_a_value_nobody_accepted_is_none_and_an_approved_one_is_as_extracted():
    f = _field()
    assert _accepted(f, "reject") is None
    assert accepted_field(RECORD, f, {}, set(), set()) is None
    assert _accepted(f, "approve") == f
