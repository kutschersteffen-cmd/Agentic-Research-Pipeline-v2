# Export for every output of the agent

Status: approved (owner, 2026-12-28: "wir müssen generell einen Export der agentenergebnisse sicherstellen. Über alle agenten Funktionen und outputs hinweg.")
Slug: agent-exports

## What is built and for whom

An analyst can take every result of the agent out of ARP as a file, in the look of the app. Answers, reports, their audit
trail, Argus project results and Theme Lab results already had files. This closes the gaps: research plans, calculations
nobody has accepted yet, chats that a viewer may only read, and the results of the runs the agent starts.

## Decisions

- **Runs** of the five types with a table of results (extraction, theme, transition plan, transition barrier refresh,
  document discovery) get Excel, Word and PDF next to the CSV. Word and PDF show the columns a reader needs first, Excel
  shows every column. No PowerPoint: slides show at most 12 rows, a run has hundreds.
- Runs without a table of results show no file link. Before, the CSV of such a run was empty.
- **A file never claims a check nobody made.** The badge "Numbers Verified" is left out for runs, plans and calculations
  that are not accepted. A calculation that is not accepted says so in its first line.
- An extraction run shows a value only once a person has accepted it, as its CSV does. The file says so.
- Files of plans, calculations and answers use the existing route `POST /api/agent/turns/export/{fmt}`, with the new
  field `checked` (default true). Files of runs use the new route `GET /api/runs/{run_id}/export/{fmt}`.

## Non-goals

No change to the project report, the audit trail or the Theme Lab export. No scheduled or e-mailed exports.

## Acceptance

| ID | Given | When | Then | Check |
|---|---|---|---|---|
| AC-1 | a discovery run with 1 document of RWE AG | `GET /api/runs/{id}/export/docx` | 200; the file has the title "Document discovery", "1 of 1 done" and the document's URL | unit |
| AC-2 | the same run | the Word file is read | it does not say "Numbers Verified" | unit |
| AC-3 | the same run | `GET /api/runs/{id}/export/xlsx` | the workbook also has the columns `homepage_used` and `local_path` | unit |
| AC-4 | a run without results, a run of type `emerging_themes`, an unknown run | `GET .../export/docx` | 404 with "This run has no results yet", "This kind of run has no table of results", "Run not found" | unit |
| AC-5 | any run | `GET .../export/pptx` | 422 | unit |
| AC-6 | a draft plan is open | Export, Word | the file has each step with its settings and the state "Planned", and says "Nobody has approved this plan yet." | unit |
| AC-7 | a plan that ran | Export | the file names the approver and the run of each step | unit |
| AC-8 | a finished calculation nobody has accepted | Export, Word | the text starts with "Not accepted." and the file does not say "Numbers Verified" | unit |
| AC-9 | a viewer has a chat open | Export, Word | the file is saved; the viewer still cannot ask | unit |
| AC-10 | Run History, a finished extraction run is selected | the panel's Run tab is read | it has the links Excel, Word, PDF and CSV | unit |
| AC-11 | Run History, an `emerging_themes` run is selected | the panel's Run tab is read | it has no file link | unit |
| AC-12 | an answer whose figures were checked (must not change) | Export, Word | the file still says "Numbers Verified" | unit |
