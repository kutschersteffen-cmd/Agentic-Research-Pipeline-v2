# Six findings of the re-check: every press ends, links are easy to hit, one way to write a day

Status: Approved (2026-12-31)
Slug: `recheck-findings`
Risk: `risk:normal`. Frontend only: no route, table, column or Alembic revision, no new dependency, no model call.
Size: `S`, three slices, one PR each. Each PR says `Spec: recheck-findings` and has a line `Rows:` with its ids from "Slices".

## Summary

For everybody who works in ARP. After the 25 findings of 2026-12-31 were built, all screens were checked again: 22 are solved, three in part (4, 9, 21), and three small ones are new. After this change a decision or a setting that gets no answer says so after 30 seconds instead of turning for ever, no screen shows "Failed to fetch" or "Internal Server Error", the last links that are too thin can be hit, a run that does not exist is named as such, cash is not counted in the filters of Holdings, and every date is written as "31 Dec 2026".

## Basis

The repair of all six was chosen on 2026-12-31. Look and words are those of the prototypes approved that day: the red line of a failed save, the date field of Log contact, the page "This run does not exist". Two texts are new and stand in slice 1 and slice 3 in quotes: "Reload to see." and "The date must be after today."

## Decisions taken (defaults; any can be changed before approval)

1. **A press that gets no answer ends, its request does not.** The button can be pressed again and the text says that it may have been saved. An answer that comes later is dropped; a reload shows what is stored.
2. **Only presses that store something quick are ended.** Work that may take longer than 30 seconds by itself (list in slice 1) keeps turning, as today.
3. **Forms that have the text already stay as they are**, with their link "See the list" and their button "Save again": every form with `SaveFailed` (`DeskForm`, Log contact and its meetings, New project, the two forms of Transition Barriers), also where it shares its request with a button of the table, as Sign does.
4. **The cash line of Holdings can still be filtered.** Its sector and its country stay in the bars, with the count 0 when only cash has them.
5. **The browser's calendar stays** behind the button "Choose a date". Its colours follow the computer, not ARP.

## Non-goals

- The limit of 30 seconds itself, reads, files, event streams, answers of the agent.
- A retry by itself, a queue of unsent decisions, a notice across the whole app.
- Links on a phone, buttons, tabs and fields.
- Fields for a month, a year or a time.
- Moving other fields or changing which dates are required.

## Slice 1: a decision that gets no answer (findings 4 and 9)

**Which presses.** Every press outside the forms of decision 3 that stores a decision, a setting, a small edit or a note, or takes one back:

| Area | Presses |
|---|---|
| Argus | Review: Approve, Change, Reject, "Approve <n> selected"; suggestions of a run review: start, apply, dismiss; rules, setup, calculations and findings of a project: save, release, discard, decide a case; Green Bonds: check a figure, confirm a report, release; Proxy USA: decide, save a reason, release, reopen |
| Inbox | every decision, "Approve <n>", Undo, Open again, Withdraw |
| Theme Lab | Review: "Approve all <n>", decide a company, a change or a value; settings and end of a review; choice of companies; limits; approve a step of a research folder, overrule a check; drivers: decide a link |
| Proxy Desk | Confirm, Decide, Undo, approve or refuse an override; mandates: decide an exception; policy: save, activate, delete, restore; criteria and committees |
| StewardIQ | Settings, Wording, Targets; tracker: "Check now", reopen; calendar: dismiss; engagement list: add, change, remove; letters and reports: approve, send back, mark as sent; VOICE: exclude, restore; case studies: release, withdraw; universes: confirm |
| Design Studio, Transition Barriers | approve a rating or a pathway, choose a value, release a schema |
| Data Hub, Portfolios, Companies | Data Checks: "Check now", accept, take back, set a sector; points: accept, reopen; Release: every step; Security Master: match, set aside, keep apart, merge, identifiers, Undo; portfolio details, alert rules and alerts, saved dashboards; company groups; involvement |
| Agent ARP, RFP, Background agents | approve or cancel a plan, discard; approve, assign, leave blank, retire; schedules |

