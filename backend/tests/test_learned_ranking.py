"""The learned ranking of a number field's passages (spec learned-ranking)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from time import sleep

import pytest

from arp.argus.profiles import app_settings
from arp.config import Settings
from arp.extraction.field_graph import field_evidence
from arp.retrieval import evidence, learned_ranking, rerank
from arp.retrieval.index import index_documents
from arp.retrieval.learned_ranking import Hit, NumberField, scores
from arp.schemas.common import DocType, PeriodPlan, SourceDocument
from arp.schemas.datapoints import FieldDataType, FieldDefinition


def filler(first: int, count: int) -> str:
    return "".join(f"Paragraph {i} describes the business without figures.\n" for i in range(first, first + count))


TABLE = ("Consolidated Statements of Income\n(in millions) | 2025 | 2024\nNet sales | 7,254 | 6,910\n"
         "Cost of sales | 4,100 | 3,950\nOperating income | 1,020 | 955\n")
REPORT = filler(0, 60) + "Our net sales grew because of higher volumes in fiscal 2025.\n" + filler(60, 80) + TABLE + filler(140, 110)


def report(text: str = REPORT, doc_id: str = "d1", period_end: str | None = "2025-12-31") -> SourceDocument:
    return SourceDocument(doc_id=doc_id, company_id="c1", doc_type=DocType.ANNUAL_REPORT, title=doc_id, full_text=text,
                          content_key=f"key_{doc_id}", parser_version="pv1", period_plan=PeriodPlan(current=period_end))


def revenue(*documents: SourceDocument) -> NumberField:
    return NumberField("Revenue", "Total revenue of the group for the fiscal year.", ["net sales", "total revenues"],
                       {d.doc_id: d for d in documents})


def example_hits() -> list[Hit]:
    return [Hit("d1", REPORT.index("Our net sales") + 30, 60, 9.0, 0.62),
            Hit("d1", REPORT.index("Consolidated Statements") + 70, 140, 8.1, 0.55),
            Hit("d1", REPORT.index("Paragraph 230 ") + 25, 50, 1.2, 0.30)]


def test_the_scores_are_those_the_weights_were_learned_with():  # AC-1: worked out with the original code
    assert scores(revenue(report()), example_hits()) == pytest.approx([-2.120098, -0.902091, -4.031148], abs=1e-6)


def test_the_year_comes_from_the_text_when_the_document_has_no_period():
    assert scores(revenue(report(period_end=None)), example_hits())[1] == pytest.approx(-0.902091, abs=1e-6)


def test_a_field_without_keywords_finds_its_row_by_the_description():
    asked = NumberField("", "Net sales of the group in the fiscal year", [], {"d1": report()})
    assert learned_ranking._phrases(asked) == [frozenset({"net", "sales"})]
    assert int(scores(asked, example_hits()).argmax()) == 1  # the table with the row "Net sales"


def test_hits_of_two_documents_are_measured_in_their_own_text():
    other = report("Nothing of interest stands here.\n", "d2")
    with_other = scores(revenue(report(), other), [*example_hits(), Hit("d2", 15, 30, 1.0, 0.1)])
    assert with_other[:3] == pytest.approx(scores(revenue(report()), example_hits())) and len(with_other) == 4


def test_fields_searched_at_the_same_time_read_a_document_once(monkeypatch):
    read = []
    table_rows = learned_ranking._table_rows
    monkeypatch.setattr(learned_ranking, "_table_rows", lambda text: read.append(1) or sleep(0.05) or table_rows(text))
    learned_ranking._read.cache_clear()
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: scores(revenue(report()), example_hits()), range(4)))
    assert len(read) == 1


def test_a_letter_that_grows_in_lower_case_does_not_break_the_measurements():
    text = "İ" * 50 + " net sales 5"
    assert len(scores(revenue(report(text)), [Hit("d1", 60, 20, 1.0, 0.5)])) == 1


@pytest.mark.parametrize("text, rows", [
    ("Net sales | 7,254 | 6,910\n", 1), ("Net sales\n\n$\n7,254\n", 1), ("Net sales | none\n", 0),
    ("Net sales\nand nothing else, 2025\nThe end.\n7,254 more\n", 0), ("2025 | 7,254\n", 0), ("x" * 141 + " | 5\n", 0),
])
def test_what_counts_as_a_table_row(text, rows):
    assert len(learned_ranking._table_rows(text)) == rows


# --- in the search ------------------------------------------------------------------------------------------------------


@pytest.fixture
def settings(pg, tmp_path):
    return Settings(anthropic_api_key="unused", postgres_dsn=pg, document_store_dir=tmp_path / "store")


def field(data_type: FieldDataType) -> FieldDefinition:
    return FieldDefinition(field_id="revenue", name="Revenue", description="Total revenue of the group for the fiscal year.",
                           data_type=data_type, extraction_instructions="x", seed_keywords=["net sales", "total revenues"])


def searched(settings, data_type: FieldDataType, **choice) -> tuple[list[str], dict]:
    explain: dict = {}
    run = settings.model_copy(update=choice)
    found = field_evidence(field(data_type), [report()], run, explain=explain, best_first=True)
    return [c.chunk_id for c in found], explain


def test_a_number_field_is_ordered_by_the_learned_ranking_without_a_model(settings, monkeypatch):  # AC-2
    index_documents([report()], settings, embed=True)
    monkeypatch.setattr(rerank, "rerank", lambda *a, **k: pytest.fail("the learned ranking needs no model"))
    _, explain = searched(settings, FieldDataType.NUMBER, evidence_profile="rerank", rerank_model="learned")
    assert explain["reranked"] and not explain["fallbacks"]
    assert any("rerank" in s for s in explain["scores"].values())


def test_only_the_top_passages_are_reordered(monkeypatch):  # AC-4
    found = [evidence._Match(name, "s", "other", "d1", scores=evidence.Scores(fulltext=1.0)) for name in "abcde"]
    monkeypatch.setattr(learned_ranking, "scores", lambda field, hits: range(len(hits)))
    ordered = evidence._learned_order(revenue(report()), found, found, 3, [])
    assert [m.chunk_id for m in ordered] == ["c", "b", "a", "d", "e"]


def test_a_text_field_keeps_the_order_of_the_search(settings):  # AC-3
    plain, _ = searched(settings, FieldDataType.STRING, evidence_profile="lean")
    learned, explain = searched(settings, FieldDataType.STRING, evidence_profile="rerank", rerank_model="learned")
    assert learned == plain and not explain["reranked"]


def test_the_app_setting_is_shown_as_learned():
    assert app_settings(Settings(evidence_profile="rerank", rerank_model="learned"), "normal").reranker == "learned"
