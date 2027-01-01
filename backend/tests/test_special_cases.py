"""The step that names a value's special case (`arp.extraction.special_cases`): each kind with the case its rule settles and the
one that waits for a person. All reports, names and numbers are made up."""

from __future__ import annotations

from dataclasses import replace

import pytest

from arp.extraction.object_reading import FactDraft
from arp.extraction.object_rows import Fact, Row
from arp.extraction.page_layout import Cell
from arp.extraction.special_cases import KINDS, UNKNOWN, special_cases
from arp.normalise.value import typed_value
from arp.schemas.common import Citation, DocType
from arp.schemas.datapoints import FieldDefinition, PeriodValue


def _field(field_id: str, name: str, unit="EUR", data_type="currency_amount", keywords=()) -> FieldDefinition:
    return FieldDefinition(field_id=field_id, name=name, description="d", data_type=data_type, unit=unit, extraction_instructions="i",
                           seed_keywords=list(keywords), object_type="bond")


ALLOCATED, NET = _field("allocated", "Allocated amount"), _field("net", "Net proceeds", keywords=["net proceeds"])
SAVED = _field("saved", "Energy savings", "MWh", "number")
FIELDS = [ALLOCATED, NET, SAVED]


def _fact(value=1234.0, field=ALLOCATED, unit="EUR", year=2025, page=7, raw=None, **answers) -> Fact:
    printed = PeriodValue(value=value, raw_value_text=raw, unit_text=unit, period_text=str(year))
    return Fact(field=field, object_name="Bond A", slug="bond-a", answers=answers, typed=typed_value(field, printed, fiscal_year_end=None),
                printed=printed, citation=Citation(doc_id="d", doc_type=DocType.SUSTAINABILITY_REPORT, quote="q", page=page, grounded=True),
                grounded=True, year_missing=False, draft=FactDraft(field_id=field.field_id, value=value, unit=unit, quote="q", year=year))


def _row(fact: Fact | None = None, *others: Fact, **seen) -> Row:
    return Row(fact or _fact(), "", "extractor", confirmed=not others, others=[(o, "verifier") for o in others], **seen)


def _cell(text: str, heading="") -> dict:
    return {"cells": [Cell(text, heading)]}


# kind -> the rows its rule settles, the rows that wait for a person
CASES: dict[str, tuple[list[Row], list[Row]]] = {
    "numbers_in_one_cell": (
        [_row(**_cell("2025 : 1,234 EUR")), _row(**_cell("1,100 / 1,234", "2024 / 2025")), _row(**_cell("€1,234m, 72%"))],
        [_row(**_cell("2024: EUR 1,234")), _row(**_cell("1,234 / 1,100", "2024 / 2025")), replace(_row(**_cell("€1,234m, 72%")), confirmed=False)]),
    "same_row_in_two_tables": ([_row(replace(_fact(), also_on_page=3))], [_row(_fact(), _fact(1100.0, page=3))]),
    "other_metric": ([], [_row(heading="Net proceeds (EUR)"), _row(beside="Net proceeds of the bond"), _row(line="Bond A net proceeds 1,234 1,100")]),
    "whole_project": ([_row(_fact(share="whole_project"))], [_row(_fact(share="financed"), contradicted={"share": "Footnote 1 says otherwise."})]),
    "whole_pool": ([_row(_fact(level="portfolio"))], []),
    "several_years": ([_row(_fact(span="total"))], [_row(_fact(span="year"), contradicted={"span": "Footnote 1 says otherwise."})]),
    "expected_or_measured": ([], [_row(_fact(timing="measured"), contradicted={"timing": "Footnote 1 says otherwise."})]),
    "total_and_parts": ([_row(_fact(), _fact(1000.0), _fact(234.0))], []),
    "table_does_not_add_up": ([], [_row(fits_as=1243.0)]),
    "unit": ([_row(_fact(unit="PLN million")), _row(_fact(field=SAVED, unit="GWh"))], [_row(_fact(unit="kr")), _row(_fact(field=SAVED, unit="boxes"))]),
    "number_spelling": ([], [_row(_fact(1234.0, raw="1,234"))]),
    UNKNOWN: ([], [_row(_fact(), _fact(1100.0))]),
}


def test_every_kind_of_the_list_has_a_test():
    assert CASES.keys() == KINDS.keys() and all(settled or waiting for settled, waiting in CASES.values())


@pytest.mark.parametrize(("kind", "row"), [(kind, row) for kind, (settled, _) in CASES.items() for row in settled])
def test_a_rule_settles_the_case_and_the_value_keeps_its_kind(kind, row):
    assert [(c.kind, c.needs_person) for c in special_cases(row, FIELDS)] == [(kind, False)]


@pytest.mark.parametrize(("kind", "row"), [(kind, row) for kind, (_, waiting) in CASES.items() for row in waiting])
def test_what_the_page_does_not_settle_waits_for_a_person(kind, row):
    assert [(c.kind, c.needs_person) for c in special_cases(row, FIELDS)] == [(kind, True)]


@pytest.mark.parametrize("row", [
    _row(), _row(**_cell("1 234")), _row(**_cell("1,234 EUR per year(2)")), _row(**_cell("1,234 (Stage 1)")), _row(**_cell("1,234", "2024 / 2025")),
    _row(heading="Allocated amount of net proceeds"), _row(heading="2025"), _row(heading="Net proceeds", label="Allocated amount")])
def test_a_plain_number_is_no_special_case(row):
    assert special_cases(row, FIELDS) == []


def test_two_values_whose_difference_a_kind_explains_are_not_unknown():
    row = _row(_fact(), _fact(1100.0), heading="Net proceeds")
    assert [c.kind for c in special_cases(row, FIELDS)] == ["other_metric"]


def test_words_and_yes_or_no_have_no_special_case():
    text = _field("use", "Use", None, "string")
    assert special_cases(_row(_fact("2024: 1 / 2", text), **_cell("2024: 1 / 2")), FIELDS) == []


def test_of_a_paragraph_only_the_sentence_with_the_number_is_its_label():
    rest = "The bank reports on the use of its bonds once a year. " * 4
    rows = [_row(line=f"{rest}The net proceeds were 1,234 and 1,100."), _row(line=f"The net proceeds were used. {rest}It spent 1,234 and 1,100.")]
    assert [[c.kind for c in special_cases(r, FIELDS) if c.kind == "other_metric"] for r in rows] == [["other_metric"], []]
