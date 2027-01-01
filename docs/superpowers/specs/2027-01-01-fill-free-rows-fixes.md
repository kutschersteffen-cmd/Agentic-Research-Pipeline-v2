# Fill free rows: five fixes before the paid comparison

Status: Draft, waiting for the owner's approval
Slug: `fill-free-rows-fixes`
Risk: `risk:normal`. Changes which rows an option that is off by default shows. No table, dependency, API or screen change.
Size: `S`, one PR. It says `Spec: fill-free-rows-fixes`.

## Summary

For analysts who read values from PDF reports with Argus and the checked reading. With `checked_fill_rows` on, code fills the
places that stay free among the 20 number rows of a field with the numbers whose row is worded most like the field
(`2027-01-01-checked-reading-fill-free-rows.md`, PR 1541). The independent review of PR 1541 found four weaknesses, and a trial on real
reports a fifth. All five are fixed here. The option stays off; the paid comparison then measures the better version.

## What is wrong

1. **A unit column hides the row.** "Net cash provided by (used in) operating activities | US$ | 812 | 790" brings nothing, because only the text at
   the number, "US$", is compared.
2. **Scope 2 fills a place for Scope 1.** A field that also has a phrase without a number, such as "direct greenhouse gas emissions", takes the row
   "Scope 2 greenhouse gas emissions". So does a footnote: "Scope 2 GHG emissions 1".
3. **A note number comes before the amount.** In "... operating activities | 5 | 5,021" the 5 of the note takes the place, and 5,021 is then
   left out as the same value at another scale.
4. **"R&D expenses" takes every expense.** Single letters are no words, so only "expense" is compared.
5. **One common word is enough.** "Total assets" fills places for "Total liabilities", and "Other" for "other use".

## Measured, without a model

"Shown" means that the right number is among the up to 20 rows.

| Reports | No filling | Filling today | Filling with this change |
|---|---|---|---|
| 139 US annual reports, 2,965 cases: shown | 78.0 % | 84.2 % | 83.4 % |
| the same: rows per field | 17.0 | 19.5 | 18.7 |
| 4 real US PDFs, 55 cases: shown | 47 | 51 | 51 |
| 14 real PDFs from Europe and Asia, 70 number fields: filled rows | none | 6,617 | 1,992 |

- No case that is shown without filling is lost.
- The price is 0.9 points on the US reports (95 % range 0.4 to 1.4): 30 cases lost against filling today, 4 won. They are rows that share one word with the field.
- The gain is on the 14 other reports: 70 % fewer filled rows. In samples read by eye, most of the dropped rows had nothing to do with the field
  ("Total", "and", "Note 1"). There are no known right values for these reports, so a lost right number would not show here.
- The 139 reports had been used once before, and the version was chosen on 80 others and on the 14 PDFs. So this is no independent test. It also
  does not show whether the model answers better.

## What changes

Only how the nearness of a row is computed (`nearness()` in `backend/arp/extraction/number_checks.py`) and the order in which numbers
fill the free places (`_nearest_rows()` in `checked_evidence.py`). The rest of the first spec stays as it is, the limit of 0.5 included.

1. Nearness is computed for two texts, the one that ends at the number (`near`) and the last 110 characters of the row before the number (`left`).
   The higher value counts. Until now `left` counted only if `near` had no word.
2. New, beside the first spec's rule that the numbers of a phrase must stand in the text: a row has nearness 0 if one of its two texts names another number than
   the field. A name is a word with a whole number behind it, with only spaces, a colon or a hyphen between: "scope 2", "Scope-2", "Scope: 2". It is another one if at least
   one phrase of the field has the word with a number, and the text has the word only with numbers that no phrase has. Words are compared without the "s" at the end, as today.
   Only the number directly behind the word is read, so "Scope 1 and 2" names "scope 1": a field for Scope 1 still takes that row, as today, and a field for
   Scope 2 no longer does. This difference is accepted, since the row's number is the sum of both and right for neither.
   In "(Scope 2)" the "2)" itself is read as a number and can still take a place, behind all others (point 4). That is accepted too.
3. A phrase counts only if text and phrase share at least two words of three or more letters. So a phrase with fewer than two such words, such as
   "Revenue" or "R&D expenses", fills nothing. Rows that hold such a phrase completely still come from `rank()`, as today.
4. Numbers that `_points()` marks down today as bare come last, whatever their nearness: whole numbers of one or two digits with no percent sign and no unit in the
   20 characters behind them (`_BARE`, `percent`, `dimensions_of`). A decimal such as 4.5 is not bare. Otherwise the order stays as it is.

## Non-goals

- Turning the option on. That needs the paid comparison and the owner's own yes.
- Showing both of two different values less than 0.6 % apart, such as 640 and 642. A trial of it on 80 reports won no case and lost one.
- Changing `rank()`, its points, its doubts, the 20 places or the input hash. The option was on in no run yet, so no stored value depends on it.

## Acceptance

