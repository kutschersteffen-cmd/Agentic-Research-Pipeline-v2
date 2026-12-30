# UK Stewardship Code report: one document, written from our own sources

Status: Approved 2026-12-30. The owner approved the clickable prototype and the build on the RFP engine ("Ja, so bauen", 30 Dec 2026) and that companies are named at key votes ("Ja, bei Abstimmungen"). The acceptance table is released by the writing thread under the owner's standing rule for decisions; the owner has not read this file.
Slug: `uk-stewardship-report`
Risk: every slice is `risk:normal`. No Alembic revision, no new dependency; all new state is in `app_documents`.
Size: `L`, five slices, one PR each, in this order. Each PR says `Spec: uk-stewardship-report` and has a `Rows:` line with single ids.
Prototype: https://claude.ai/artifact/7mKpwpiwr1bgEZQ9P2fNjb. It fixes look, order and wording; this spec wins where they differ. Its 2025 report, notes and engagement figures are invented and must not appear in the app or the demo pack.
Builds on `engagement-desk` slice 8 (reports), `rfp-live-figures` and `rfp-approved-answers-first`. The other report kinds do not change.

## Summary

The stewardship team writes its yearly report under the UK Stewardship Code 2026 in ARP as one document. ARP keeps what has not changed since the last report, drafts the rest from the team's own documents, approved answers and records, shows last year's answer beside each text, and points out contradictions, risky environmental claims and forbidden words with a better wording. A person checks every text; the governing body signs. The same content gives two sets of slides.

## Decisions

1. **One document.** Policy and context (A to E) and activities and outcomes (Principles 1 to 6) are one report with one state, one approval, one file.
2. **The person decides the rhythm.** Every part is `yearly` or `on_change`; ARP proposes, a person switches.
3. **Nothing is invented.** A drafted text passes the checks of `arp.rfp.draft` (quotes grounded, numbers from sources or records, second model). Without a source the part stays open.
4. **The last report is never a source for this year's facts.** It is copied word for word (`on_change`), or given to the model as a style reference only (`yearly`).
5. **ARP never overwrites a text a person wrote or checked.**
6. **Its own documents.** Reference documents of the report are stored apart from the RFP documents, because an activity note must not become an answer to an investor. The RFP's approved answers and active reference documents are read as sources, never changed.
7. **No model is needed** to write, check by rule, send, approve, sign or download a report.

## Slice 1: the document

`report_document.SECTIONS["uk_code"]` becomes this list. "Record" texts are written by code and follow the record until a person writes something else, as `principle_3` does today. "Person" parts are never drafted by a model.

| Section | Parts: key, title | Rhythm | Filled by |
|---|---|---|---|
| `intro` Introduction | `glance` The year at a glance | yearly | record |
| | `assets` Assets under management | yearly | person |
| | `ai_use` How AI was used | yearly | record |
| `a` A: Organisation, beliefs and approach | `approach` Approach and beliefs; `clients` Clients | on_change | |
| `b` B: Governance and resources | `responsible` Who is responsible; `people` People and systems | on_change | |
| `c` C: Policies, processes and review | `policies` Policies and their review; `escalation` Escalation | on_change | |
| `d` D: Conflicts of interest | `conflicts` How conflicts are managed | on_change | |
| | `conflict_case` Example of the year | yearly | |
| `e` E: Dialogue with clients | `client_information` How clients are informed | on_change | |
| | `client_views` What clients asked for | yearly | |
| `p1` Principle 1: Stewardship and investment | `principle_1` How themes are chosen | on_change | |
| | `investment_decision` Example of an investment decision | yearly | |
| `p2` Principle 2: Market-wide and systemic risks | `principle_2` Position on these risks | on_change | |
| | `initiatives` Work with policy makers and initiatives | yearly | |
| `p3` Principle 3: Engagement | `engagement_process` How companies and topics are chosen | on_change | |
| | `principle_3` The year in numbers | yearly | record |
| `p4` Principle 4: Rights and responsibilities | `principle_4` How we voted | yearly | record |
| | `no_vote` When we do not vote | on_change | |
| | `eligible` Share of all possible votes | yearly | record once `eligible_items` is set, else person |
| | `key_votes` Results of the key votes | yearly | person |
| `p5` Principle 5: External managers | `principle_5` Use of external managers | on_change | |
| `p6` Principle 6: Service providers | `principle_6` Use of service providers | on_change | |
| | `provider_quality` How their quality was checked | yearly | |

