# PDF text: a footnote mark never becomes part of a number

Status: Approved 2026-12-23 by the working thread under the owner's standing overnight rule (spec critic findings resolved)
Slug: `pdf-raised-digits`
Risk: `risk:normal`. No new dependency, no schema change, no change to auth.
Size: `S`, four PRs. Slice 1 is AC-1 to AC-15, slice 2 (added 2026-12-23) is AC-16 to AC-20, slice 3 (added 2026-12-23) is
AC-21 to AC-27, slice 4 (added 2026-12-23, web pages) is AC-28 to AC-30.

## Summary

When ARP reads a PDF with pypdf, a small raised digit (a footnote mark or an exponent) is written straight against the
number beside it. The report says "a penalty of EUR 100" with mark 114; the text says "EUR 100114". The quote check
compares a quote with that same text, so the wrong number passes it. After this change the text keeps the mark apart
from the number, so a person or a model reading it sees two numbers and a quote with the digits written together is refused.

## What was found

Measured on the 21 PDFs in `backend/tests` and four larger public reports, against the glyph positions in each file:

- 39 marks right after a number were joined to it, for example "in 2030" + 6, "EUR 100" + 114, "ETS2" + 9.
- 85 marks right before a number were joined to it, all in the tables of the USGS Mineral Commodity Summaries 2026: mark
  7 before 3,700,000 reads "73,700,000".
