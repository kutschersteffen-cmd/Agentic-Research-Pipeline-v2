"""A run on the green schema keeps revenue and CapEx of one activity apart (spec nine-fact-schemas, AC-39)."""

from __future__ import annotations

from arp.extraction import checked_group, pipeline
from arp.presets.green import build_green_schema
from arp.schemas.datapoints import FieldStatus
from tests.test_object_types import _document, _fact, _object, _page, _run, _script

REVENUE, CAPEX = "Wind turbines had revenue of EUR 10 million", "EUR 5 million was invested in wind turbines"
REPORT = _document([_page("Contents"), _page("Green products", REVENUE, CAPEX)])


def _activity(measure: str, amount: int, quote: str):
    return _object(_fact(measure, quote, "ga_measure", None), _fact(amount, quote, "ga_amount", "EUR million"), name=f"Wind turbines ({measure})")


async def test_revenue_and_capex_of_one_activity_are_two_objects(pg, fake_llm, monkeypatch):
    async def no_group(*args, **kw):
        return {}

    async def nothing(*args, **kw):
        return [], False, []

    monkeypatch.setattr(checked_group, "read_group", no_group)
    monkeypatch.setattr(pipeline, "extract_one_field", nothing)
    schema = build_green_schema()
    schema = schema.model_copy(update={"fields": [f.model_copy(update={"status": FieldStatus.RELEASED}) for f in schema.fields]})
    rows = await _run(fake_llm(_script([_activity("revenue", 10, REVENUE), _activity("capex", 5, CAPEX)])), schema, REPORT)
    assert {(r.object_name, r.field_id, r.value, r.period_end) for r in rows if r.value is not None} == {
        ("Wind turbines (revenue)", "ga_measure", "revenue", "2025-12-31"), ("Wind turbines (revenue)", "ga_amount", 10, "2025-12-31"),
        ("Wind turbines (capex)", "ga_measure", "capex", "2025-12-31"), ("Wind turbines (capex)", "ga_amount", 5, "2025-12-31")}
    assert not any("conflict" in r.review_reasons for r in rows)