`short` of the sections, in order: `Introduction`, `A Organisation`, `B Governance`, `C Policies`, `D Conflicts`, `E Clients`, `1 Investment`, `2 Market-wide risks`, `3 Engagement`, `4 Voting rights`, `5 External managers`, `6 Service providers`.

Every part has a question that asks for its content; the order above is the order everywhere. The old keys `principle_1` to `principle_6` stay, so stored drafts keep their texts; a sent or approved report shows what it was frozen with and nothing else, so `Frozen` also keeps `code`. A report frozen before this change shows its six old titles and texts; its `code` is null, it has no signature step (422 `This report was approved before reports were signed.`) and is still a source of last texts.

**Record texts**, `Y` the report's year, own votes only (`source` `vds`), whole numbers with thousands separators, shares with one decimal:
- `principle_4`: `In Y we voted at <meetings> shareholder meetings on <voted> items. We voted against management on <against> items (<against/voted>%).` and, when there are shareholder proposals, ` We supported <for> of <voted> shareholder proposals.` No votes: `No votes are recorded for Y.`
- `eligible`: `We voted on <voted> of the <eligible_items> items we could have voted on (<share>%).`; open again when later votes make `voted` larger than `eligible_items`
- `glance`: `In Y we voted on <voted> items at <meetings> shareholder meetings and held <engagements> engagements with <entities> companies.`; without votes only the second half (`In Y we held …`), without engagements only the first, without both `No votes and no engagements are recorded for Y.` One is singular (`1 engagement with 1 company`).
- `ai_use`, `n` the parts whose text began as a draft by ARP, also after edits and when it is kept or taken over from the last report, until a person empties it: `n` = 0: `No text of this report was drafted with AI.`; else `ARP, the software of our stewardship team, drafted <n> of <m> texts of this report from our own records and documents. A person checked every one of them.`, `m` the number of parts; the second sentence only when no text is unchecked.

**Text of a part:** what is stored for it; else its record text; else, with rhythm `on_change`, its last text; else empty. A part without text is an open point with its question. Switching the rhythm never deletes a stored text. A part filled by the record is always `yearly` and never takes its last text, because last year's figures are not this year's; a rhythm for it: 422 `<title> follows the record, so it is written every year.`