- pypdf 6 did the same (20 of the 22 cases in the repository's own PDFs), so going back to it would not help.
- Docling and the hybrid reader's PyMuPDF4LLM pages already keep the mark apart. They are not changed.

## Decisions

1. **Where.** One function, `page_text(page)` in `backend/arp/core/pdf_text.py`. Every place that keeps the text pypdf
   returns calls it: `ingestion/local_files.py::_pypdf_pages`, `transition_barrier/facts.py::pdf_pages`,
   `research/taxonomy_sources/fetch.py::extract_pdf_pages`, `themes/research.py::_pdf_document` and
   `discovery/doc_check.py::check_document`. Places that only count characters stay as they are.
2. **What counts as a mark.** Two digits that touch in the text, where one is set at most 0.8 times as large as the other
   and its baseline is raised by 0.1 to 0.7 of the larger size. "Raised" follows the direction of the text, so a table
   printed sideways works too.
3. **What is written.** Two spaces between the two. The number check (`arp/checks/numeric.py`) joins "100 114" across one
   space, because PDFs also print thousands that way, and splits at two.
   A mark counts whether the PDF raises it by the text position or by the text-rise operator (`Ts`).
4. **Old documents.** The parser version of pypdf text gets a `|raised=1` part before its `|pdf=` ending, so text stored
   under the old version is not reused. The daily re-grounding job then checks old citations against the new text, as for
   any parser change: it starts when the version of the app's own reader changes, so with Docling as the app's reader it
   does not start because of this change. Documents already stored for the transition barriers keep their text: a fetched
   source gets a new row at its next fetch, an uploaded one stays as it is. No migration.

### Slice 2: the `text` reader and the number check

5. **PyMuPDF.** The `text` reader gets the same rule through `pymupdf_page_text(page)`, and its parser version reads
   `|raised=1|pdf=text`.
6. **Number check.** `candidates` in `arp/checks/numeric.py` joins digits over spaces only when they are one number with
   its thousands set apart: one to three digits, then groups of exactly three, then an optional decimal part. Before, it
   joined any neighbours, so "2023 89" also counted as 202389. If a PDF breaks a number in another way ("1 4,210" for
   14,210), the value now goes to a person instead of passing.
7. **The document's words count.** For transition-barrier facts the number is also looked for in the matched text of the
   document, not only in the typed or model-given quote.
   A number with spaced thousands that breaks over two lines ("3 700" and "000") is therefore refused. This is accepted: a
   refused right number is checked by a person, a wrong one that passes is not.

### Slice 3: whole numbers only

8. **A quote never cuts a number.** When a quote is found in the document, the stored passage is widened to the whole
   number at each end (`arp/core/whole_numbers.py`, called in `ground_citations`). The quote "will reach 59" for a report
   that says 592 is stored as "will reach 592", so value 59 is refused.
9. **A number counts only whole.** `candidates` no longer offers the parts of "3 700 000" (3, 700, 3 700).
10. **The report says what a plain space means.** If it sets thousands apart by plain spaces more often than by comma,
    point or apostrophe, "7 950 000" is one number. If not, digits beside each other are separate: "EUR 100 114" is 100 and
    a mark. No-break and thin spaces always join. A comma or point that mostly sets decimals in the same report does not
    count as a thousands mark: the FuelEU regulation writes "200 000" and "3,114". Transition-barrier extractions use the
    stored source document, also when they are checked again later. Without the report, "100 114" counts as neither
    number, and the value goes to a person.

Measured on the demo reports: of 116 numeric values, 111 have a cited passage, and 87 of those pass today. All 87 still
pass, so no correct value goes to review because of this slice. None of the 87 comes from a report that sets thousands
apart by plain spaces, so the demo values do not show what happens there. Two of the 31 demo reports write that way, and
decision 10 keeps their thousands readable. The other reports hold 88 spaced groups against 45,132 with comma or point;
most are page references and marks, but a real "1 888 737" among them now goes to a person.

### Slice 4: web pages

11. **Same rule for HTML.** `extract_html_text` and `parse_ixbrl` put two spaces between a number and a raised digit beside
    it. Raised means `<sup>`, `vertical-align: super`, or `position: relative` with a negative `top`, as filing agents
    write it.
12. **Stored filings.** The EDGAR and ESEF parser versions go up by one, so a filing is read again at its next fetch. When
    SEC gives no answer or refuses the download, the filing stored by the older version is still used.

Measured: of the two original 10-Ks at hand, Bloom Energy's had 9 years joined to a mark ("due June 20291", "September
30, 202410"), Plug Power's none. Texts of the 13 US filings stored in the demo data show no year or comma-grouped number
with extra digits; their originals could not be loaded from SEC, so a mark joined to a plain number like 56 would not show.
No stored demo value or citation carries the fault.

## Not in this change


- A mark inside a form object that shrinks its text only by the text matrix is not seen. None of the PDFs has one.
- In a report that sets thousands apart by plain spaces, a mark one plain space before or after a number can still be read
  as part of it ("100 114" as 100114). The same goes for a label ("Scope 3 700 t" as 3700) and for table cells one plain
  space apart ("300 400 500"). Sending every such number to a person would send every number from 1,000 up there.
- A short text whose only number is "EUR 100 114" counts as one that writes thousands with plain spaces. This includes
  short web pages stored as transition-barrier sources.
- Section numbers like "2.1" count as decimals with a point. In a text with more of them than thousands like "4.210",
  those thousands are ignored, and one plain-space group is enough to read "EUR 100 114" as 100114.
- Web pages: a mark before a number is only seen in inline XBRL filings or as `<sup>`; other pages that raise it by style
  keep it joined. Not seen anywhere: a mark raised by a CSS class, `bottom`, a length or `text-top` in `vertical-align`, or
  a `top` that does not directly follow `position: relative`. Web pages read as local files keep the text stored earlier, because their parser version is shared with
  the PDF readers and a new one would read every PDF again.
- In a report with comma thousands, a real "1 888 737" is refused, but its last group 737 still passes.
- Citations stored before slice 3 keep their passage until they are grounded again.
- The hybrid reader asks PyMuPDF for plain text only when PyMuPDF4LLM returns nothing for a page. That path stays as it is.
- Some fonts have their own small raised digits (OpenType superiors). They are drawn at full size on the normal baseline,
  so size and position do not show them. How often reports use them is not measured.
- A mark that pypdf already sets apart by one space is left alone.
- PDFs and web pages: a full stop or comma between number and mark ("592.^18") reads as 592.18.

## Acceptance

The endpoint is `POST /api/transition-barrier/cells/PWR-T2/European Union/facts` with `fact=storage_gw`, `unit=GW` and an
uploaded one-page PDF (title, publisher, as-of date, `tier=primary`). `592^18` means: 592 at 12 pt, directly followed by
18 at 8 pt with its baseline 4 pt higher, raised by the text position unless a row says otherwise. `^7 3,700` means the same small raised 7 directly in front of 3,700 at 12 pt.

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | A PDF with the line `Storage capacity will reach 592^18 GW by the end of the decade` | posted with value `59218` and quote `Storage capacity will reach 59218 GW by the end of the decade` | 422, detail `Quote not found in the uploaded document.` | holdout |
| AC-2 | The PDF of AC-1 | posted with value `592` and quote `Storage capacity will reach 592  18 GW by the end of the decade` (two spaces) | 201, `page` 1, `machine_checked` true | holdout |
| AC-3 | The PDF of AC-1 | posted with value `59218` and the quote of AC-2 | 422, detail `Number not in quote.` | holdout |
| AC-4 | A PDF with the line `Storage capacity will reach ^7 3,700 GW by the end of the decade` (no space on the page between the mark and 3,700) | posted with value `73700` and quote `Storage capacity will reach 73,700 GW by the end of the decade` | 422, detail `Quote not found in the uploaded document.` | holdout |
| AC-5 | The PDF of AC-4 | posted with value `3700` and quote `Storage capacity will reach 7  3,700 GW by the end of the decade` | 201, `machine_checked` true | holdout |
| AC-6 | The line of AC-1 drawn with a text matrix turned 90 degrees counter-clockwise on a page without `/Rotate`, the 18 raised 4 pt at right angles to the reading direction | posted as in AC-1 | 422, detail `Quote not found in the uploaded document.` | holdout |
| AC-7 | A PDF with `Storage capacity will reach 592 GW by the end of the decade`, all at 12 pt on one baseline | posted with value `592` and that line as the quote | 201, `page` 1, `machine_checked` true | holdout |
| AC-8 | `eu-com-2024-538-carbon-market-report.pdf`, `us-eia-lcoe-aeo2022.pdf` and `us-doe-saf-grand-challenge-roadmap-2022.pdf` in the golden documents | each page is read with `page_text` | the text holds `EUR 100  114`, `August 2024  13`, `2023  89`, `costs for 2024  2` and `Volume 2  31` | unit |
| AC-9 | Every PDF under `backend/tests` | each page is read with `page_text` and with pypdf's `extract_text` | the two texts are the same except for the added pairs of spaces, each between two digits | unit |
| AC-10 | PDFs are read with pypdf | the parser version is read | it ends in `\|raised=1\|pdf=pypdf` (Docling not usable) or `\|raised=1\|pdf=text-pypdf` (text reader without PyMuPDF) | unit |
| AC-11 | Docling or hybrid is in use (the PyMuPDF text reader too, until slice 2) | the parser version is read | it has no `raised=` part | unit |
| AC-12 | A citation stamped `...\|pdf=text-pypdf` without `raised=` | the re-grounding job picks its reader | it picks the text reader, and the current version differs from the stamped one | unit |
| AC-13 | The line of AC-1 with the 18 raised by `Ts 4` instead of the text position | posted as in AC-1 | 422, detail `Quote not found in the uploaded document.` | holdout |
| AC-14 | The PDF of AC-1 | read through `_pypdf_pages`, `pdf_pages`, `extract_pdf_pages` and `_pdf_document` | each text holds `592  18` and not `59218` | unit |
| AC-15 | A PDF whose first page says `Annual Report 2024^2` | `check_document` reads it | `reporting_year` is 2024 | unit |
| AC-16 | A cited span with `2023 89`, `592 18`, `7 3,700,000`, `Scope 1 4,210` or `EUR 100  114` (two spaces) | the check `numeric.in_span` runs for 202389, 59218, 73700000, 14210 or 100114 | it fails | unit |
| AC-17 | A cited span with `3 700 000`, `3 700 000,5` (no-break spaces), `3 700` (narrow space), `(3 700 000)`, `in 2023 3 700 000` or `27 563 529 14` | the check runs for 3700000, 3700000.5, 3700, 3700000, 3700000 or 27563529 | it passes | unit |
| AC-18 | Every PDF under `backend/tests` | each page is read with `pymupdf_page_text` and with `get_text("text")` | the only differences are 22 added pairs of spaces, each between two digits | unit |
| AC-19 | A PDF with `EUR 100^114 per tonne` | a fact is entered with a quote that has one space between 100 and 114 | value 100 is accepted; value 100114 is refused with `Number not in quote.` | unit |
| AC-20 | PyMuPDF is installed and the `text` reader is in use | the parser version is read | it ends in `\|raised=1\|pdf=text` | unit |
| AC-21 | A document that says `592`, `3,700,000`, `13,700`, `3 700 000` or `12.75` | a value is given that is only a part of it (59, 3700, 3700, 3700, 12), with a quote that stops inside the number | the check fails for the part and passes for the whole number; the transition-barrier form answers `Number not in quote.` | unit |
| AC-22 | A report with thousands like `4,210` that says `EUR 100 114 per tonne` | the check runs for 100 and for 100114 | 100 passes, 100114 fails | unit |
| AC-23 | A report with thousands like `4 210` that says `950 000 t` | the check runs for 950000 and for 950 | 950000 passes, 950 fails | unit |
| AC-24 | A transition-barrier extraction with the quote `a price of USD 100 114` | it is checked for 100114 | it does not count, reason `Number not in quote` | unit |
| AC-25 | A report that says `5 000 GT`, `200 000` and the decimals `3,114`, `13,5`; and the FuelEU regulation read with pypdf and with PyMuPDF | the check runs for 5000, 200000 and for 5, 200 | the whole numbers pass, the parts fail; the regulation counts as writing thousands with plain spaces with both readers | unit |
| AC-26 | A text with `12 345,678`, `3 700 000,500` (no-break spaces) or `CO2 500 t` | its numbers are read | 12345.678; 3700000.5; 2 and 500 | unit |
| AC-27 | A stored transition-barrier source that says `USD 5 000 per tonne`, alone or together with thousands like `4,210` | value 5000 is extracted from it | alone it counts; with `4,210` in the source it does not, reason `Number not in quote` | unit |
| AC-28 | A web page or an inline XBRL filing with `USD 100<sup>114</sup>`, `<sup>7</sup>3,700`, or `June 2029` and a `1` raised by style | its text is read | `USD 100  114`, `7  3,700`, `June 2029  1` | unit |
| AC-29 | The same page, when only the full-text fallback reads it | its text is read | it does not hold `100114` | unit |
| AC-30 | A 10-K stored by an older parser version, and SEC cannot be reached | the filing is fetched | the stored text comes back with its own parser version | unit |

Must not change: numbers without a raised mark (AC-7), all other text (AC-9, AC-18), thousands set apart by spaces
(AC-17), the keys of the other readers (AC-11).
