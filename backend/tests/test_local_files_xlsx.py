from openpyxl import Workbook

from arp.ingestion.local_files import parse_file_to_text


def test_parse_xlsx_renders_sheets_as_pipe_delimited_tables(tmp_path):
    wb = Workbook()
    ws1 = wb.active
    ws1.title = "EU Taxonomy"
    ws1.append(["KPI", "2025", "2024"])
    ws1.append(["Capex", 6912, 6500])
    ws1.append([None, None, None])  # blank row should be dropped

    wb.create_sheet("Empty Sheet")  # only a header, no data rows

    path = tmp_path / "statbook.xlsx"
    wb.save(path)

    text = parse_file_to_text(path)

    assert "## Sheet: EU Taxonomy" in text
    assert "KPI | 2025 | 2024" in text
    assert "Capex | 6912 | 6500" in text
    assert "Empty Sheet" not in text  # sheet with no data rows contributes nothing


def test_parse_xlsx_drops_trailing_empty_cells(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(["A", "B", None, None])

    path = tmp_path / "ragged.xlsx"
    wb.save(path)

    text = parse_file_to_text(path)
    assert "A | B" in text
    assert "A | B | |" not in text


def test_a_two_column_sheet_gets_a_table_span(tmp_path):  # B2-B10
    from arp.ingestion.local_files import parse_file_to_text_with_pages

    wb = Workbook()
    ws = wb.active
    ws.title = "Targets"
    ws.append(["KPI", "2030 target"])
    ws.append(["Scope 1", "-40%"])
    path = tmp_path / "targets.xlsx"
    wb.save(path)

    _, _, spans = parse_file_to_text_with_pages(path)
    assert [(s.caption, len(s.cells) > 0) for s in spans] == [("Targets", True)]
