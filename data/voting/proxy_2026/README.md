# 2026 proxy statements (DEF 14A) of Kinder Morgan and Nucor

Demo data of the voting recommendations (spec `stewardiq-stewardos`, slice 2). Both companies' 2026 annual meetings have
our own votes in `own_votes/` (files for `backend/scripts/ingest_vds.py --years 2026 --customer-id 1`: two meetings, 23
items, no reasons), and the votes of an index fund in `../npx_urth/urth_npx_2026-06-30.csv`. `arp voting load-demo
data/voting/proxy_2026/` attaches the facts below to our own meetings, or to the index fund's in a database without them;
`backend/scripts/e2e_stack.sh up` loads all three.

| File in `documents/` | Company, meeting | EDGAR URL | SHA-256 |
|---|---|---|---|
| `kmi-def14a-2026.htm` | Kinder Morgan, Inc. (CIK 1506307), 2026-05-13 | https://www.sec.gov/Archives/edgar/data/1506307/000150630726000024/kmi-20260401.htm | `8873ca2b6b7cc1679002b506d677863c307cd4dba011dece89b8943bd528bd94` |
| `nucor-def14a-2026.htm` | Nucor Corporation (CIK 73309), 2026-05-14 | https://www.sec.gov/Archives/edgar/data/73309/000119312526127739/d21430ddef14a.htm | `f93d1cf3ffe589e6c6736a3192738739d4929e89a42b232a292e0131568c9e1f` |

The files are as downloaded from EDGAR on 2026-12-13, unchanged.

- `documents.json`: company, ISIN, CIK, title, form, filing date and URL of each file.
- `facts.json`: the governance facts the voting checks use (89), each with its document, page and a verbatim quote.
  They were read from the two statements by hand, not by the extraction pipeline (no model was available when the
  file was made). A value that is computed says so in its fact key's definition: `board_independence_pct` is
  independent directors over all nominees, `auditor_tenure_years` is 2026 minus the year since which the firm has
  served, `non_audit_fees` is audit-related, tax and all other fees together, `mandates` counts the company's own
  board plus the other public boards the statement lists. Fee facts carry `fiscal_period` FY2025. `attendance_pct` is 75, the floor both statements give ("at least 75%"): it
  is a lower bound, not the measured attendance. `roles` with an empty `value_text` says the director holds none of
  the four roles. `women_on_board_pct` is given for Nucor only (3 of the 8 nominees, from the gender row of its skills
  matrix); Kinder Morgan states only a combined gender and minority share.
  `page` is the number of the page of the HTML file: pages are counted at the `page-break-before/after: always`
  markers of the file, not by the printed page numbers.
- Quotes have to be found in the text of the document (`is_grounded`); `arp voting load-demo` marks the fact
  `grounded` only then. A test checks that all of them are.
- `committees.json`: the committee that answers for the environment at each company, with its chair and a verbatim quote of the
  statement (Kinder Morgan: EHS Committee, chair Robert F. Vagt; Nucor: Governance and Nominating Committee, chair
  Christopher J. Kearney). Entered by hand, like `facts.json`; the quote has to stand in the document, as when an analyst enters it.
- `figures.json`: what loading the filings reads from the SEC, for a corporate environment without access: CEO pay and the value of $100
  invested in the company and its peer group for five years (the tags of the statement's own pay-versus-performance table, so a test
  can read them again), and revenue, operating income and net income of 2025 plus the revenue of the first quarter of 2026 (SEC company
  facts, read on 2026-12-24). A value the SEC does not tag is `null` (Nucor: operating income). `evidence` gives the page and the quote
  of the three newest-year values that become facts. `arp voting load-demo` stores both files once.
