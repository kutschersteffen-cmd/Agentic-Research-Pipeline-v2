# Agent answers export to Word, PowerPoint, Excel and PDF with readable numbers and every table

Status: Approved (self-approved 2026-12-20 after two spec-critic rounds, under the owner's standing overnight rule)
Slug: `answer-export`
Risk: `risk:normal` (new read-only export endpoints, no schema change).
Size: `M`, two PRs (slice 1 backend, slice 2 Ask-panel buttons).
Source: agent check of v2 main d9f902a7 on 2026-12-20 (`/mnt/project-files/agent-check-2026-12-20/BERICHT.md`,
export section). The owner asked that agent answers "can be provided as ppt, pdf, etc".

## Summary

An Ask-panel answer (an agent turn) can today be copied, printed from the browser, saved as CSV, or downloaded as Word
(`POST /api/agent/turns/export-docx`). There is no PowerPoint, Excel or server-made PDF. The Word file also has gaps:
raw floats (`11.765069175883152`), top-level figures dropped (the DAX answer's `combined_weight_pct`), only the first
table (a theme answer shows its activities, not its exposures), company UUIDs instead of names, and a "Check Figures"
warning when the narrative states a fraction as a percent (`8.94%` for `0.0894`). This spec builds one answer model
(figures, tables, formatted values, company names) that the Word, PowerPoint, Excel and PDF exports all use. It also adds
the three new formats behind one endpoint, buttons for them in the Ask panel, and a percent rule in the narrative check.
Present decks already export PPTX and PDF and are not changed.

## What changes

### Slice 1 (backend)

1. **One answer model.** A new module `backend/arp/agent/answer_export.py` holds three pure functions:
   - `format_value(key, value) -> str`: `None` → `—`; a bool → `Yes`/`No`; a str as it is; an int as it is when
     its absolute value is below 10000, else with thousands commas (`141008450` → `141,008,450`); a float with absolute
     value ≥ 1000 → thousands commas, no decimals (`53242042.0` → `53,242,042`); 1 ≤ |v| < 1000 → 2 decimals
     (`11.765069175883152` → `11.77`); 0 < |v| < 1 → 4 significant digits (`0.0894479562067889` → `0.08945`,
     `f"{v:.4g}"`, so `0.5` → `0.5`); `0.0` → `0`; a dict or list → `…`. When `key` ends with `_pct` and the value is
     an int or float, ` %` is appended (`11.77 %`); a `None` stays `—`.
   - `answer_figures(result) -> list[tuple[str, str, Any]]`, entries `(key, label, value)`: the scalars of `result["summary"]` or else
     `result["portfolio_coverage"]` (today's KPI rule), then the top-level keys of a dict `result` whose value is a str,
     int, float or bool, skipping `None` values, `answer_text`, and keys that end with `_id`. Labels are `_pretty(key)`
     (`combined_weight_pct` → `Combined Weight Pct`). At most 8, in that order. Values stay raw; each format shows
     `format_value(key, value)` with the raw key.
   - `answer_tables(result, names) -> list[tuple[str, list[dict]]]`: a list `result` of 1 or more dicts is one table
     titled `Result`. For a dict `result`, every top-level key whose value is a list of 1 or more dicts becomes a table
     titled `_pretty(key)`, in key order. A table's columns are the keys of its first row, in order (as today). In each
     table, a column `company_id`, or a column whose name ends with
     `_company_id`, is changed this way: if the column is `company_id` and the table also has a `name` or
     `company_name` column, it is dropped; a column that would be renamed to a name the table already has is dropped
     too (the model's own name column stays); otherwise it is renamed without `_id` (`largest_holding_company_id` →
     `largest_holding_company`, `company_id` → `company`) and keeps its position. Each value becomes `names[value]`,
     or stays as given when `names` has no entry. `names` maps company UUID strings to `companies.name`.
     `company_names(result) -> dict[str, str]` reads them from Postgres in one query, for every value in such columns
     that parses as a UUID (any other value is not looked up and stays as given). With no such value it returns `{}`
     without opening a connection. `render_turn_docx` and the xlsx, pptx and pdf builders call `company_names(result)`
     themselves, so `/turns/export-docx` shows names too.
2. **Word uses the answer model.** `render_turn_docx` shows the figures as its KPI strip, formatted with
   `format_value`. It shows every table from `answer_tables` (at most 5), each under a bold heading with its title,
   each with at most 100 rows and 8 columns as today, headers `_pretty(column)` as today, and cells formatted with
   `format_value(column, value)`. The
   disclosure guard, title, badges, narrative and footer stay as they are.
3. **New formats behind one endpoint.** `POST /api/agent/turns/export/{fmt}`, `fmt` a path parameter typed
   `Literal["docx", "xlsx", "pptx", "pdf"]` (any other value answers 422), takes the same body as `/turns/export-docx` (`question`, `route`, `skill`, `capability`, `reason`, `narrative`,
   `narrative_unverified`, `result`, `allow_blocked`). It runs the same disclosure guard (422 with the same body), and
   answers the file with `Content-Disposition: attachment; filename="arp-answer.<fmt>"`. It lives in a new router
   module `backend/arp/api/routers/agent_export.py`, registered in `arp/api/main.py` with the same `authorize`
   dependency, so `api/routers/agent.py` (open PR #747) is not touched. `/turns/export-docx` stays as it is and
   returns the same document as `/turns/export/docx`.
   - **xlsx** (openpyxl, a core dependency): sheet `Answer` with A1 = the question (without its `[Output format: …]`
     tail, as in Word), A2 = `Exported <YYYY-MM-DD>`. From row 4 come the figures as `label | value` rows, then one
     empty row, then the narrative (else `result.answer_text`) one line per row. Then one sheet per table, named by its
     title cut to 31 characters (a name already taken, `Answer` included, gets ` (2)`, ` (3)`, … within the 31): every
     table, no cap, all rows. Row 1 holds the raw column keys in bold and is frozen (`freeze_panes` `A2`); then the
     rows with company names as in item 1. Numbers stay numbers, not text, and floats with an absolute value of 1 or
     more (or 0) get the number format `#,##0.00`, a smaller float the format `General`, so a fraction keeps its digits;
     a dict or list cell holds `…`.
   - **pptx** (python-pptx, extra `reporting`), 16:9. Slide 1 has the question as title and `ARP answer · <YYYY-MM-DD>`
     as subtitle. Slide 1 uses the default template's `Title Slide` layout (title in `slide.shapes.title`, subtitle in
     `placeholders[1]`); every other slide uses `Title Only`, its title in `slide.shapes.title`. Slide 2, only when there are figures or a narrative (else `result.answer_text`), is titled
     `Key figures`: one `label: value` line per figure (value through `format_value`), then the first 12 non-empty
     lines of the narrative (else `answer_text`), with `**` and `` ` `` markers removed as in Word. Then one slide per
     table (at most 5), titled with the table title, holding a native table of the first 12 rows and 6 columns: header
     cells the raw column keys, cells formatted with `format_value`.
     When the table has more rows, a line `Showing first 12 of <n> rows.` follows. All text stays editable.
   - **pdf** (Chromium, extra `reporting`): A4 portrait. It holds the same content as the Word file (title, date,
     figures, narrative, at most 5 tables with at most 100 rows and 8 columns and `_pretty` headers, footer with route
     and capability), text selectable. The HTML is built by `answer_html(payload, names)` in `answer_export.py`. A new
     `arp.reporting.browser.print_a4_pdf(html) -> bytes` prints it (A4, portrait, backgrounds). The router calls it, so
     `arp.agent` gains no import of `arp.reporting` for this. A missing Playwright or Chromium raises
     `BrowserUnavailable` as today, and the app's `NotConfigured` handler answers 503 with that message.
   - Without python-pptx, `pptx` answers 503 with detail
     `PowerPoint export needs the reporting extra: pip install 'arp[reporting]'`.
4. **Percent figures verify against fractions.** In `arp/agent/narrative_check.unverified_numbers`, a number directly
   followed by `%` (one optional space between them) is also verified when some payload number rounded to 4 decimals
   equals the number divided by 100, rounded to 4 decimals (`8.94%` against `0.0894479…`). Every other rule stays.

Slice 1's PR body says `Rows: AC-1–AC-33, AC-30a, AC-36b–AC-36g` and adds AC-34, AC-35 and AC-36a to
`.github/holdout_known_failures.txt`; slice 2's PR says `Rows: AC-34, AC-35, AC-35a, AC-36, AC-36a` and takes those
three off the list.

### Slice 2 (Ask panel)

5. **Buttons.** The export row of an answer (`frontend/src/components/TurnCard.tsx`, next to `Word (.docx)`) gains
   buttons `PowerPoint (.pptx)`, `Excel (.xlsx)` and `PDF (.pdf)`. Each downloads from `/api/agent/turns/export/<fmt>` with
   the body `downloadTurnDocx` sends today, as `arp-answer-<first 8 characters of turn_id>.<fmt>`, through a new
   `downloadTurnFile(turn, fmt)` in `frontend/src/lib/turnExport.ts`. They are disabled with the same title as
   `Word (.docx)` when the disclosure scan blocks. While a download runs, the clicked button keeps its label, shows the loading wheel and all
   four file buttons (Word included) are disabled; the others keep their labels. An error shows in the same place as a
   Word export error. `Copy brief`, `Print / PDF` and `Export CSV` stay as they are. `TurnCard.tsx` is in open PR #747:
   slice 2 starts after #747 merges.

## Non-goals

- Present decks, run exports (`export.xlsx`, `export.csv`) and the house-deck renderer: unchanged.
- Charts in the answer exports.
- Exporting a whole thread (several turns) in one file.
- Translating labels (exports stay English, like the app).

## Defaults chosen (no owner question)

- Every table is exported, not a guessed "main" one: no capability-specific rules to keep in sync.
- The first 12 rows on a slide and 100 rows in Word and PDF; the full table is in Excel.
- Company UUIDs show as names, because a reader can't use a UUID; an unknown UUID stays visible as it is.
- The endpoint takes the turn's payload as the body, as `/turns/export-docx` does. Reading a stored turn by id
  would change `agent.py`, which #747 owns.

## Acceptance

"Export `<fmt>` of P" = `POST /api/agent/turns/export/<fmt>` with body P, as user `approver1`, on the app started by
`backend/scripts/e2e_stack.sh up`. Holdout rows need no demo pack: where a row needs a company name, its Given names the
`companies` row the test inserts (through `ARP_POSTGRES_DSN`). The browser rows use the stand-in model
(`ARP_STANDINS_DIR`). DAX = this payload:
`{question: "Top 10 holdings of the DAX", route: "code", narrative: "SAP is the largest holding at 11.77%.",
result: {top10: [{name: "SAP", rank: 1, company_id: "f71d8024-e24e-4e9b-907f-db474168f458", weight_pct: 11.765069175883152}],
portfolio: "DAX", portfolio_id: "portfolio_dax", combined_weight_pct: 64.95}}`.
QUANT = `{question: "Largest holding per sector", route: "code", result: [{sector: "Financials",
largest_holding_company_id: "a93ff1d7-94cd-4aa1-abf6-f74a4361ce76", largest_holding_share_of_sector: 0.0894479562067889,
sector_weight_pct: 24.090954602182702}]}`.
THEME = `{question: "Electrolyser makers", route: "read", capability: "query_themes", result: {taxonomy: {taxonomy_id: "t"},
activities: [{activity_id: "a1", name: "Electrolyser making"}], exposures: [{company_id: "7c3df530-407b-468c-9459-b0957ddeb6c8",
company_name: "RWE AG", share: 0.5}, {company_id: "00000000-0000-4000-8000-000000000001", company_name: "X", share: 0.25}]}}`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | — | `format_value("weight_pct", 11.765069175883152)` | `11.77 %` | unit |
| AC-2 | — | `format_value("value", 53242042.0)` | `53,242,042` | unit |
| AC-3 | — | `format_value("share", 0.0894479562067889)` | `0.08945` | unit |
| AC-4 | — | `format_value("year", 2024)`; `format_value("count", 141008450)` | `2024`; `141,008,450` | unit |
| AC-5 | — | `format_value("x", None)`; `format_value("x", True)`; `format_value("x", 0.0)` | `—`; `Yes`; `0` | unit |
| AC-6 | The DAX payload's `result` | `answer_figures(result)` | `[("portfolio", "Portfolio", "DAX"), ("combined_weight_pct", "Combined Weight Pct", 64.95)]` | unit |
| AC-7 | The THEME payload's `result` | `answer_tables(result, {})` | titles `["Activities", "Exposures"]`; the `Exposures` table's columns are `company_name`, `share` | unit |
| AC-8 | The QUANT payload's `result`, `names` = `{"a93ff1d7-94cd-4aa1-abf6-f74a4361ce76": "HSBC HOLDINGS PLC"}` | `answer_tables(result, names)` | one table `Result`; columns `sector`, `largest_holding_company`, `largest_holding_share_of_sector`, `sector_weight_pct`; `largest_holding_company` = `HSBC HOLDINGS PLC` | unit |
| AC-9 | The QUANT payload's `result` with an unknown UUID `00000000-0000-4000-8000-000000000002` in `largest_holding_company_id`, `names` = `{}` | `answer_tables(result, names)` | `largest_holding_company` = `00000000-0000-4000-8000-000000000002` | unit |
| AC-10 | — | Export `xlsx` of DAX | 200; `Content-Disposition` contains `filename="arp-answer.xlsx"`; the file opens with openpyxl; sheet names `["Answer", "Top10"]` | holdout |
| AC-11 | as AC-10 | as AC-10 | sheet `Answer`: A1 = `Top 10 holdings of the DAX`; rows from 4 hold `Portfolio` / `DAX` and `Combined Weight Pct` / `64.95` (a number cell) | holdout |
| AC-12 | as AC-10 | as AC-10 | sheet `Top10`: header row `name`, `rank`, `weight_pct` (the `company_id` column is dropped, the table has `name`); row 2 = `SAP`, `1`, `11.765069175883152` as a number cell with number format `#,##0.00` | holdout |
| AC-13 | A `companies` row `a93ff1d7-94cd-4aa1-abf6-f74a4361ce76` named `HSBC HOLDINGS PLC` | Export `xlsx` of QUANT | sheet `Result` has header `sector`, `largest_holding_company`, `largest_holding_share_of_sector`, `sector_weight_pct` and row 2 column B = `HSBC HOLDINGS PLC` | holdout |
| AC-14 | — | Export `xlsx` of THEME | sheet names `["Answer", "Activities", "Exposures"]`; `Exposures` row 3 column A = `X` | holdout |
| AC-15 | — | Export `pptx` of DAX | 200; the file opens with python-pptx; 3 slides; slide 1 `slide.shapes.title.text` = `Top 10 holdings of the DAX`; slide 2 `slide.shapes.title.text` = `Key figures` | holdout |
| AC-16 | as AC-15 | as AC-15 | slide 2's text contains `Combined Weight Pct: 64.95 %` and `SAP is the largest holding at 11.77%.` | holdout |
| AC-17 | as AC-15 | as AC-15 | slide 3 `slide.shapes.title.text` = `Top10`; its table's header cells `name`, `rank`, `weight_pct`; row 1 cells `SAP`, `1`, `11.77 %` | holdout |
| AC-18 | A payload like DAX whose `top10` has 15 rows | Export `pptx` | slide 3's table has 13 rows (header + 12); slide 3's text contains `Showing first 12 of 15 rows.` | holdout |
| AC-19 | — | Export `pptx` of THEME | 3 slides (no figures, no narrative, so no `Key figures` slide); slides 2 and 3 have `slide.shapes.title.text` `Activities` and `Exposures` | holdout |
| AC-20 | — | Export `pdf` of DAX | 200; `Content-Type` `application/pdf`; pypdf reads 1 or more pages; page 1 is A4 portrait (595 × 842 pt, ±2) | holdout |
| AC-21 | as AC-20 | as AC-20 | the text pypdf extracts, with every whitespace run (U+00A0 included) turned into one space, contains `Top 10 holdings of the DAX`, `Combined Weight Pct`, `64.95 %`, `SAP` and `11.77 %` | holdout |
| AC-22 | — | Export `pdf` of THEME | the extracted text contains `Activities`, `Exposures` and `RWE AG` | holdout |
| AC-23 | — | Export `docx` of DAX | python-docx reads it; the first table (KPI strip) holds `Portfolio`, `DAX`, `Combined Weight Pct`, `64.95 %` | holdout |
| AC-24 | as AC-23 | as AC-23 | the data table's header cells are `Name`, `Rank`, `Weight Pct`; its row 1 is `SAP`, `1`, `11.77 %` | holdout |
| AC-25 | — | Export `docx` of THEME | the document has 2 data tables; a paragraph `Exposures` comes right before the second | holdout |
| AC-26 | as AC-13 | Export `docx` of QUANT | the data table's row 1 holds `HSBC HOLDINGS PLC` and `0.08945` | holdout |
| AC-27 | — | `POST /api/agent/turns/export-docx` with DAX | 200; the same document text as AC-23/AC-24 (regression: the old path still works) | holdout |
| AC-28 | DAX with `narrative` `"Our engagement caused the company to adopt targets."` (a BLOCK phrase of the disclosure guard) | Export `xlsx`, `pptx`, `pdf`, each | 422; body `detail.message` starts with `Public disclosure language guard blocked export:` | holdout |
| AC-29 | — | `POST /api/agent/turns/export/csv` with DAX | 422 (an `fmt` outside docx, xlsx, pptx, pdf) | holdout |
| AC-30 | App without python-pptx installed (monkeypatched import) | Export `pptx` of DAX via the test client | 503; `detail` = `PowerPoint export needs the reporting extra: pip install 'arp[reporting]'` | unit |
| AC-30a | `print_a4_pdf` monkeypatched to raise `BrowserUnavailable("x")` | Export `pdf` of DAX via the test client | 503; `detail` = `x` | unit |
| AC-31 | — | `unverified_numbers("In Financials the largest holding is 8.94% of the sector.", [{"share": 0.0894479562067889}])` | `[]` | unit |
| AC-32 | — | `unverified_numbers("It is 8.94 of the sector.", [{"share": 0.0894479562067889}])` | `[8.94]` (regression: no `%`, no fraction match) | unit |
| AC-33 | — | `unverified_numbers("SAP is 11.77%.", {"weight_pct": 11.765069175883152})` | `[]` (regression) | unit |
| AC-34 | Stand-in routing `{route: read, capability: describe_ontology, args: {}}` | in the browser, open `#/`, ask `What does the ontology hold?` in the Ask panel, wait for the answer, click the button named exactly `Excel (.xlsx)` | a download starts named `arp-answer-<first 8 chars of the turn id>.xlsx` and opens with openpyxl; after a page reload the answer is still listed with the button `Excel (.xlsx)` | holdout |
| AC-35 | as AC-34 | click the buttons named exactly `PowerPoint (.pptx)`, then `PDF (.pdf)` | downloads named `arp-answer-<8 chars>.pptx` and `arp-answer-<8 chars>.pdf` | holdout |
| AC-35a | `TurnCard` rendered with a turn, `fetch` for `/api/agent/turns/export/xlsx` pending | click `Excel (.xlsx)` | that button keeps its label and has `aria-busy="true"`; `Word (.docx)`, `PowerPoint (.pptx)` and `PDF (.pdf)` are disabled with their labels unchanged | unit |
| AC-36 | `TurnCard` rendered with a turn whose `narrative` is the AC-28 phrase | render | `PowerPoint (.pptx)`, `Excel (.xlsx)` and `PDF (.pdf)` are disabled and have the same `title` as `Word (.docx)` | unit |
| AC-36a | as AC-34 | after slice 2 | `Word (.docx)` still downloads `arp-brief-<8 chars>.docx`; `Copy brief`, `Print / PDF` and `Export CSV` are shown (regression) | holdout |
| AC-36b | — | Export `pptx` of DAX | `slide_width` 12192000 and `slide_height` 6858000 (16:9); slide 1 `placeholders[1].text` = `ARP answer · <today, YYYY-MM-DD>` | holdout |
| AC-36c | — | Export `xlsx` of DAX | sheet `Answer` A2 = `Exported <today, YYYY-MM-DD>`; sheet `Top10` has `freeze_panes` `A2` and A1 bold | holdout |
| AC-36d | A payload like DAX whose `result` has 6 list-of-dict keys `t1`…`t6`, 1 row each, and no scalar keys and no narrative | Export `docx`, `pptx` and `xlsx` | Word has 5 data tables (`T1`…`T5`); the deck has 6 slides (title + 5 tables); the workbook has 7 sheets (`Answer`, `T1`…`T6`) | holdout |
| AC-36e | A dict `result` with 10 scalar keys `k0`…`k9` | `answer_figures(result)` | 8 entries, keys `k0` … `k7`, labels `K0` … `K7` | unit |
| AC-36f | — | `format_value("share", 0.5)`; `format_value("weight_pct", None)`; `format_value("x", {"a": 1})` | `0.5`; `—`; `…` | unit |
| AC-36g | A table with `company_id` `"NUE"`, no `companies` row for it | `company_names(result)`; `answer_tables(result, {})` | `{}`, no error; the table's `company` column shows `NUE` | unit |
| AC-37 | A real model (`ARP_STANDINS_DIR` unset, model key set); demo pack | Ask `What are the top 10 holdings of the DAX?`, then export xlsx, pptx and pdf | each file opens in its app (Excel, PowerPoint, a PDF viewer); the figures match the answer shown in the panel; no UUID appears where a company name is known | evaluator |

Must not change: `/turns/export-docx` (AC-27); the disclosure guard (AC-28); numbers without `%` in the narrative check
(AC-32, AC-33); Present and run exports (non-goal, no row needed beyond their existing specs).
