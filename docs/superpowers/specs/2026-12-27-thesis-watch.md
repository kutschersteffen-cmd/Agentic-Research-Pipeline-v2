# Thesis watch

Status: Approved by the owner on 2026-12-27 on the clickable prototype https://claude.ai/artifact/TQMBzCJKstHRgB9nkMEEbi ("Ja, so bauen").
Prepared for `main` on the owner's word of 2026-12-28. It builds on `2026-12-27-research-folder.md`.

## Goals

1. A finished research question is held against every report its companies file afterwards.
2. The model only finds passages and copies numbers. Code compares the numbers with limits that a person can change.
3. A report that speaks against an assumption asks a person for a decision. ARP never changes the thesis itself.

## Non-goals

- Reading a report without a person starting it: each reading costs a model call. ARP looks for new filings on its own, free of charge.
- Reports of companies that file nothing at the SEC, press releases and 8-Ks.
- Prices, market values and advice to buy or sell.
- Assumptions that a person writes freely; the watched ones follow from step 4.

## Design

`watch` is a part of the folder document next to its seven steps, not an eighth link in their order: a step rests on the steps before
it, the watch goes on after the last one. Code: `arp/domains/rd_lab/research_folder/watch.py` (what is watched, the states, decisions),
`watch_agent.py` (reads one report), `watch_run.py` (background job `research_watch`, looking for new filings).

What is watched, per company, taken from the approved assumptions by code:

| Assumption | How it is compared | Limits at the start |
|---|---|---|
| Growth of revenue, year 1 | revenue of the longest period in the report against the same months of the year before, in % | assumed value -10 to +10 points |
| Tax rate | the effective tax rate of that period | assumed value -10 (not below 0) to +10 points |
| Net debt, when the figures are in USD m | debt minus cash, as change against the assumed value in % | -25 to +25 |
| Customers do not buy less (when no effect on volume is assumed) | the model says whether the report speaks for or against it | none |
| Each effect of step 4 | the same | none |

| State | Meaning |
|---|---|
| Holds | the number is inside its limits, or a quoted passage speaks for it |
| Early sign | the report announces something that will move it, with the quote |
| Against | the number is outside its limits, or a quoted passage speaks against it |
| Not stated | the report says nothing usable |

- Reports: 10-Q and annual reports filed after the annual report that was the newest one when the assumptions were saved.
- Each reading rests on a quote that stands in the report; a missing word is forgiven, a different number is not. The scale of a number (thousands,
  millions) must be the one its row or the report states. Which of two columns is the newer one is the model's reading; the screen says so. Each number is copied with the table row or sentence it stands
  in. A number in the model's own words must stand in the passages it got. A reading that breaks this goes back with the fault, three
  attempts in all; then it is left out and named.
- The model gets the lines of the report with a fixed list of words and the plan's `filing_words`, at most 60,000 characters.
- A decision is due when the newest report of a company speaks against an assumption and nobody has decided on that report. An approver
  chooses, with a reason: change the assumptions (step 4 opens as a new version, the later steps are outdated), keep the thesis, or end
  the watch. Decisions stay in the folder.
- After new assumptions are approved up to the report, the watch starts anew. Earlier decisions stay.
- The worker looks for new filings once a day and lists them as `unread`. Nothing is read by itself.

## Acceptance

Rows marked `holdout` work through the API alone. The others need a model or the SEC and are checked by the builder's own tests with stand-ins.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | A complete folder: growth 3 %, tax 11 %, net debt 905.7 USD m, one cost effect with 85 % then 95 % passed on | the watch starts | five assumptions; limits -7 to 13, 1 to 21, -25 to 25; none for the other two | unit |
| AC-2 | A folder whose report is not approved; one that is being read | the watch is started | 409 | holdout |
| AC-3 | An annual report, a 10-Q before it and two after it | the reports are looked for | the two later ones, oldest first; a company without an SEC number is named | unit |
| AC-4 | Revenue 2,412.486 against 1,995.074; debt 3,050.41 and cash 380.706 m; tax 11.6 % | read | 20.9 % Against, +194.8 % Against, 11.6 % Holds | unit |
| AC-5 | A number inside its limits, and the report announces a change | read | Early sign | unit |
| AC-6 | A quote that is not in the report, a number that is not in its row, a number in the summary that no passage holds | read | it goes back with the fault; after three attempts it is left out and named, the others stay | unit |
| AC-7 | The newest report speaks against an assumption | the list and the folder are read | `decide`; after a decision on that report not any more; an older report alone asks for nothing | unit |
| AC-8 | An analyst; an approver without a reason; one who saw older reports | decides | 403; 422; 409 | holdout |
| AC-9 | An approver changes the assumptions | decided | assumptions `to_approve` as a new version, later steps `outdated`, the watch `outdated`; the decision stays also after the watch starts anew | unit |
| AC-10 | The watch has ended | new filings are looked for; it is started again | nothing is looked for; reports and decisions are still there | unit |
| AC-11 | Limits are changed; the first number is not smaller than the second | saved | the states follow without a new reading; 422 | holdout |
| AC-12 | A new filing | the daily look | the folder says `unread`, no model is called | unit |
| AC-13 | A lost job; a report that does not load | swept; read | the reading is `failed` with the reason and can be started; reports read before stay | unit |
| AC-14 | A watched folder | exported | `8-watch/watch.json` with readings and decisions | unit |
| AC-15 | The screen: readings, one Against | opened, a cell is picked | table assumptions by reports, `Decide` in the note; the panel shows the quote, the numbers, the limit and a link to the report | unit |
| AC-16 | The screen: a decision without choice or reason; an analyst | `Save decision` | refused with a message; no button, "An approver decides" | unit |
| AC-17 | The list and the left pane | a watch waits for a decision or has unread reports | "Decide on the thesis" / "New report"; it counts as needing a person | unit |
| RF5 | A watched folder | any order of actions | a decision is taken only while the watch is open and is never lost; changed assumptions wait for an approval | unit |
| AC-18 | A report "in thousands"; the model copies a number as millions | read | it goes back: the report gives it in thousands; a row that names its own scale goes before the tables | unit |