**Last texts.** When a `uk_code` report is created, the approved `uk_code` report of the latest earlier year (of several, the one approved last) gives `last_texts` (its frozen texts by key, with that report's title as source), its rhythms. `New version` of an approved report copies the texts, rhythms, last texts, `eligible_items` and, with their slices, sources, checked marks, kept wordings, charts and key votes, but not the signature. `due` is 30 April of the next year when the caller sends none.

**Signature.** An approved `uk_code` report is signed once: governing body, day of approval, name, role (`Chair`, `Chief Executive` or `Chief Investment Officer`). It is the only change an approved report takes. Only an approver signs. A day in the future: 422 `The day of approval cannot be in the future.`

**API** (`/api/engagement/desk/reports`): `DeskReport` gets `code`, null for the other kinds: `{sections: [{key, title, short, parts: [part keys]}], parts: [{key, title, question, rhythm, follows_record, kept, unchecked, last: {text, source, page} | null, segments: [{text, change}], same_pct}], eligible_items, signature: {body, approved_on, name, role} | null}`. `unchecked` (slice 1: always false) and `checked` below come with slice 2. `kept`: the text is the last text, unchanged. `segments` and `same_pct` come from `arp.rfp.compare` and are empty/null without both texts. `PUT /{id}` takes `rhythms: [{key, rhythm}]`, `eligible_items` (at least 1; null removes it; at least the number voted, else 422 `We voted on <n> items, so this cannot be less.`) and `checked: [key]`. `POST /{id}/sign` `{version, body, approved_on, name, role}`; 409 `Only an approved report is signed.`, 409 `This report is signed.`; 422 `Only the UK Stewardship Code report is signed.` for another kind. These fields on another kind: 422 `Only the UK Stewardship Code report has these fields.`

**Page** `#/stewardiq/reports/reports/<id>` for `uk_code`: head with title, `For the Financial Reporting Council, one document. Due <day>`, downloads; the next-step line; a switch of views (`Report` now, further ones with their slices); in `Report` a list of the sections at the left with a dot where something is open (a scrolling row where the page is narrow), one section at a time. A part shows its title, a select `Every year` / `Only on change`, its text, its state (`Kept from <last source>`, `Changed`, `New, please check`, `Checked`, or for a record text `From the record`), `Edit`, and `Use this text` when unchecked. `<year> answer` (`Last answer` for a document) opens the right panel with the last text, what is different and the share of the same words, with `Take over this text`. A viewer sees everything and no button that changes something. After approval the next step is `Record the signature`; after that `Signed by <name>, <role>`.
The list of reports shows `Approved, not signed` and `Signed` for this kind.

**Files:** Word and PDF have a heading per section, the part's title above its text, and at the end `Approved by <body> on <day> and signed by <name>, <role>.` once signed.

## Slice 2: sources and the draft

**Reference documents** (`app_documents`, namespace `uk_code_documents`, text and page starts stored; the file in the blob store): `GET /api/engagement/desk/report-documents` → `{documents: [{id, name, kind, day, pages, uploaded_by, from: "report" | "rfp"}], approved_answers: <n>}`; `POST` (multipart `file`, `kind` `last_report|statement|policy|activity|other`, `day`), analyst; `DELETE /{id}` for `from` `report` only. PDF and Word, parsed by `arp.rfp.documents.parse` with its messages (a PDF with fewer than 50 characters counts as one without a text layer) and the house upload limit. They serve every `uk_code` report. Texts already drafted keep their stored quotes after a delete.

**Draft:** `POST /reports/{id}/draft {version}` starts a job (`report_draft`, runs in the worker, one attempt) and answers the report with `code.drafting = {steps: [..], at: <index>}`; 409 `ARP is writing this draft.` when one runs (the same for `check`, slice 3; at most one job per report), 409 in another state than `draft`, 503 `No model is set up, so ARP cannot write a draft.` without a model key, and then nothing is stored. `POST /{id}/draft/stop` stops it; parts written until then stay, and a model answer that arrives later is thrown away. While it runs `PUT`, `review`, `delete` answer 409 `ARP is writing this draft. Stop it first.` A dead job does not block, and `code.draft_failed` is then true until someone drafts again. A stop without a running job changes nothing. Another kind of report answers 422 `Only the UK Stewardship Code report is drafted by ARP.` The person who starts it is an author.
1. *Read the last report*: for each part without a last text, or with one found in another document and unchecked, the newest document of kind `last_report` with a day before the report year's end is searched; the model names passages, the code stores the document's own words (grounded, joined in reading order) with page. Nothing grounded: no last text. A text found this way and used as the part's text is `unchecked` like a drafted one, with the open point `This text comes from <document>. Check it.`; it does not count as drafted by ARP.
2. *Write*: every part that is not a record or person part and has no text a person wrote or checked, when it is `yearly` or has no last text: `draft_answer(question with the year, approved answers, documents of the other kinds and the RFP's active ones, figures, case studies, current=last text)`. Report documents come before RFP documents, which keep their order; an RFP document with the same file hash as a `last_report` is left out; ids are numbered per run and stored as document ids; emissions figures are never offered, nor are vote figures: the report states its votes itself, without the items not voted. A number that stands only in the last text is no source, so a draft that states it is rejected. The closing `Figures as of …` sentence is left off. A drafted text is stored with its sources and is `unchecked`.
3. *Compare* (slice 3).
A part whose model call fails stays open and the others go on; when all fail the run fails and the page says `The draft could not be written. Try again.`

An unchecked text is an open point `ARP wrote this text. Check it.` A person's own text, or `checked`, settles it; `Draft again` replaces unchecked texts only.

`code.parts[]` gets `sources: [{kind: entry|document|figure|case_study, title, place, quote, value}]` and `own_words_pct` (the words of the text that `arp.rfp.compare` marks as kept against its quotes in their order followed by the last text, over all words, rounded), null without sources.

**Page:** the view `Sources` (upload by button or drop, kind, day, delete; RFP documents and approved answers as rows that say where they are kept; the number of our own votes and engagements); `Draft the whole report` as the next step while no part was drafted, `Draft again` later; the running steps in blue with `Stop`; the tab `Sources` in the right panel with quotes, page, figures and own-words share.

## Slice 3: notes

A note says what is wrong in which words of which part, why, and how it reads better: `code.notes: [{id, part, kind, hit, why, fix, says: {title, place, quote} | null}]`, only for drafts, never for record texts. Kinds and their rule, worked out by code at every read unless said otherwise:
- `forbidden`: the findings of `arp.compliance.disclosure_guard`, and the house's own words (`GET/PUT /report-words {words}`, at most 200 of at most 80 characters, matched as whole words without case, analyst; start value empty; full path `/api/engagement/desk/report-words`).
- `emco`: environmental claims under Directive (EU) 2024/825: neutral claims (Annex 4c), general claims such as `environmentally friendly`, `green fund(s)`, `sustainable future` (4a), claims about the future such as `will be net zero` (Art. 6(2)(d)). Shown as `EmCo`.
- `term`: of two ways to say the same (list in code: portfolio company/investee company, focus area/Focus Theme, proxy advisor/proxy voting service provider, shareholder resolution/shareholder proposal), the documents use one at least 3 times and the other never; `fix` is the other one in the same number.
- `style`: phrases typical of machine-written text (list in code) that no reference document uses.
- `number`: a number of three or more digits (not a year from 1900 to 2100) or a percentage that stands in no source of the part, no document, no figure of the record and no last text. The number of a law or a standard (`§ 134`, `ISO 14001`) is none.
- `conflict`: found by a model in step 3 of the draft and by `Check again` (`POST /{id}/check`, the same job without steps 1 and 2): a statement that contradicts a document or the record. Kept only when `hit` stands in the text, the quote is grounded and every number of `fix` stands in the quote. Shown while the hit is in the text. When no part could be checked, `code.check_failed` is true until the next check.
`fix` is set for `term` and `conflict`, and for `emco` and `style` where the code list has a wording that fits in the same place; else it is null and the advice, also that of the disclosure guard, stands in `why`. One note per part, kind and hit, however often the words stand there; `id` is a hash of the three; `use` replaces every occurrence, except inside the words of a note that wins over it or of a wording that is kept; `a` and `an` follow the new word. `The documents` in `term` and `style` are all report documents and the RFP's active ones, not the approved answers.
Overlapping hits: the first kind in the order conflict, forbidden, emco, number, term, style wins.

Each note is an open point. `POST /{id}/notes {version, use: [ids], keep: [ids]}`: `use` writes `fix` in place of `hit` (422 `This note has no suggestion.`), `keep` keeps the wording and stores who and when; a kept wording is not reported again in that part, by any kind. An unknown id: 409 `Someone else changed this. Reload and try again.` Using a suggestion leaves an unchecked text unchecked. The point about a company that a text names although it may not stands at the part that names it.

**Page:** hits underlined in amber in the text; tab `Notes` in the right panel; the view `Check` with all notes, a filter by kind, `Use all suggestions`, and below it `code.requirements: [{text, parts, met}]`, `met` when none of its parts has an open point:

| What the Financial Reporting Council expects | Parts |
|---|---|
| Purpose, beliefs, clients and assets are described | `approach`, `clients`, `assets` |
| Governance and resources are described | `responsible`, `people` |
| Policies and their review are described | `policies` |
| Conflicts are explained with an example | `conflicts`, `conflict_case` |
| Clients' views and what followed are shown | `client_information`, `client_views` |
| Stewardship and investment decisions are linked by an example | `principle_1`, `investment_decision` |
| Market-wide risks and joint work are covered | `principle_2`, `initiatives` |
| Engagement shows results and what follows after no success | `principle_3`, `escalation` |
| Votes are given with their share of all possible votes and the results of key votes | `principle_4`, `eligible`, `key_votes` |
| The use of AI and the quality of providers are explained | `ai_use`, `provider_quality` |

 On `Sources` the list of own words.

## Slice 4: charts, key votes and preview

`charts: [{id, section, source: "votes"|"desk", widget, filters, palette, values}]` in `code`, at most 30; `widget` is `vote_dashboards.Widget` or `dashboards.FigureWidget`, validated as there. `PUT /{id}` takes `charts` (the whole list; another kind 422 as above). A new report starts with: `p3` steps, by theme, contacts; `p4` share against management by category and by region; else those of the last approved report. Drawn and edited with the widgets and edit panels of Voting Analytics and Figures (vote charts: all 12 types, measure, split, beside, filters, table, width, title, colours, values; Figures charts: what their panel offers today); `Add a chart` lists every ready-made widget of both, with search. Vote charts count own votes of the report's year unless the filter says otherwise. Emissions charts need `holdings_reader` to add; a person without it sees `You may not see holdings.` in its place, also in a sent report, and cannot send or download a report that holds one (403, the same words). The key figures leave out the financed emissions in a report, for everyone.
**Key votes** in `p4`: `code.key_votes: [{item_id, result: passed|not_passed|withdrawn|null}]`, at most 10, picked by a search over own votes of the year; shown as company, day, item, proponent, our vote, our reason, result. A key vote without a result is an open point `How did this vote end?`. Companies are named (owner, 30 Dec 2026): the check for names of companies whose case study is not released leaves out the part `key_votes`. The part is filled by a picked vote or by text. An unknown item or one that is not an own vote of the year: 422 `This vote is not in our records of <year>.`; an 11th: 422.
**Freezing:** `POST /{id}/review` takes `pictures: [{chart_id, title, subtitle, columns, rows, png, words}]` drawn by the browser, one per chart (missing: 422 `The picture of a chart is missing.`; open points are answered first; each a PNG of at most 4 MB in base64 without a data-URL prefix, as in the chart exports, else 422; `rows` of at most 200 lines), kept with the frozen report; the files of a sent report use them and stay byte-equal in content. The files of a draft with charts come from `POST /{id}/file {format, pictures}`; `GET` answers 422 with the same words for it. Files hold the charts under their section; a chart shown as a table is a table.
**Names in charts:** a chart names no company whose case study is not released by name. A title that does is an open point at its section. At sending, title, subtitle, columns and what the file shows (the rows of a table, the `words` of a picture, names that were cut in full) are read: 422 `The chart “<title>” names <company>, but its case study is shown without its name.` The approval reads the kept pictures again (409, as for a withdrawn case study).
**Preview:** the view `Preview` shows the whole document on white pages as the file has it, open parts marked.

## Slice 5: slides

`GET /{id}/slides?for=board|clients` gives the slides as data (`{slides: [{title, lines, figures, charts}]}`), `POST` with `{pictures}` the PowerPoint, and the view `Slides` shows the same slides with a switch and `PowerPoint`. Texts, figures and charts come from the report; nothing is typed.
- *Governing body*: title; the year in figures; state of the report by section; engagement steps; votes against management; what did not succeed (the engagements of the year that ended without success, by theme, from the record); what is kept and what is new; decision needed (approve, who signs, submit by the due day).
- *Clients*: title; approach; engagement by theme; the report's released case studies, one slide each; voting; key votes; work on market-wide risks; what comes next. A draft that names a company whose case study is shown without its name gives no file for clients: 422 with the words of the open point or of the chart. A case study that is not released is left out; a slide without content is left out here; the governing body always gets its 8 slides, with `Nothing recorded.` where nothing is.
Slides of a report that is not signed say `Draft` in the footer. While a report is being read, a name or a release that was taken back gives no file for clients: 409 with the words of the approval. A report sent before there were slides answers 422.

## Non-goals

Sending the report to the Financial Reporting Council; OCR; a model that writes figures; changes to RFP pages; drafting the other report kinds; German reports.

## Acceptance

`Y` is the current year. The app without sign-in unless a user is named. "The report" is a new `uk_code` report of `Y`.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|---|-------|------|--------------------------|------------|
| AC-1 | 1 | no votes, no engagements | `POST /reports {kind: uk_code, year: Y}` | 201; `code.sections` has the 12 keys `intro, a, b, c, d, e, p1 … p6`; `sections` has the 26 keys of the table in its order; `due` is 30 April of `Y`+1 | holdout |
| AC-2 | 1 | the report of AC-1 | read `open_points` | exactly the 22 parts that are not `glance`, `ai_use`, `principle_3`, `principle_4`, once each, with a question; `eligible` is among them | holdout |
| AC-3 | 1 | own votes of `Y`: 2 meetings, 5 items decided, 2 against management, 1 of them a shareholder proposal voted For | read `principle_4` | `In Y we voted at 2 shareholder meetings on 5 items. We voted against management on 2 items (40.0%). We supported 1 of 1 shareholder proposals.` | holdout |
| AC-4 | 1 | AC-3 | `PUT eligible_items: 10` | `eligible` reads `We voted on 5 of the 10 items we could have voted on (50.0%).` and is no open point | holdout |
| AC-5 | 1 | AC-3 | `PUT eligible_items: 4` | 422 `We voted on 5 items, so this cannot be less.` | holdout |
| AC-6 | 1 | filed votes of the index fund only (`source` not `vds`) | read `principle_4` | `No votes are recorded for Y.` | holdout |
| AC-7 | 1 | an approved `uk_code` report of `Y`-1 whose `approach` is `Our approach.` and `initiatives` is `Our work.` | create the report | `approach` has the text `Our approach.` and `kept` true; `initiatives` is empty, an open point, and its `last.text` is `Our work.` | holdout |
| AC-8 | 1 | AC-7 | `PUT rhythms` `initiatives` to `on_change`, then back to `yearly` | first its text is `Our work.` and it is no open point; then it is empty and open again | holdout |
| AC-9 | 1 | AC-7 | `PUT` text `Our new approach.` for `approach` | `kept` false; `segments` name `new` as added; `same_pct` is 67 | holdout |
| AC-10 | 1 | an approved report, an approver | `POST sign` with body, a past day, name and `Chief Executive`; then again with the new `version` | 200 with the signature; then 409 `This report is signed.` | holdout |
| AC-11 | 1 | the report as draft; an approved `annual` report | `POST sign` | 409 `Only an approved report is signed.`; 422 `Only the UK Stewardship Code report is signed.` | holdout |
| AC-12 | 1 | an `annual` report | `PUT eligible_items: 5` | 422 `Only the UK Stewardship Code report has these fields.` | holdout |
| AC-13 | 1 | a stored approved `uk_code` report from before this change (six frozen texts), and one being read | `GET` each | the six old titles and texts, unchanged; `code` null | unit |
| AC-14 | 1 | a signed report | download docx | the file has the 12 section titles and `signed by <name>, Chief Executive.` | holdout |
| AC-15 | 1 | the demo pack | journey: open Reports, `New report`, UK Stewardship Code, create; choose `A Organisation`, write a text, reload | the text is there; the section list shows 12 entries; `How we voted` begins `In Y we voted at` | holdout |
| AC-16 | 1 | any sequence of edits, rhythms, reviews, approvals and signatures | after each | `R1` an approved report changes only by one signature; `R2`, `R3` as before; `R4` a signature exists only on an approved report | unit |
| AC-17 | 2 | a text PDF | `POST report-documents` as analyst, `GET`, `DELETE`, `GET` | listed with name, kind, day and pages; then not listed; `GET /api/rfp/documents` never lists it | holdout |
| AC-18 | 2 | a `.txt` file; a viewer | `POST report-documents` | 400 `<name> is not a .pdf or .docx file.`; 403 | holdout |
| AC-19 | 2 | a model stand-in, a `last_report` with the sentence `We have nine people.` and a stand-in that names it for `people` | draft | `people.last` has that text and its page; `people` has it as its text, with the open point `This text comes from <document>. Check it.` | unit |
| AC-20 | 2 | a stand-in that names a sentence that is not in the document | draft | the part has no last text | unit |
| AC-21 | 2 | a stand-in whose draft for `initiatives` cites a document's sentence | draft | the text is stored, `unchecked`, with that quote as source; the open point reads `ARP wrote this text. Check it.` | unit |
| AC-22 | 2 | AC-21 with a number in the draft that no source has | draft | `initiatives` stays open with its question | unit |
| AC-23 | 2 | a text a person wrote, one checked, one unchecked | draft again | only the unchecked one is replaced | unit |
| AC-24 | 2 | a draft is running | `PUT`, `review`, `DELETE`, `draft`, `check` | 409 each; the first three `ARP is writing this draft. Stop it first.`, the last two `ARP is writing this draft.` | unit |
| AC-25 | 2 | a running draft, two parts written | stop | the two texts stay, the report can be changed | unit |
| AC-26 | 2 | a fact that stands only in the last report | draft a `yearly` part | the fact is in no entry, passage, figure or case study given to the model, and a draft that states its number is rejected | unit |
| AC-27 | 2 | one text drafted; then checked; then edited by a person | read `ai_use` each time | `… drafted 1 of 26 texts of this report …` each time; `A person checked every one of them.` only after the check | unit |
| AC-28 | 2 | any sequence of drafts, stops, edits and checks | after each | `R5` ARP never changes a text a person wrote or checked; `R6` a report with an unchecked text is never sent; `R7` after a stop no text changes unless a person acts; `R8` at most one job per report; `R9` a decision on a note checks no text (slice 3) | unit |
| AC-29 | 2 | no model key | `POST draft` | 503 `No model is set up, so ARP cannot write a draft.`; `version` unchanged | holdout |
| AC-30 | 3 | a text `Our climate-neutral portfolio.` | read `code.notes` | one note `emco`, `hit` `climate-neutral` | holdout |
| AC-31 | 3 | own word `market-leading`, a text `A market-leading team.` | read notes | one note `forbidden`, `hit` `market-leading` | holdout |
| AC-32 | 3 | AC-31 | `POST notes keep`, read | no note, no open point of it; `review` is not blocked by it | holdout |
| AC-33 | 3 | the only document, with `investee companies` three times, a text `We met portfolio companies. The portfolio companies answered.` | read, then `use` | one note `term` with `fix` `investee companies`; then the text is `We met investee companies. The investee companies answered.` | holdout |
| AC-34 | 3 | a text `We met 4,711 people.` | read | one note `number`, `hit` `4,711`; a text `Since 2019 we vote.` has none | holdout |
| AC-35 | 3 | a text `This plays a pivotal role.`; then a document that holds `plays a pivotal role` | read | a note `style`; then none | holdout |
| AC-36 | 3 | a report complete but for one note | `review` | 409 `1 point is open.` | holdout |
| AC-37 | 3 | a stand-in that finds a contradiction with a quote that is in the document, and one that is not | draft or `check` | the first is a note `conflict` with `says`, the second is none | unit |
| AC-38 | 3 | the running app | open `Check` | notes with `Use the suggestion` and `Keep my wording`, below them the ten requirements | evaluator |
| AC-39 | 4 | the report | read `charts` | five charts: three in `p3`, two in `p4` | holdout |
| AC-40 | 4 | the report | `PUT charts` with an unknown widget kind | 422 | holdout |
| AC-41 | 4 | the demo pack | journey: open `4 Voting rights`, `Edit` a chart, choose another type, `Add a chart`, reload | the changed type and the added chart are there | holdout |
| AC-42 | 4 | a report without open points | `review` without the pictures | 422 `The picture of a chart is missing.` | holdout |
| AC-43 | 4 | a sent report, then new votes | download docx twice | the same texts and pictures | unit |
| AC-44 | 4 | a key vote without a result | read `open_points` | `How did this vote end?` in `key_votes` | holdout |
| AC-45 | 5 | the report | `POST slides?for=board` | a pptx with 8 slides; the footer says `Draft` | holdout |
| AC-46 | 5 | a case study that is not released | `POST slides?for=clients` | its company is not in the file | holdout |
| AC-47 | 1 | the other kinds | the rows of `engagement-desk` slice 8 | pass as before; its `R1` is replaced by AC-16; a row that fills `uk_code` by its six keys fills every part instead | holdout |
| AC-48 | 1 | an analyst; an approver with tomorrow's day | `POST sign` | 403; 422 `The day of approval cannot be in the future.` | holdout |
| AC-49 | 1 | no data; then 1 engagement with 1 company; then also AC-3 | read `glance` | `No votes and no engagements are recorded for Y.`; `In Y we held 1 engagement with 1 company.`; `In Y we voted on 5 items at 2 shareholder meetings and held 1 engagement with 1 company.` | holdout |
| AC-50 | 1 | a signed report with `eligible_items` 10 and `initiatives` on `on_change` | `POST new-version` | `signature` null, `eligible_items` 10, `initiatives` still `on_change` | holdout |
| AC-51 | 1 | an approved report | journey: `Record the signature`, fill in, save, reload | `Signed by <name>, Chief Executive` | holdout |
| AC-52 | 2 | the demo pack | journey: `Sources`, upload a PDF, reload | it is listed | holdout |
| AC-53 | 2 | quotes `We vote at all meetings.` and the text `We vote at most meetings.`, no last text | read `own_words_pct` | 80 | unit |
| AC-54 | 2 | a job whose worker died | `GET`, `PUT` | `drafting` null; accepted | unit |
| AC-55 | 3 | a text with `following our engagement` | read; then `use` | a note `forbidden`, `fix` null; 422 `This note has no suggestion.` | holdout |
| AC-56 | 3 | the report with texts for `responsible` and `people` only | read `requirements` | ten; `Governance and resources are described` is met, `Policies and their review are described` is not | holdout |
| AC-57 | 3 | the demo pack | journey: add an own word that a text holds, open `Check`, `Keep my wording`, reload | the note is gone | holdout |
| AC-58 | 4 | a key vote at `Company X`, whose case study is not released | read `open_points`; download docx | no point about its name; the file names `Company X` | holdout |
| AC-59 | 4 | 11 votes; a vote of another source | `PUT key_votes` | 422; 422 `This vote is not in our records of Y.` | holdout |
| AC-60 | 4 | a report with an emissions chart, a person without `holdings_reader` | `review` | 403 `You may not see holdings.` | unit |
| AC-61 | 5 | the demo pack | journey: open `Slides`, switch to clients, `PowerPoint` | a pptx is downloaded | holdout |

Rows that send a report for reading also send one picture for every chart in `charts`, once that field exists (slice 4).

Must not change: the other report kinds (AC-47), stored reports (AC-13), RFP pages and documents (AC-17).
