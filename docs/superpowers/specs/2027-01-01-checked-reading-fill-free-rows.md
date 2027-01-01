# Checked reading: fill free rows with the numbers nearest in wording

Status: Draft, waiting for the owner's approval
Slug: `checked-reading-fill-free-rows`
Risk: `risk:normal`. No table, no Alembic revision, no dependency, no API or screen change. Off by default.
Size: `S`, one PR. It says `Spec: checked-reading-fill-free-rows`.

## Summary

For analysts who read values from reports with Argus and the checked reading. Code shows the model up to 20 printed numbers per
field, but only numbers that stand beside a complete search word. "Net cash provided by (used in) operating activities" does not
hold the search word "net cash provided by operating activities", so the right number is never shown. With this change, code fills
the places that stay free in PDF reports with the numbers whose row is worded most like the field. The numbers shown today keep their
places. Reports without pages (SEC or ESEF filings kept as text) stay as they are.

## Why

Annual reports of the LEDGER data set (CC BY 4.0) with known values, search words written by hand and fixed beforehand. The reports
were laid out as pages, so the numbers are read as from a PDF. No model was called. "Shown" means that the right number, at the right scale, is among the up to 20 rows.

| Reports | Cases | Shown today | Shown with filling | Rows per field |
|---|---|---|---|---|
| 139 companies used in no earlier test, one run | 2,965 | 78.0 % | 84.2 % (+6.2 points, 95 % range 5.3 to 7.3) | 17.0, then 19.5 |
| 4 real PDFs, a technical check only | 55 | 47 | 51 | 17.7, then 19.8 |

None of these fields has a number in its name, so the rule on numbers below plays no part in the figures. No case that is shown today was lost; filling only adds. Fields without any row fell from 199 to 10. The limit of 0.5 below was
chosen on 80 other reports. What this does not show: whether the model then answers better. The extra rows can also mislead it, and
they make the prompt a little longer. So the change stays off until a paid comparison on real reports.

## What changes

One setting, `checked_fill_rows` in `backend/arp/config.py` (environment `ARP_CHECKED_FILL_ROWS`), `true` or `false`, default
`false`. It counts only when `evidence_reading` is `checked`. It is no step setting and no profile key.

With it on, for a field that asks for a number (`wanted(field)` is not None):

1. `rank()` and the order of its rows stay as they are.
2. If fewer than 20 rows (`ROWS`) come out, the other printed numbers of the field's PDF reports are compared with the field's wording:
   - **Words** are runs of two or more letters in lower case; an "s" at the end of a word of more than three letters is dropped.
   - **The row's words** are those of the text that ends at the number (`near`); if that text has no word, for example only "$", those
     of the last 110 characters of the row before the number (`left`). A number without any word is left out.
   - **The field's phrases** are the ones its label is made of today: `seed_keywords` and `name` without bare units, and the field's entries in `field_words.json`.
   - Numbers that stand alone are no words, but they have to match as whole numbers: a phrase with "scope 1" has nearness 0 to a row whose
     same text prints only "scope 2", and "category 1" to one with "category 15". A digit inside a word, such as CO2, does not count.
   - **Nearness** to a phrase is 2 x shared words / (different words of the row + different words of the phrase); the best phrase counts.
     Numbers below 0.5 are left out.
3. They are ordered by nearness, highest first; then those whose year is the fiscal year or the one after it; then by their place in the row, the
   page, the order of the documents, and the order in which the report prints them. Without a fiscal year the year plays no part.
4. Taken in this order, a number becomes a row behind the existing ones until there are 20. A number is skipped if a row
   already shows the same value (`same_value`) or if its page's text does not hold it, as today.
   Numbers that find no place are dropped; the second package is the one of today.
5. Such a row looks like any other. Its note names the same doubts `check()` finds today, among them `label` when no search word stands near.
6. What stands beside the rows follows the rows of `rank()` alone: a PDF field that has none today keeps its best sentences and gets the filled rows in front of them.

How an answer is confirmed does not change. In a PDF, code already doubts a number when neither its row nor the headings name the
field; such a value is not read again, keeps that doubt and goes to a person. In a report without pages (an SEC or ESEF filing kept
as text) code has no such doubt, so a loosely worded number could pass unseen. Those reports are therefore not filled.

With the setting on and `evidence_reading` `checked`, `input_settings()` in `backend/arp/extraction/pipeline.py` holds
`checked_fill_rows: true`, so it is part of each field's input hash and no value read with the other setting is reused. Otherwise
it has no such key, and hashes stay as they are. The run's stored `step_settings` do not name it; a resumed run uses the value set at
the time of the resume.

## Non-goals

- Turning it on by default. That needs a paid comparison on real reports and the owner's own yes.
- A trained model that orders the numbers.
- Changing `rank()`, its points, its doubts or the number of rows.
- Filling reports without pages, and rows of object types, segments and plans.
- A choice in Settings or in extraction profiles.

