"""The numbers of a report without pages: which row and which year each one stands in."""

from arp.extraction.text_numbers import read_text_numbers


def read(text: str) -> list[tuple]:
    found = read_text_numbers(text)
    assert all(text[n.at:].startswith(n.text) for n in found)
    return [(n.value, n.left, n.year) for n in found]


def test_a_column_is_counted_from_the_right():  # AC-73: the rows have cells for "$" and ")" that the header leaves out
    text = "In millions | 2025 | 2024\nNet sales | $ | 39,968 |  | $ | 42,964 | \nOther income | (292 | ) |  | (57 | ) | "
    assert read(text) == [(39968, "Net sales", 2025), (42964, "Net sales #", 2024), (292, "Other income", 2025), (57, "Other income #", 2024)]


def test_a_value_that_is_not_reported_keeps_its_column():  # AC-73
    header = "Emissions | 2025 | 2024\n"
    assert read(f"{header}Waste (tonnes) | 5,000 | —") == [(5000, "Waste (tonnes)", 2025)]
    assert read(f"{header}Water (m3) | 800 | ") == [(800, "Water (m3)", 2025)]
    assert read(f"{header}New figure |  | 700") == [(700, "New figure", 2024)]
    assert read(f"{header}Debt | $ | 5,000 |  | $ | — | ") == [(5000, "Debt", 2025)]


def test_a_row_of_bare_numbers_takes_the_label_of_the_line_above():  # AC-74
    text = "Notes | Dec 31, 2025 | Dec 31, 2024\nIncome before taxation\n29,756 | 29,922\nTaxation | 23 | 11,672 | 13,401"
    assert [(v, label) for v, label, year in read(text) if year][:2] == [(29756, "Income before taxation"), (29922, "Income before taxation #")]


def test_a_line_with_numbers_or_running_text_is_no_label():  # AC-74
    for above in ("Taxation | 11,672 | 13,401", "a word " * 17):
        assert [label for v, label, _ in read(f"{above}\n2,000 | 3,000") if v == 2000] == [""]


def test_a_number_in_a_sentence_keeps_the_words_before_it():
    assert read("Capital expenditures were $2,479 million that year.") == [(2479, "Capital expenditures were", None)]
