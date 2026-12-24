"""Signs such as "&" stay as a report prints them: Docling writes "R&D" as "R&amp;D" by default. Reports read before that
was turned off keep their stored text, so a quote has to match both spellings."""

from types import SimpleNamespace

import pytest

from arp.grounding import ground_citations
from arp.ingestion import local_files
from arp.publish import gate
from arp.schemas.common import Citation, DocType, SourceDocument

STORED = "Intro. Expenses for R&amp;D were $752 million, with closure &gt; sale.\n\nMore on R&amp;D follows."


def _ground(quote, text):
    doc = SourceDocument(doc_id="d", company_id="c", doc_type=DocType.ANNUAL_REPORT_10K, title="t", full_text=text)
    [g] = ground_citations([Citation(doc_id="d", doc_type=doc.doc_type, quote=quote)], {"d": doc})
    return g


def test_docling_text_and_tables_keep_their_signs():
    types = pytest.importorskip("docling_core.types.doc")
    cells = [[types.TableCell(text=t, start_row_offset_idx=r, end_row_offset_idx=r + 1, start_col_offset_idx=c,
                              end_col_offset_idx=c + 1, column_header=r == 0) for c, t in enumerate(row)]
             for r, row in enumerate([("Item", "2025"), ("R&D total", "< 752"), ("snake_case", "1,204")])]
    doc = types.DoclingDocument(name="report")
    doc.add_text(label=types.DocItemLabel.TEXT, text="R&D by first_name, closure > sale")
    doc.add_table(data=types.TableData(num_rows=3, num_cols=2, table_cells=[c for row in cells for c in row]))
    text = local_files._markdown(doc)
    assert "R&D by first_name, closure > sale" in text
    [span] = local_files.table_spans_from_docling(doc, text)  # the table is still found in the page's text
    assert [text[c.char_start:c.char_end] for c in span.cells] == ["< 752", "1,204"]


@pytest.mark.parametrize("quote", ["R&D were $752 million, with closure > sale", "R&amp;D were $752 million, with closure &gt; sale"])
def test_a_quote_matches_an_older_reading_in_either_spelling(quote):
    g = _ground(quote, STORED)
    assert g.grounded
    assert g.quote == "R&D were $752 million, with closure > sale"
    assert STORED[g.char_start:g.char_end] == g.span_text == "R&amp;D were $752 million, with closure &gt; sale"


def test_a_quote_stored_with_the_old_spelling_matches_a_new_reading():
    text = "Intro. Expenses for R&D were $752 million."
    g = _ground("Expenses for R&amp;D were $752 million", text)
    assert g.grounded and g.span_text == "Expenses for R&D were $752 million"


def test_an_underscore_matches_an_older_reading():
    g = _ground("write to investor_relations@example.com", r"Please write to investor\_relations@example.com today.")
    assert g.grounded and g.span_text == r"write to investor\_relations@example.com"


def test_a_quote_with_another_sign_is_still_refused():
    assert not _ground("closure &lt; sale and more", STORED).grounded


def test_a_passage_once_matched_in_part_has_not_moved(monkeypatch):
    """Before both spellings matched, this quote was found from "Sustainability" on; now it is found from its start."""
    text = "The Strategy &amp; Sustainability department collects this data, reviews the climate strategy and reports to the board."
    quote = text.replace("&amp;", "&")
    stored = Citation(doc_id="d", doc_type=DocType.ANNUAL_REPORT_10K, quote=quote, grounded=True, content_key="k",
                      parser_version="v", char_start=text.index("Sustainability"), char_end=len(text))
    monkeypatch.setattr(gate, "lineage_error", lambda *a, **k: None)
    store = SimpleNamespace(lookup=lambda key, version: SimpleNamespace(full_text=text, page_breaks=[0]))
    outcome, g = gate.reground_match(stored, blob_store=None, content_store=store, fuzzy_threshold=0.8)
    assert (outcome, g.char_start) == ("ok", 0)