Not among them: a press that uploads, reads, checks or downloads a file; that asks a model; that collects, evaluates, calculates, renders, previews, tries out or searches; that starts a run. Such a press waits as long as it takes. "Check now" of Data Checks and of the tracker, the start of review suggestions, "Approve and run" of a plan and the two presses of a research folder belong to the table although work follows: their requests only queue it. "Check now" of the alerts in Portfolios evaluates within its request and keeps turning, as today. A press that stores and is in neither list counts as one of the table. The PR lists every storing press that it left out, with the reason.

**What happens.** The button turns as today. Then, in the red line where the place shows an error today (`role="alert"`):

| Case | Text |
|---|---|
| No answer has begun 30 seconds after the storing request was sent; or a status 504; or its connection breaks after more than 5 seconds | "No answer yet. It may have been saved. Reload to see." |
| The connection fails earlier; or a status of 400 or above other than 504 without a text in `detail` or in `detail.message`; or a read that the press needs before it gets no answer, so that nothing was sent | "Could not be saved. Try again." |
| An answer with a text in `detail`, or with an object that has a `message` | what the place shows today |

- The button stops turning and can be pressed again; the next press takes the text away. What was typed or ticked stays.
- The 30 seconds count anew for each storing request, also when one press sends several.
- "No answer yet. …" stands alone, without words like "could not be approved" in front.
- A place that shows nothing on failure today gets the red line directly below the button.
- **Several at once** ("Approve <n> selected" in Argus Review, "Approve <n>" and its Undo in the Inbox) end at the first item whose text is one of the first two of this table: it and the items not sent yet stay ticked, those approved before are shown as approved. After an item that ARP refused with a text of its own they go on, as today. The Inbox names the item in front of the text as today.
- **The Undo of Argus Review** keeps its line and its words. It too ends at the first item without an answer, after 30 seconds at the latest: "<k> of <n> could not be taken back: ARP did not answer.", where k counts the items not sent yet, and "Undo" stays for these k.

**Everywhere else** (reads, files, work of the excluded kind) the message for a failed connection is "ARP did not answer" in place of the browser's text, and for a status of 500 or above without a text in `detail` "The server had a problem". These words are set where the request is sent (`api/client.ts`, `api/typedClient.ts`); the helpers `detailOf`, `errorDetail`, `askErrorText` and their tests stay. The words around it and "Try again" stay. A request that the app ends by itself, because the page was left, says nothing, as today.

One function around the call does this for all presses of the table; no place decides by itself which text it is. `lib/saveError.ts` already tells the cases apart.

## Slice 2: links, an unknown run, cash in the filters (finding 21, N1, N3)

**Links, from 700 px.** Every `a`, `.link-button` and `summary` in `main`, and in the right panel each link named in the table, that is not inside a sentence can be pressed over a height of at least 24 px. Inside a sentence is one with other words of the same sentence before or behind it. Text size stays, a text keeps its place within its row, and no row or line grows by more than 6 px; what stands below moves down by the sum. The areas of two links do not overlap. Found below 24 px at 1440 px on `main` 106da10e:

| Page | Links |
|---|---|
| A project of Argus | "Choose companies first."; "← Setup"; Proxy USA: "Next 90 days", "Last 12 months", "Values of runs", "Facts for meetings" |
| Argus Review; Results of a run with lists | "Open file ↗", "Open PDF ↗"; the names of an object's fields in the panel |
| Company: Overview, Ledger, Stewardship | "All <n>", "All breakdowns", "In the ledger", "Open", the names of reports, "Extract from the annual report", "extract", "Case study", "Stewardship page" |
| Portfolios | "Edit details" on every view; the names of the companies in Holdings |
| Data Hub, Home, Data Library, a document, a value, Search | "All feeds", the open points, "All <n> in the Inbox", "All <n> documents", "All <n> values", the uses of a document and of a value |
| Engagement, Prepare, New engagement, case study | "Case study", "Open company", "Open plan assessment", "Back to the engagement", "Log this meeting", "Choose another", the name of the goal, "Write it" |
| Research & Ballot | "Proxy statement (DEF 14A)", "SEC EDGAR", "Proxy statement, p. <n>" |
| Plan Assessments, a company, Questions; Transition Barriers, a condition; Theme Lab, Search | the questions; "How this rating is derived", "History (<n>)"; "Go to Review" |

