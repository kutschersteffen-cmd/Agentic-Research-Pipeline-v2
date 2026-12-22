"""The six vote facts of `sch_transition_numbers` reach the voting rules (spec sector-schemas slice 4, follow-up): the catalogue
names their field ids, a project's copy of a field is read too, and the yes/no facts carry a period so they are published."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from arp.db.fields import SchemaRegistry
from arp.db.origin_facts import copies_of
from arp.db.runs import RunStore
from arp.domains.stewardiq import vote_context
from arp.extraction.computed import computed_rows
from arp.presets.transition_numbers import VOTE_FACT_FIELD_IDS, build_transition_numbers_schema
from arp.publish.candidates import run_candidates
from arp.schemas.common import RunManifest
from arp.schemas.datapoints import DataPointSchema, ExtractedField, FieldDataType, FieldDefinition, ValueState
from arp.stewardship import voting

COMPANY = "d1d1d1d1-0000-4000-8000-000000000001"


def test_the_catalogue_names_the_field_ids_of_the_schema():
    assert {k: voting.CATALOGUE[k]["published_field_ids"] for k in VOTE_FACT_FIELD_IDS} == {k: [v] for k, v in VOTE_FACT_FIELD_IDS.items()}


def test_every_vote_fact_field_is_a_field_of_a_numbers_schema():
    from arp.presets.nature_numbers import build_nature_numbers_schema
    ids = {f.field_id for s in (build_transition_numbers_schema(), build_nature_numbers_schema()) for f in s.fields}
    assert set(VOTE_FACT_FIELD_IDS.values()) <= ids


@pytest.mark.usefixtures("pg")
def test_a_project_copy_is_found_and_its_fact_is_read(monkeypatch, pg):
    field = {"description": "d", "data_type": FieldDataType.BOOLEAN, "extraction_instructions": "i"}
    SchemaRegistry().save(DataPointSchema(schema_id="esg__copy", name="copy", fields=[
        FieldDefinition(field_id="esg__tn_netzero_target", name="n", source_field_id="tn_netzero_target", **field)]))
    assert copies_of(["tn_netzero_target", "tn_interim_target"]) == {"esg__tn_netzero_target": "tn_netzero_target"}

    asked: list[str] = []

    def stand_in(store, as_of, *, issuer_key=None, field_id=None):
        asked.append(field_id)
        return [SimpleNamespace(value=True, period_end="2025-12-31", valid_from="2026-01-10")] if field_id == "esg__tn_netzero_target" else []

    monkeypatch.setattr(vote_context, "facts_as_of", stand_in)
    monkeypatch.setattr(vote_context, "get_settings", lambda: SimpleNamespace(postgres_dsn=pg))
    assert vote_context.esg(COMPANY, date(2026, 6, 1)) == {"net_zero_target": True}
    assert "tn_netzero_target" in asked and "esg__tn_netzero_target" in asked


def _row(field_id: str, value, period: str | None) -> ExtractedField:
    state = ValueState.FOUND if value is not None else ValueState.NOT_FOUND
    return ExtractedField(field_id=field_id, field_name=field_id, value=value, confidence=0.9, grounded=value is not None,
                          value_state=state, period_end=period)


def test_yes_and_no_facts_take_the_period_of_the_report():
    spec = next(f for f in build_transition_numbers_schema().fields if f.field_id == "tn_scope3_disclosed")
    inputs = spec.computed_from.inputs
    year = _row("other", 5.0, "2025-12-31")
    yes = computed_rows(spec, [year, _row(inputs[0], 12.0, "2025-12-31")], "2025-12-31")
    no = computed_rows(spec, [year, _row(inputs[0], None, None)], "2025-12-31")
    assert [(r.value, r.period_end) for r in (*yes, *no)] == [(True, "2025-12-31"), (False, "2025-12-31")]
    assert [r.period_end for r in computed_rows(spec, [_row(inputs[0], 12.0, None)])] == [None]  # no report period, no period
    assert [r.period_end for r in computed_rows(spec, [_row(inputs[0], 12.0, "2025-12-31")])] == ["2025-12-31"]  # else the input's


def test_a_target_year_in_the_rows_does_not_date_the_yes_and_no_facts():
    spec = next(f for f in build_transition_numbers_schema().fields if f.field_id == "tn_scope3_disclosed")
    rows = [_row("tn_netzero_year", 2050, "2050-12-31"), _row(spec.computed_from.inputs[0], 12.0, "2025-12-31")]
    assert [(r.value, r.period_end) for r in computed_rows(spec, rows, "2025-12-31")] == [(True, "2025-12-31")]


def test_a_yes_fact_with_a_period_is_published(tmp_path, pg):
    spec = next(f for f in build_transition_numbers_schema().fields if f.field_id == "tn_scope3_disclosed")
    (row,) = computed_rows(spec, [_row(spec.computed_from.inputs[0], 12.0, "2025-12-31")], "2025-12-31")
    rs = RunStore(pg, tmp_path / "runs")
    rs.save_manifest(RunManifest(run_id="r1", run_type="extraction", created_at="2026-01-01T00:00:00+00:00"))
    stored = row.model_dump(mode="json") | {"route": "auto_accept"}
    rs.append_result("r1", {"company_id": "c1", "issuer_key": "ISS", "issuer_scheme": "LEI", "fields": [stored]})
    cands, skips = run_candidates(rs, "r1")
    assert [(c.field_id, c.value, c.period_end) for c in cands] == [("tn_scope3_disclosed", True, "2025-12-31")]
    assert not [s for s in skips if s.reason == "no_period"]


@pytest.mark.usefixtures("pg")
def test_for_one_period_the_newest_fact_counts_whether_original_or_copy(monkeypatch, pg):
    field = {"description": "d", "data_type": FieldDataType.BOOLEAN, "extraction_instructions": "i"}
    SchemaRegistry().save(DataPointSchema(schema_id="esg__copy2", name="copy", fields=[
        FieldDefinition(field_id="esg__tn_scope3_disclosed", name="n", source_field_id="tn_scope3_disclosed", **field)]))
    facts = {"esg__tn_scope3_disclosed": SimpleNamespace(value=True, period_end="2025-12-31", valid_from="2026-01-10"),
             "tn_scope3_disclosed": SimpleNamespace(value=False, period_end="2025-12-31", valid_from="2027-03-01")}
    monkeypatch.setattr(vote_context, "facts_as_of", lambda store, as_of, *, issuer_key=None, field_id=None: [facts[field_id]] if field_id in facts else [])
    monkeypatch.setattr(vote_context, "get_settings", lambda: SimpleNamespace(postgres_dsn=pg))
    assert vote_context.esg(COMPANY, date(2027, 6, 1)) == {"scope3_disclosed": False}
    facts["esg__tn_scope3_disclosed"].valid_from = "2027-05-01"
    assert vote_context.esg(COMPANY, date(2027, 6, 1)) == {"scope3_disclosed": True}
