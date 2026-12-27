# SEC filings and annual report sections, kept in ARP

Spec: `sec-filings` · Date: 2026-12-27 · Status: approved on 2026-12-27 under the owner's standing rule for recommended decisions; the owner asked for sections and special filings on 2026-12-27; prototype of the screen shown to him the same day

Builds on `sec-company-data` (SEC client, `/sec/filings`, the 8-K parser of its slice 4) and `sec-us-companies` (the 26 key figures). Prototype: https://claude.ai/artifact/LMbs3QqAZCVdWjXhYGZ1Ap

## Goal

A user reads what a company wrote in its newest annual report and sees which special filings it made, on the company page, also where SEC cannot be reached. The text is the filing's own words, cut at its own headings, never a summary.

## Decisions

1. **Kept in Postgres.** Two JSON documents per SEC number in `app_documents`: `sec_filings` (the list) and `sec_annual_report` (four sections of the newest 10-K, 10-KT, 20-F or 40-F; amendments do not count). Only the newest report is kept.
2. **A section is found by its heading or not at all.** It runs from the item's heading, which belongs to the text, to the next heading of an item that follows it in the form; without one it is `not_found`. In a 20-F "Item 4.A" is a subsection of Item 4, Business is only what stands under Item 4, and risk factors count only under Item 3 or when they run to Item 4, because in reports written for the home market first their end is not sure. Status `found`; `elsewhere` when an Item 1 or 7 has under 3,000 characters or the risk factors under 2,000, because it then only names the place; `not_found`. Legal proceedings may be short. No model is used and nothing is guessed.
3. **The page reads what is stored, queries ask SEC.** The company page never waits for SEC. `/sec/filings` still asks SEC and falls back to the stored list only when SEC refuses (403) or does not answer (503, transport error); the answer then has `stored_on` and `truncated: true`. Asked for a form the list never holds, or for days before `since`, it gives SEC's failure instead of an empty answer.
4. **200 of each kind.** A list keeps the newest 200 filings of each of the six kinds below. SEC lists a 13D or 13G under the company it is about and under the one that filed it, so BlackRock's list holds its stakes in other companies, 5,000 in three years.

## Slice 1: store and serve (`risk:normal`)

- `arp/domains/data_hub/sec_sections.py`: `sections(text, form)` for forms 10-K, 10-KT and 20-F gives `business`, `risk_factors`, `legal_proceedings`, `management_discussion`. A 20-F has no section of its own for legal proceedings: `not_found`. A 40-F has its content in exhibits: all four `not_found`.
- `arp/domains/data_hub/sec_library.py` stores and reads both documents. Kinds and forms, each also as `/A`: `annual` 10-K, 10-KT, 20-F, 40-F, ARS; `interim` 10-Q, 6-K; `event` 8-K; `proxy` DEF 14A, DEFA14A, DEFM14A, DEFC14A, PRE 14A, PRER14A, PREC14A, PX14A6G; `ownership` SC 13D, SC 13G, SCHEDULE 13D, SCHEDULE 13G; `other` NT 10-K, NT 10-Q, S-4, SD, 25. Every other form is left out.
- `arp db companies load-filings [--company REF] [--portfolio ID] [--texts] [--since DATE]` stores the filings since 2024-01-01 or `--since`. With `--texts` it also stores the sections, unless that report is stored already, and the shareholders' last advisory vote on pay from the newest 8-K with item 5.07 that states it; it stops at the 8-K it already knows. A company SEC fails for is printed with its reason and the others are loaded, exit code 1. A 403 ends the run at once with `stopped after n of m companies`, exit code 1.
- `GET /api/companies/{ref}/sec/filings/stored`: `cik`, `as_of` (null when nothing is stored), `since`, `filings` newest first with the fields of `/sec/filings` and `kind`, and `vote_on_pay` (`accession`, `support_pct` with one decimal, `votes_for`, `votes_against`) or null.
- `GET /api/companies/{ref}/sec/annual-report?section=`: `cik`, `filing` and per section `name`, `status`, `characters` and `text`, the text only for the section asked for. No stored report: `filing` null, `sections` empty.
- The finder for risk factors moves from `arp/risk_view/section.py` to `arp/ingestion/risk_section.py`, unchanged, so that both features can use it.

## Slice 2: the company page (`risk:normal`)