**A run that does not exist.** When `GET /api/runs/<id>/progress` answers 404 with "Run not found" (the list of results answers 200 for an unknown run) in Results (`#/argus/run/<id>`) or Inspector (`#/argus/inspector/<id>`), the page shows its title and, in place of everything else, "This run does not exist. It may have been deleted." and the button "Open Run history", as Review does. The right panel is empty. No other error leads there.

**Cash in the filters of Holdings.** The counts of the bars Sector and Country leave the cash row out, in one portfolio and in a comparison, so that each of the two adds up to the number in the title "Holdings, <n>" while nothing is filtered. A value that only cash has stays with 0 and can be pressed as today; the cash row is then shown.

## Slice 3: one way to write a day (N2)

Every date field of the app (an `input` whose type is or can be `date`: 36 places, one of them the value of a fact in `BarrierFactForm.tsx`) becomes `DayField`: it shows "31 Dec 2026", takes `31 Dec 2026`, `31 December 2026`, `31.12.2026` and `2026-12-31`, has the button "Choose a date" and says "Write the date as 31 Dec 2026." for a text that is no day. Label, place, whether it is required, whether it is disabled, and what is sent (`YYYY-MM-DD`, or nothing when empty) stay as today.

- **A latest day** of today says "The date cannot be after today." as in Log contact. **An earliest day** (Release, "On a date") says "The date must be after today."
- **Fields that save by themselves** (Due of a report, "Reports published until" and "Delivery" of a review in Theme Lab) save when the field is left, Enter is pressed or a day is picked, and only if the day changed; a text that is no day is not saved. An emptied field saves "no date" as today.
- **Filters** (Period end and As of in the facts of a company) filter as soon as the text is a day or empty.
- The field looks the same on every page, also on pages without the styles of StewardIQ, and is at least as wide as its text.
- A form that empties itself after sending (Library documents) empties the day too.
- After the slice such an `input` is in `components/DayField.tsx` only.

## Slices

| Slice | What | After | Rows |
|---|---|---|---|
| 1 | Decisions without an answer, plain words | none | AC-1 to AC-19, AC-44 to AC-50 |
| 2 | Links, unknown run, cash in the filters | none | AC-20 to AC-31 |
| 3 | Date fields | none | AC-32 to AC-43, AC-51, AC-52 |

`DESIGN.md`: the two rules on saves name presses outside forms too (1); the rule on 24 px loses its limit to table cells (2); "A day is typed as text" covers every date field (3).

## Acceptance

"P1" is the fixture of `portfolios-workspace`. "No answer" means that the request is held back; time is in the test's hands where the row names seconds.

Superseded:

