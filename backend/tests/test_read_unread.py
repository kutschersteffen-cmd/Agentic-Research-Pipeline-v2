"""The check for completeness: a figure printed with the unit of a feature that nobody read is found without a model and asked."""

import re

import pytest

from arp.extraction.page_layout import read_layout
from arp.extraction.read_unread import FigureReply, ReadUnread
from arp.extraction.unread_figures import figures_with_units
from arp.normalise.units import dimensions_in
from arp.platform.llm.base import LLMUsage
from tests.test_object_types import _document, _object, _page, _reasons, _run, _schema, _spec
from tests.test_page_layout import (  # noqa: F401 -- the fixture that prints a table into a PDF
    FIRST,
    LABEL,
    SECOND,
    _table,
    report,
)
from tests.test_read_again import _fact

AVOIDED = _spec("fc_avoided_t", unit="tCO2e")
QUOTE = "Wind power 1,250 48,000"
PAGES = [_page("Scope 1 emissions", QUOTE, "Solar 310 9,500", "Solar in Spain 90 2,700")]


@pytest.mark.parametrize(("text", "dimensions"), [
    ("Avoided tCO2e", {"emissions"}), ("GHG savings (kt of CO₂)", {"emissions"}), ("t CO2/year", {"emissions"}), ("MWh per year", {"energy"}),
    ("gCO2/kWh", set()), ("kWh/m2", set()), ("Allocated EUR m", set()), ("Share in %", set()), ("tonnes", {"mass"}), ("Two years", set())])
def test_a_text_names_the_units_of_physical_figures_only(text, dimensions):
    assert dimensions_in(text) == dimensions


def _found(path) -> list[tuple]:
    return [(f.text, f.label) for f in figures_with_units(read_layout(path, 1))]


def test_a_table_gives_the_figures_of_the_columns_with_a_physical_unit(report):  # noqa: F811
    assert _found(report(*_table())) == [("48,000", "Wind power"), ("9,500", "Solar"), ("2,700", "Solar in Spain")]


def test_the_unit_can_stand_in_the_name_of_the_row_or_behind_the_number(report):  # noqa: F811
    path = report((LABEL, 100, "Avoided emissions (t CO2)"), (FIRST, 100, "1 064 513"), (LABEL, 140, "The wind parks have a capacity of 84 MW since 2024."))
    assert [text for text, _ in _found(path)] == ["1 064 513", "84"]


def test_a_number_in_running_text_takes_no_unit_from_the_lines_above(report):  # noqa: F811
    assert _found(report((LABEL, 100, "All savings are given in tCO2e."), (LABEL, 112, "We financed 38 projects in this year."))) == []


class _Readers:
    """Two readers with a first reading each; `figures(reader)` -> printed figure -> its reply."""

    def __init__(self, first, second, figures):
        self.readings, self.figures, self.asked = {"ObjectReading": first, "ObjectSecondReading": second}, figures, []

    async def complete_structured(self, *, output_model, prompt, **_):
        name = output_model.__name__
        if name in self.readings:
            return output_model(objects=self.readings[name]), LLMUsage(model=name)
        if not issubclass(output_model, ReadUnread):
            return output_model(), LLMUsage(model=name)
        printed = re.findall(r"^\d+\. Page 1 prints (\S+)", prompt, re.M)
        self.asked.append((name, printed))
        given = self.figures(name)
        return output_model(replies=[given[p].model_copy(update={"figure": i}) for i, p in enumerate(printed, 1) if p in given]), LLMUsage(model=name)


def _wind():
    return _object(_fact(48000, QUOTE, "fc_avoided_t", "tCO2e", 2025, 1), name="Wind power")


SOLAR = FigureReply(figure=1, feature="fc_avoided_t", object_name="Solar", value=9500, unit="tCO2e", year=2025, quote="Solar 310 9,500")
PART = FigureReply(figure=1, otherwise="a part of the solar figure")


@pytest.fixture
def document(report):  # noqa: F811
    return _document(PAGES).model_copy(update={"local_path": report(*_table())})


async def _rows(llm, document, traces=None):
    return {r.object_name: r for r in await _run(llm, _schema(AVOIDED), document, traces=traces)}


pg = pytest.mark.usefixtures("pg")


@pg
async def test_a_figure_both_readers_recognise_becomes_a_value_both_have(document):
    llm = _Readers([_wind()], [_wind()], lambda reader: {"9,500": SOLAR, "2,700": PART})
    rows = await _rows(llm, document)
    assert llm.asked == [("ReadUnread", ["9,500", "2,700"]), ("SecondReadUnread", ["9,500", "2,700"])]
    assert set(rows) == {"Wind power", "Solar"} and rows["Solar"].value == 9500 and "Both readings" in rows["Solar"].verifier_notes


@pg
async def test_a_figure_only_one_reader_recognises_waits_for_a_person(document):
    rows = await _rows(_Readers([_wind()], [_wind()], lambda reader: {"9,500": SOLAR} if reader == "ReadUnread" else {}), document)
    assert "unverified_list_item" in _reasons(rows["Solar"])


@pg
async def test_what_stays_unread_is_written_down_with_what_the_readers_say(document):
    traces: dict = {}
    await _rows(_Readers([_wind()], [_wind()], lambda reader: {"2,700": PART} if reader == "ReadUnread" else {}), document, traces)
    unread = traces["fields"]["fc_avoided_t"]["unread"]
    assert [(u["page"], u["figure"], u["said"]) for u in unread] == [(1, "9,500", [None, None]), (1, "2,700", ["a part of the solar figure", None])]


@pg
async def test_nothing_is_asked_when_every_figure_was_read(document):
    every = [_wind(), _object(_fact(9500, "Solar 310 9,500", "fc_avoided_t", "tCO2e", 2025, 1), name="Solar"),
             _object(_fact(2700, "Solar in Spain 90 2,700", "fc_avoided_t", "tCO2e", 2025, 1), name="Solar in Spain")]
    llm = _Readers(every, every, lambda reader: {})
    await _rows(llm, document)
    assert llm.asked == []