- A tab **Filings** between Ledger and Transition with two views. **Annual report** (first): the four sections on the left, the text in a scroll window on the right with a search inside the section and "Open at SEC". **All filings**: a filter by kind with counts of the stored list, and all its rows in a scroll window with day, form, what it reports and "Open at SEC". 8-K items are named in words (`5.07` is "Shareholder votes"); below the 8-K of `vote_on_pay` stands "Vote on executive pay: 93.6% for". Below the list: "Since 1 January 2024. List of 27 Dec 2026." from `since` and `as_of`.
- Lines for what is missing. No SEC number: "No SEC filings". SEC number, nothing stored: "No filings stored yet". List stored, no report: "No annual report stored yet". Section `not_found`: "This report has no section of its own for legal proceedings." (with the section's name); `elsewhere`: the short text itself.
- Overview: where no description is stored, "What the company does" shows the first paragraph of the Business section of at least 140 characters that is about the company (not about forward-looking statements, names or the report itself), with "First paragraph of “Business”, 10-K of 25 Feb 2026" and a link to the section. Two cards lead into the tab: "Latest filings" (five newest) and "Annual report" (four sections).
- Overview, Financials: today's rows stay the first view. "Show all 26 figures" opens four groups: Income statement (revenue, gross profit, SG&A, R&D, depreciation, operating income, income tax, net income), Per share (diluted earnings per share, diluted shares), Cash flow (operating, capex, free, investing, financing, dividends, buybacks, stock compensation), Balance sheet (total assets, current assets, cash, goodwill, total liabilities, current liabilities, long-term debt, equity). A figure that is not stored is a dash. The button shows only where at least one figure beyond today's rows is stored.
- The data pack gets the lists of all US companies and the sections of the companies the portfolios hold, from `load-filings` run before packing (arp-demo-data).

## Not included

Summaries of sections, older annual reports, exhibits, full texts of 8-Ks and proxy statements.

## Acceptance

Filings are stand-in answers of SEC as in `sec-company-data`. "Prose" is running text of more than 3,000 characters.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | a 10-K with a table of contents, then Items 1, 1A, 7 and 8 with prose and Item 3 with one sentence | `load-filings --company X --texts`, then `annual-report?section=business` | `business` is `found`; its text begins with the heading of Item 1 in the body, has its last sentence and nothing of Item 1A | holdout |
| AC-2 | as AC-1 | `annual-report` without `section` | four sections, all `found`, `characters` above 0, `text` empty | holdout |
| AC-3 | a 10-K whose Item 7 says only that the discussion is in Exhibit 13 | the same with `section=management_discussion` | `elsewhere`; the text is the heading and that sentence | holdout |
| AC-4 | a 10-K without an Item 3 | the same | `legal_proceedings` is `not_found` with 0 characters | holdout |
| AC-5 | a company with an SEC number and nothing stored | `annual-report`; `filings/stored` | 200, `filing` null, `sections` empty; 200, `as_of` null, `filings` empty | holdout |
| AC-6 | a company without an SEC number | both | 422, "No SEC number (CIK) for <name>" | holdout |
| AC-7 | a stored list, SEC answers 503 | `/sec/filings?form=8-K&item=5.07` | 200 with only the stored 8-Ks that have item 5.07, newest first; `stored_on` is the day of the load, `truncated` true | holdout |
| AC-8 | nothing stored, SEC answers 503 | `/sec/filings` | 503, as before | holdout |
| AC-9 | a stored list; SEC now lists one filing more | `/sec/filings` | the new filing is in the answer, `stored_on` null | holdout |
| AC-10 | SEC lists 150 SC 13G, 100 SC 13D, two forms 4 and one 10-K | `load-filings`, then `filings/stored` | 201 filings: the 200 newest with kind `ownership`, one `annual`, no form 4 | holdout |
| AC-11 | the newest 10-K is stored | `load-filings --texts` a second time | the 10-K's document is not requested again | holdout |
| AC-12 | SEC answers 503 for one of three companies | `load-filings` | two lists are stored, the third is printed with its reason, exit code 1 | holdout |
| AC-13 | a 20-F with Items 3.D, 4, 5 and 6 with prose | `load-filings --texts`, then the report | business, risk factors and management discussion `found`, legal proceedings `not_found` | holdout |
| AC-14 | the risk view of the demo pack's 10-Ks | before and after the move | the same risk factors | unit |
| AC-15 | the demo pack, NVIDIA's page | open Filings, choose Risk factors | the section's text is shown, with the form and day of the report; after a reload the Filings tab is still open | holdout |
| AC-16 | as AC-15 | All filings, then "Events (8-K)" | only rows with form 8-K or 8-K/A, as many as the filter's count says | holdout |
| AC-17 | a company without an SEC number | open Filings | "No SEC filings", no error | holdout |
| AC-18 | NVIDIA's Overview | "Show all 26 figures" | four groups with 26 rows; "Show main figures" goes back | evaluator |
| AC-19 | NVIDIA's Filings tab at 390 px | open both views | the page does not scroll sideways, no text overlaps | evaluator |
| AC-20 | the newest 8-K with item 5.07 states 900 for and 100 against on executive pay, the one before 800 and 200 | `load-filings --texts`, then `filings/stored` | `vote_on_pay` has the newer accession, 90.0, 900 and 100 | holdout |
| AC-21 | as AC-20, loaded; then SEC lists a newer 8-K with item 5.07 on a merger only | `load-filings --texts` again | `vote_on_pay` stays 90.0; the 8-K of 900 and 100 is not requested again | holdout |
| AC-22 | as AC-20 | `load-filings` without `--texts` | `vote_on_pay` is null | holdout |
| AC-23 | a stored list, SEC answers 403 | `/sec/filings` | the stored list with `stored_on`; without a stored list 502, as before | holdout |
| AC-24 | three companies, SEC answers 403 to the second | `load-filings` | "stopped after 1 of 3 companies", exit code 1, the first list is stored | holdout |
| AC-25 | a 10-K and a newer 10-K/A | `load-filings --texts` | `filing` is the 10-K | holdout |
| AC-26 | a 40-F | the same | four sections `not_found` | holdout |
| AC-27 | filings of 2024-12-30 and 2025-01-02 | `load-filings --since 2025-01-01` | one filing, `since` is 2025-01-01 | holdout |
| AC-28 | as AC-15 | search a word that occurs in the section | the word is marked, "1 of n" stands beside the field | evaluator |
| AC-29 | NVIDIA's Overview, no stored description | open it | the first paragraph of Business with its source line; the link opens the section | evaluator |
| AC-30 | as AC-15 | All filings | the 8-K of the last annual meeting reads "Shareholder votes" and "Vote on executive pay: 93.6% for" | evaluator |

Must not change: `/sec/filings` while SEC answers (AC-9), the risk view (AC-14), and Overview, Ledger, Transition and Stewardship of a company without SEC data.