- `ten-small-ux-findings`, slice 4: a link alone in a cell, a row or a line; here every link outside a sentence.
- Hidden and unit tests that find a date by `input[type=date]` or expect the value `2026-12-31` in the field: they find it by its label and expect "31 Dec 2026". Filling in `2026-12-31` still works.
- `six-severe-ux-findings` AC-70: the buttons are locked until the answer or for 30 seconds.
- Unit tests that expect "Failed to fetch" or "Internal Server Error" on a screen.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | Argus Review with an open value; its decision gets no answer | "Approve" is pressed and 30 s pass | "No answer yet. It may have been saved. Reload to see." in a `role="alert"`; "Approve" is enabled and not `aria-busy` | holdout |
| AC-2 | AC-1 at 29 s | the page is read | the button is busy and there is no alert | unit |
| AC-3 | AC-1 | the held answer arrives at 40 s as a success | no error is thrown, the text stays until the next press | unit |
| AC-4 | AC-1 | "Approve" is pressed again and answered | the value is approved as after any press and the text is gone; two requests were sent | unit |
| AC-5 | Research & Ballot, an item to confirm; no answer | "Confirm" is pressed and 30 s pass | the text of AC-1; "Confirm" is enabled | holdout |
| AC-6 | The Inbox, an open part; no answer | "Approve" is pressed and 30 s pass | the text of AC-1; the button is enabled | holdout |
| AC-7 | Settings of StewardIQ, changed; no answer | Save is pressed and 30 s pass | the text of AC-1; the changed value is still in its field | holdout |
| AC-8 | Data Checks; no answer | "Check now" is pressed and 30 s pass | the text of AC-1; the button is enabled | holdout |
| AC-9 | Argus Review, Research & Ballot, Inbox, Settings of StewardIQ and Data Checks; the connection fails at once | the button of AC-1, 5, 6, 7, 8 is pressed | "Could not be saved. Try again."; "Failed to fetch" is nowhere | holdout |
| AC-10 | The same; the server answers 500 with the body "Internal Server Error" | the same | "Could not be saved. Try again."; "Internal Server Error" and "500" are nowhere | holdout |
| AC-11 | The same; the server answers 409 with the detail "Somebody else decided." | the same | "Somebody else decided." (must not change) | unit |
| AC-12 | A decision; the server answers 504, or the connection breaks 6 s after the press | it is pressed | the text of AC-1 | unit |
| AC-13 | Argus: save the rules of a project, decide a case. Inbox: Withdraw. Theme Lab: decide a company, approve a step of a research folder. Proxy Desk: activate a policy, decide an exception. StewardIQ: Targets, send a letter back. Transition Barriers: approve a rating. Data Hub: accept a point, Undo in Security Master, clear alerts. Agent ARP: approve a plan. RFP: approve an answer | each gets no answer for 30 s | the text of AC-1, alone in its line, and the button can be pressed again | unit |
| AC-14 | Argus Review, three values ticked; the first is approved, the second gets no answer | "Approve 3 selected" is pressed and the 30 s pass | the third is not sent; the second and third are ticked, the first is approved; the text of AC-1 | unit |
| AC-15 | The Inbox, three parts ticked, the second gets no answer | "Approve 3" is held and the 30 s pass | the third is not sent and still ticked; the text names the second part and ends with the text of AC-1 | unit |
| AC-16 | Feeds, a file to check; the check takes 60 s | the file is checked | it is busy until the answer and then shows the result (must not change) | unit |
| AC-17 | Feeds, a file to check; the connection fails, then the server answers 500 without a detail | the file is checked | "ARP did not answer", then "The server had a problem"; neither the browser's text nor "Internal Server Error" is there | unit |
| AC-18 | New engagement, filled in; no answer | Save is pressed and 30 s pass | "No answer yet. It may have been saved. Your text is still here. See the list before you save again." (must not change) | holdout |
| AC-19 | A page whose read fails at once | it is opened | "… could not be loaded: ARP did not answer." with "Try again"; "Failed to fetch" is nowhere | unit |
| AC-20 | `#/portfolios/<P1>/holdings` and `/overview`, at 1440 px | the height over which each company name and "Edit details" can be pressed is measured | at least 24 px each | holdout |
| AC-21 | `#/argus/projects/proxy-usa/results`, `#/proxybeacon/research?meeting=<id>`, `#/library`, a company's Overview, at 1440 px | the links named for them in slice 2 are measured | at least 24 px each | holdout |
| AC-22 | Every page of the table in slice 2, at 1440 px in both palettes | the links are measured and looked at | none below 24 px, except a link inside a sentence; nothing is cut or overlaps, no row or line is more than 6 px higher than on `main` at the start of the slice | evaluator |
| AC-23 | A sentence with a link inside it that breaks over two lines | the page is looked at | the lines keep their distance (must not change) | evaluator |
| AC-24 | The pages of the table at 390 px | they are looked at | nothing is wider than the screen; links as easy to hit as before | evaluator |
| AC-25 | No run `extraction_unknown` | `#/argus/run/extraction_unknown` is opened | "This run does not exist. It may have been deleted." and "Open Run history"; neither "0 companies" nor "No values yet." | holdout |
| AC-26 | AC-25 | "Open Run history" is pressed | the address is `#/argus/runs` | holdout |
| AC-27 | No run `extraction_unknown` | `#/argus/inspector/extraction_unknown` is opened | the text and the button of AC-25; no "Try again" | holdout |
| AC-28 | A run that waits and has no values yet; and a run whose reads answer 500 | Results is opened | as today, without "does not exist" | unit |
| AC-29 | P1 with its cash position | the bars Sector and Country of Holdings are read | the counts of each add up to 2 | holdout |
| AC-30 | P1 whose cash has a country that no company has | that country is pressed | it reads 0 before; then the cash row is the only row | unit |
| AC-31 | Two portfolios with cash, compared, nothing filtered | the bars are read | the counts of Sector and of Country each equal the number in the title | unit |
| AC-32 | New engagement, a company and a goal chosen | "Until" is filled with "31 Dec 2027" and the form saved | the engagement's goal is due 2027-12-31 | holdout |
| AC-33 | New report | Due is filled with "2027-03-31" and left | the field reads "31 Mar 2027" | holdout |
| AC-34 | AC-33 with "31/31/2027" | the field is left and the form sent | "Write the date as 31 Dec 2026."; nothing is sent | holdout |
| AC-35 | The source files of the frontend | the `.tsx` files are searched for an `input` whose `type` is or can be `date` | only `components/DayField.tsx` has one | unit |
| AC-36 | Release, a state to send, "On a date" | today's date is typed and the field left | "The date must be after today."; nothing is sent | unit |
| AC-37 | A review in Theme Lab with a delivery date | "Delivery" is changed to "1 Mar 2027" letter by letter, then left | exactly one save, with `2027-03-01` | unit |
| AC-38 | AC-37 | the field is emptied and left; then "soon" is typed and left | one save with no date; then none, and "Write the date as 31 Dec 2026." | unit |
| AC-39 | The facts of a company | "Period end" is filled with "31 Dec 2024", then emptied | the list is filtered by 2024-12-31, then not filtered | unit |
| AC-40 | A form that is read by its field names (Upload a questionnaire, Library documents, Drivers, Green Bonds lists) | a day is typed and the form sent | the same name and `YYYY-MM-DD` are sent as before | unit |
| AC-41 | A date field that is disabled today (Due of a report while it saves, period end of a benchmark without the right to edit) | it is rendered in that state | the text field and "Choose a date" are disabled | unit |
| AC-42 | Each page with a date field, 1440 and 390 px, both palettes | it is looked at | the date is readable in full, the button stands inside the field, the field is as high as its neighbours | evaluator |
| AC-43 | Log contact | the contact's date is typed and saved | as before (must not change) | unit |
| AC-44 | Release, going back is refused with 409 and `{message, blocked_by}` | the button is pressed | the message and the titles in the way are shown (must not change) | unit |
| AC-45 | Argus Review, three values ticked, each answered after 15 s | "Approve 3 selected" is pressed | all three are approved, no alert | unit |
| AC-46 | Argus Review, three values ticked, the second refused with 409 and a text | "Approve 3 selected" is pressed | the third is sent and approved; the text of the second is shown | unit |
| AC-47 | Three values approved in Argus Review; taking back the second gets no answer | "Undo" is pressed and 30 s pass | the third is not sent; "2 of 3 could not be taken back: ARP did not answer." with "Undo"; Approve, Change and Reject can be pressed | unit |
| AC-48 | A press whose read before the storing request gets no answer | it is pressed and 30 s pass | "Could not be saved. Try again."; no storing request was sent | unit |
| AC-49 | Sign of a report; no answer | it is sent and 30 s pass | the text of its form with "See the list", and no second alert (must not change) | unit |
| AC-50 | A press of the table that shows nothing on failure on `main` at the start of the slice | the connection fails at once | "Could not be saved. Try again." in a `role="alert"` directly below its button | unit |
| AC-51 | Library documents, a file with a document date | it is uploaded | "Document date" is empty again | unit |
| AC-52 | A fact of the type date in the form of a barrier fact | the form is open | its value is the day field, and `YYYY-MM-DD` is sent | unit |
