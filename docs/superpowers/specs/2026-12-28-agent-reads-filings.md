# Agent ARP reads annual reports and SEC filings

Spec: `agent-reads-filings` · Date: 2026-12-28 · Status: in build. Asked for by the owner on 2026-12-28: "Stelle sicher dass er die
verschiedenen Tätigkeiten eines research Analysten ausführen kann" (first gap found: the agent could not read reports ARP already holds).

Builds on `sec-filings` (the stored sections and filing lists) and `agent-layer-parity` (the Ask loop and its figure check).

## Goal

A question about why, how or what a US-listed company reports is answered from the filing's own words, from any page and for several
companies at once. ARP holds four sections of 740 annual reports and the filing lists of 4,151 companies; Ask could read neither.

## Design

1. `arp/domains/data_hub/filing_reads.py`, two reads in the `router` lane (Ask and MCP), on what `sec_library` keeps. SEC is not asked.
2. `read_annual_report`: `company_ids` (1 to 10), `query` or `section` or both, `limit` passages per company. A passage is a group of whole
   paragraphs of about 1,200 characters. Passages rank by the query words they hold, a rare word counting more. No model, no index.
   A section without a query gives its headings: in the risk factors, one line per risk.
3. `list_filings`: `company_ids`, `kinds`, `filed_from`, `limit`. An 8-K says in words what it reports.
4. `notes` name every company and section ARP holds no text for, so that a missing text is not read as "the company says nothing".
5. Screen: with a written answer the passages stand under Sources, each with its words and a link to SEC, not as a table in the answer.

## Not included

Older annual reports, 10-Q and 8-K texts, companies outside the US, a search over all reports at once, code mode.

## Acceptance

Data: the demo pack for `evaluator` rows.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | a report whose risk factors name "$31 million" of copper tariffs in one of 40 paragraphs, and a company without a report | `read_annual_report` for both, query "cost of copper tariffs" | the first row holds "$31 million" with section, form and SEC address; `notes` is "Beta AG: ARP holds no annual report text" | unit |
| AC-2 | the same report | `section` risk_factors without a query | one row with the three headings, one per line | unit |
| AC-3 | the same report | a query no passage holds; a section stored as a mere pointer; neither query nor section | "no passage holds these words"; "ARP holds no text of this section"; the read is refused and goes back to the model | unit |
| AC-4 | two 8-Ks and a proxy statement, one 8-K from 2025 | `list_filings` with kinds event from 2026-01-01 | one row, `about` "results"; `notes` names the day of the list | unit |
| AC-5 | an answer that quotes a passage | open Sources | the source shows company, section, form, date and the passage, and "Open the document" leads to SEC | unit |
| AC-6 | the running API | `GET /api/capabilities` | 27 entries; `list_filings` and `read_annual_report` are reads in lane `router` | unit |
| AC-7 | a model or stand-in that calls the read for Microsoft with query "why did cloud revenue grow Azure" | ask, then reload | the answer keeps "41 %", which stands in the passage; no table of passages in the answer | evaluator |

Must not change: `search_sections`, the documents route and the company page.

Supersedes in `agent-turn-router`: AC-1, the list of capabilities (25 entries, now 27).