Unless a row says otherwise: `checked_fill_rows` true, `evidence_reading` `checked`, fiscal year 2025, no passages from the search, one report as
a one-page PDF with a text layer that prints only the table of the row, cells in columns. The **cash field** is the money field "Operating cash flow"
with the one search word "net cash provided by operating activities"; the **cash line** starts with "Net cash provided by (used in) operating activities".
The **scope field** is the number field "Scope 1 emissions" (unit tCO2e, search word "scope 1 emissions"). "Rows" are the blocks of the first package
whose `unit_note` starts with "number", named by that number. All rows are `unit`: the option is read at startup, so the running test app cannot switch it.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | cash field; table "USD million \| (empty) \| 2025 \| 2024", cash line "\| US$ \| 812 \| 790" | the evidence is built | the rows are 812, 790, in this order | unit |
| AC-2 | scope field; table "tCO2e \| (empty) \| 2025 \| 2024", "Scope 1 GHG emissions \| tCO2e \| 7,210 \| 7,450" | the evidence is built | the rows are 7,210, 7,450, in this order | unit |
| AC-3 | scope field with the second search word "direct greenhouse gas emissions"; table "tCO2e \| 2025 \| 2024", "Scope 2 greenhouse gas emissions \| 5,120 \| 5,340", "Scope 1 greenhouse gas emissions \| 7,210 \| 7,450" | the evidence is built | the rows are 7,210, 7,450, in this order | unit |
| AC-4 | scope field; table "tCO2e \| 2025 \| 2024", "Scope 2 GHG emissions 1 \| 5,120 \| 5,340" | the evidence is built | there are no rows | unit |
| AC-5 | scope field; table "tCO2e \| 2025 \| 2024", "Scope 1 and 2 GHG emissions \| 7,210 \| 7,450" | the evidence is built | the rows are 7,210, 7,450, in this order | unit |
| AC-6 | cash field; table "USD million \| Note \| Group \| Parent", cash line "\| 5 \| 5,021 \| 790" | the evidence is built | the rows are 5,021, 790, in this order | unit |
| AC-7 | cash field; table "USD million \| Note \| 2025 \| 2024", cash line "\| 5 \| 812 \| 790" | the evidence is built | the rows are 812, 790, 5, in this order | unit |
| AC-8 | the number field "Members on the board", search word "members on the supervisory board"; table "Number \| 2025 \| 2024", "Members of the supervisory board \| 12 \| 11" | the evidence is built | the rows are 12, 11, in this order | unit |
| AC-9 | the money field "R&D expenses", search word "r&d expenses"; table "USD million \| 2025 \| 2024", "Interest expenses \| 91 \| 88.5", "Personnel expenses \| 455 \| 430" | the evidence is built | there are no rows | unit |
| AC-10 | the money field "Total liabilities", search word "total liabilities"; table "USD million \| 2025 \| 2024", "Total assets \| 9,812 \| 8,400" | the evidence is built | there are no rows | unit |
| AC-11 | the field of AC-3; table "tCO2e \| (empty) \| 2025 \| 2024", "Scope 2 \| Greenhouse gas emissions \| 5,120 \| 5,340" | the evidence is built | there are no rows | unit |
| AC-12 | the field of AC-3; table "tCO2e \| 2025 \| 2024", "Greenhouse gas emissions (Scope 2) \| 5,120 \| 5,340" | the evidence is built | the only row is "2)" | unit |
| AC-13 | the field of AC-3; table "tCO2e \| 2025 \| 2024", "Scope-2 greenhouse gas emissions \| 5,120 \| 5,340" | the evidence is built | there are no rows | unit |
| AC-14 | the number field "Scope 2 emissions" (unit tCO2e, search word "scope 2 emissions"); the table of AC-5 | the evidence is built | there are no rows | unit |
| AC-15 | scope field; table "tCO2e \| 2025 \| 2024", "GHG emissions \| 7,210 \| 7,450" | the evidence is built | there are no rows | unit |
| AC-16 | the percentage field "Share of renewable power", search word "share of renewable power used"; table "% \| 2025 \| 2024", "Share of renewable electric power used \| 45% \| 41%", "Renewable power used in all of the plants \| 812 \| 790" | the evidence is built | the rows are 45%, 41%, 812, 790, in this order | unit |
| AC-17 | the number field "Scope 1 emissions of ships" (unit tCO2e, search word "emissions of all ships in the fleet"); table "Ships \| 2025 \| 2024", "Emissions of all our ships in the fleet \| 12 tCO2e \| 11 tCO2e", "Emissions of ships in the whole fleet and planes \| 812 \| 790" | the evidence is built | the rows are 12, 11, 812, 790, in this order | unit |
| AC-18 | the 26 acceptance rows of `2027-01-01-checked-reading-fill-free-rows.md` | their tests run | all pass with their expected rows unchanged | unit |

The two-field test of PR 1541 (`test_fields_read_in_one_call_keep_their_own_notes`) uses "Total liabilities" and "Total assets", which no longer
fill each other's places (AC-10). The build PR changes its example to "Total current liabilities" and "Total current assets"; what it checks stays.

Must not change: the rows shown without filling and the reading with the option off (AC-18, which holds AC-2, AC-5, AC-6 and AC-14 of the first spec).