## Acceptance

Unless a row says otherwise: `evidence_reading` `checked`, `checked_fill_rows` true, fiscal year 2025, no passages from the search, one report
as a one-page PDF with a text layer, and the money field "Operating cash flow" with the one search word "net cash provided by operating
activities". The report prints the **table**, three lines with their cells in three columns: "USD million | 2025 | 2024", "Net cash provided by (used in)
operating activities | 812 | 790" and "Inventories | 455 | 430". The **full line** is "Net cash provided by operating activities | 640 | 615";
where a row adds lines, they follow the table after the two lines "See the notes." and "Continued.". "Rows" are the blocks of the
first package whose `unit_note` starts with "number", named by that number. All rows are `unit`: the setting is read at
startup, so the running test app cannot switch it.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | as above | the evidence is built | the rows are 812, 790, in this order | unit |
| AC-2 | `checked_fill_rows` false | the evidence is built | there are no rows | unit |
| AC-3 | no setting changed | the settings are loaded | `checked_fill_rows` is false | unit |
| AC-4 | as AC-1 | the `unit_note` of 812 is read | it ends with "doubt: label" | unit |
| AC-5 | the full line added | the evidence is built | the rows are 640, 615, 812, 790, in this order | unit |
| AC-6 | 25 lines added, each with the label of the full line and one value of its own, 1,101, 1,138 and so on in steps of 37 | the evidence is built with the setting on and off | both packages are the same | unit |
| AC-7 | 19 such lines added | the evidence is built | there are 20 rows, and the last one is 812 | unit |
| AC-8 | the full line added, and the table prints 640 in place of 812 | the evidence is built | the rows are 640, 615, 790, in this order | unit |
| AC-9 | "$" stands as a word of its own before 812 and 790 | the evidence is built | the rows are 812, 790, in this order | unit |
| AC-10 | a passage from the search | the evidence is built with the setting on and off | with it on the first package is the rows 812 and 790 followed by the whole first package with it off | unit |
| AC-11 | a field of the type `string`, a passage from the search | the evidence is built with the setting on and off | both packages are the same | unit |
| AC-12 | the setting on, then off | `input_settings()` is read | it holds `checked_fill_rows` true, then it has no such key | unit |
| AC-13 | the setting on, a stored value read with it off | the same field is run again | the model is asked, the stored value is not reused | unit |
| AC-14 | the setting off | the input hash of a field is computed | it is the one from before this change | unit |
| AC-15 | `evidence_reading` `passages` | the input hash of a field is computed with the setting on and off | both are the same | unit |
| AC-16 | two PDFs: the first is the table with "Net cash provided by (used in) all operating activities \| 700 \| 690" as its second line, the second is the table as above | the evidence is built | the rows are 812, 790, 700, 690 (nearness comes before the order of the reports) | unit |
| AC-17 | the table's second line reads "Cash provided \| 812 \| 790" (nearness 0.5) | the evidence is built | the rows are 812, 790 | unit |
| AC-18 | the table's second line reads "Cash flow from sales of land \| 812 \| 790" (nearness 0.44) | the evidence is built | there are no rows | unit |
| AC-19 | the table's columns are swapped: "2024 \| 2025" and "790 \| 812" | the evidence is built | the rows are 812, 790, in this order | unit |
| AC-20 | as AC-19, no fiscal year | the evidence is built | the rows are 790, 812, in this order | unit |
| AC-21 | as AC-10 | the evidence is built with the setting on and off | the second package is the same | unit |
| AC-22 | the number field "Scope 1 emissions" (unit tCO2e, search word "scope 1 emissions"); the table reads "tCO2e \| 2025 \| 2024", "Scope 2 GHG emissions \| 5,120 \| 5,340", "Scope 1 GHG emissions \| 7,210 \| 7,450" | the evidence is built | the rows are 7,210, 7,450 | unit |
| AC-23 | the table as a report without pages, a passage from the search | the evidence is built with the setting on and off | both packages are the same | unit |
| AC-24 | as AC-1, the model answers 812 and quotes its row with the page | the run ends | the row has the value 812, and its `verifier_notes` hold "Neither the row nor the headings of 812 name what is asked for" | unit |
| AC-25 | as AC-24; the field is released, its first audit passed, and the run is no trial | the run ends | the row's route is `review`, and its reasons hold `check_failed` | unit |
| AC-26 | the number field "Category 1 emissions" (unit tCO2e, search word "category 1 emissions"); the table reads "tCO2e \| 2025 \| 2024", "Category 15 GHG emissions \| 5,120 \| 5,340" | the evidence is built | there are no rows | unit |

Must not change: the rows shown today and their order (AC-5, AC-6), fields that ask for no number (AC-11), the reading with the setting off (AC-2, AC-14), other readings (AC-15), reports without pages (AC-23).
