# Nine findings of the screen review: names, searches, dates and messages that say what is true

Status: Approved on 2026-12-31 under the owner's standing rule that decision cards follow the recommendation
Slug: `nine-medium-ux-findings`
Risk: `risk:normal`. No table, column or Alembic revision, no new dependency, no model call.
Size: `M`, seven slices, one PR each. Each PR says `Spec: nine-medium-ux-findings` and has a line `Rows:` with its ids from "Slices". Four of them wait for slices of `six-severe-ux-findings` ("wave 1" below), because they change the same files; the table "Slices" names them.

## Summary

For everybody who works in ARP. The review of all screens on 2026-12-31 found nine faults of medium weight. After this change a letter starts with its goal as the subject, notes are typed once, a search survives a reload, a failed save says so in plain words, the pages of Theme Lab agree with each other, an empty page names the true reason, one thing has one name, a proxy statement is not warned about for its normal year, and a browser tab names its page.

## Basis

The owner saw today beside new as a prototype and chose "Ja, so bauen" on 2026-12-31. The prototype fixes the look and the wording. Where the two differ, this spec counts; the differences are the decisions 2 to 7.

## Decisions taken (defaults; any can be changed before approval)

1. **The typed search goes into the address as `q`**, as the Data Library does it. It is written with replace, so "Back" leaves the list instead of taking back letters. Only the search text is new in the address; filters behave as today.
2. **"Could not be saved" is said only where that is the likely case.** When the connection breaks later than 5 seconds after the press, or a gateway answers 504, the save may have arrived. Then the text of wave 1 stands: "No answer yet. It may have been saved. …". The prototype did not show this case.
3. **A bare "$" is US dollars only when ARP knows it**: the extraction read the currency, or the company's country in the register is the United States. Otherwise "$" stays ("257 $ m"). It could be Canadian or Australian dollars.
4. **"Change" replaces "Override" in Argus and Theme Lab**, and "Changed" replaces "Overridden". Where a screen already says "Correct", "Corrected", "Corrected by" or "Corrected value" (the results and the table of values of Theme Lab, the field in Argus Review, the pane Checks), that stays. "Override" stays in the Proxy Desk, where it means voting against the engine and is the word of the trade.
5. **The figure Engagements keeps its small text once something is answered** and adds the open ones; only with nothing answered does it read "answered, 2 open".
6. **The page of a wrong address has "Open Home" as a link that looks like a button**, so it can be opened in a new tab.
7. **The empty Proxy USA page uses the shared card** with "Open Setup", which its Overview and the other projects have. The prototype had "Add companies"; two names for one step would be the fault this spec repairs.

## Non-goals

- The ten small findings of the review.
- Search texts of lists other than the seven named here; sorting and filters in the address.
- Date fields outside the page `#/stewardiq/log`. The browser's own field stays there, also in the form that the button "Log contact" of a company page opens; that form has one text for notes and summary each and no "Fill in by hand".
- "Override" in Proxy Desk and its rules, "Overrides" in answers about votes, and names in the code, the API and the database.
- Changing stored units or values. Only what a screen shows changes.
- An address whose first part exists and whose rest does not (`#/argus/nonsense`): as today.
- Wrong page heads. The names in the page heads stay; only the title of the browser tab changes.

## Slice 1: a letter's subject and notes typed once

**Letter.** The subject that the letter form fills in is the goal of the engagement instead of the theme; line breaks become spaces, one full stop at the end goes, other marks stay. After an earlier letter it is "Reminder: <goal>". Without a goal the field is empty, also after an earlier letter, and has to be filled as today. The name of a theme is never the subject. The text of the letter, and a subject a person typed, stay as today.

**Log contact** (`#/stewardiq/log`, a call, a meeting, an e-mail or a letter).

- "Fill in by hand" opens the fields with the typed notes, trimmed, in "What was said". The field Notes stays above with its text; both are stored as today. Without notes the field is empty.
- After "Read notes" the field holds the summary the model proposed, as today.
- Notes changed after the fields are open do not change "What was said".
- The message of a failed "Read notes" is gone once "Fill in by hand" is pressed.
- The date fields of the page (the contact's date, Until, Promise due, Next step due; those of a shareholder meeting too) show "31 Dec 2026", with the placeholder "Day month year". They take typed text in the forms "31 Dec 2026", "31 December 2026", "31.12.2026" and "2026-12-31". Leaving the field turns it into the first form. The months are Jan, Feb, Mar, Apr, May, Jun, Jul, Aug, Sep, Oct, Nov, Dec, whatever the browser would write; "Sept" is accepted too, and small letters. Anything else, also a day that does not exist and "01/02/2026", stays as typed, and the form cannot be sent: "Write the date as 31 Dec 2026." A button "Choose a date" in the field opens the browser's calendar. What is stored stays `YYYY-MM-DD`. A required field that is empty stops the form as today. The contact's date still cannot be later than today: "The date cannot be after today."

## Slice 2: a search survives a reload

Seven lists: Companies (`#/companies`), Security Master > Companies, the holdings list of a portfolio, Argus Review (`#/argus/review`, one run, `#/review`, and Review in a project), Plan Assessments, Audit Trail and Standards.

- 300 ms after the last key the trimmed text stands in the address as `q`, beside what is there; an empty field removes `q`. The field itself and the rows react as fast as today.
- Opening an address with `q` fills the field and the list. This covers reload, "Back" from a company, and a pasted link.
- The entry is replaced, not added. The field keeps the focus and the page does not scroll.
- Choosing or closing a row, or a filter on the page, keeps `q`. The tab Corrections of the Audit Trail has no such search: going there drops `q`. A link of the navigation to the list opens it without `q`, and the field is empty.
- Changing `q` is not leaving the page: no question about typed text, no announcement of the page.
- Holdings: "Show all" and whatever clears the search today remove `q` too.
- A list too short for a search field ignores `q`.
- The other lists that use `useListSearch` stay as they are.

## Slice 3: a failure in plain words

**Saving.** For the forms that wave 1, slice 4 covers: when the request fails without an answer of ARP, above the buttons stands, announced with `role="alert"`, "Could not be saved. Your text is still here. Try again." What was typed stays and the button can be pressed again. "Without an answer of ARP" is a failed connection within 5 seconds after the press, or a status of 500 or above except 504 whose body is not JSON with a text in `detail`. A connection that fails later, or a 504, shows the text of wave 1 for no answer. An answer with a text in `detail` shows it as today. Any other status of 400 or above without one reads "Could not be saved. Your text is still here. Try again." too.

**Agent.** When the call of the model that reads the question fails, or its answer cannot be used, the chat shows "The model service did not answer. Nothing was saved. Try again to send your question once more." and its button as today. Beside the answer, in the pane Steps, "Technical detail" is a closed `<details>` with the text of the error; without such a text it is not there. The stream's `error` event is `{"detail": "The model service did not answer.", "technical": "<text of the error>"}`. `POST /api/agent/turns` answers 502 with `{"detail": "The model service did not answer."}`. Nothing is stored, as today. Two cases have their own text, in the stream and in the POST: without a model set up both say what the POST says today, and a used-up limit (`_model_failure` in `api/main.py`) reads "The model service has reached its limit. Try again later.", without "Technical detail" for the first.

## Slice 4: Theme Lab agrees with itself

**Overview, column Companies.** A theme without a chosen index or portfolio, but with a run, reads "<n> companies, from an earlier run" ("1 company, …"), n being the companies its newest run was started with, whatever the run's state; while it is pending or running the words are "<n> companies, in this run" ("1 company, in this run"). It is amber where "Not chosen yet" is amber today, that is when the theme waits for the choice. Without a run it reads "Not chosen yet". With a chosen index it is as today. `GET` of the themes gets one more field for this, `run_companies`, null without a run.

**Result, the graphic.** `StageCompany` gets the field `not_read` with the value of the company's rating, null where a model read it. A company with `not_read` that waits for a person is not counted under "checked against the theme", and its dot is not in that column. It keeps its place among "Needs you" and is not among the dropped out. For the kinds `no_search_word`, `no_matching_chunks`, `not_found` and `no_similar_meaning` a button stands below "have a usable report"; for `screened_out` below "reach the model"; for `known_only` below the first column, and that company is not counted under "have a usable report" either, because it has none. The button is "<k> not read" with its reason in the words of `REASON_NAMES`, for `known_only` "No report, but ARP knows something", then ", goes to you" ("No matching passage in the report, goes to you"); more than one reason as in the other buttons, the largest first. If companies also dropped out there, both buttons stand below each other. A press lists these companies as the other buttons do, and the way of such a company there leaves out "Checked against the theme" (for `known_only` also "Has a usable report") and ends with "Needs your decision". If there are none, everything is as today.

**Review.** The column Confidence shows "–" without a colour where ARP proposes no level ("No level yet"), and the panel leaves the sentence about the confidence out. A company with a level, or "Unclear", keeps its percentage, also 0%.

## Slice 5: an empty page names the reason

- **Proxy USA, Results:** when the project has no companies, both lists of meetings show the shared card (`Missing`): "This project has no companies yet." with the link "Open Setup", on a phone "Add it in Setup on a computer.". With companies and no meeting the text is as today.
- **Feeds:** when nothing of a feed is in use, but it has loads from simulated data that count as in use or earlier, its status text is "<n> simulated loads, no file loaded yet" ("1 simulated load, …"), n being those loads. The status stays `empty`. A new, waiting or refused load goes first, as today.
- **StewardIQ, Figures, key figures:** for the current year, k is the number of engagements that are not closed and have no answer in the year; `EngagementFigures` gets it as `open`, 0 for a year that is over. With k above 0 the small text of Engagements reads "answered, <k> open" when none is answered, followed by today's part about the target; with some answered it is today's text and then ", <k> open". Engagement list reads "–" with "No engagement list for <year> yet" when the list has no company. Simulated engagements count as in the figure itself.
- **Unknown address:** an address whose first part no page and no old address has shows the page "Page not found": "This page does not exist. The link may be old or mistyped." and "Open Home". The address stays, nothing in the navigation is marked. An address without a first part opens Home as today, and every old address still leads to its new page.
- **Browser tab:** "<page> · <workspace> · ARP", where `<page>` is the heading (`h1`) of the page and `<workspace>` is one of Argus View, Theme Lab, StewardIQ, Design Studio and Data Hub (`listOf` in `lib/workbench.ts`). It is left out when it is the same text as the page, on pages that belong to none of the five (Portfolios, Companies, Inbox, Agent ARP, Home: "Portfolio Analytics · ARP"), and on every page of one company, which reads "RWE AG · ARP" as today, also in Design Studio. Home reads "Home · ARP". While a page loads, the tab reads "<workspace> · ARP". The announcement for a screen reader says the page alone. The head of the right panel stays as today.

## Slice 6: one name for one thing

| Where | Today | New |
|---|---|---|
| Argus Review, Theme Lab Review of companies and values, and the shared decision buttons (`DecisionBar`) | Override, Override… | Change, Change… |
| The same, afterwards, and on the page that says a project's review is done | Overridden, "Corrected: …" of wave 1 | Changed, "Changed: …" |
| Theme Lab, a company without a level | Choose one with Override. | Choose one with Change. |
| Theme Lab, Overview | New list, Your lists, List, "No lists yet. New list starts the first one.", Find a list | New theme, Your themes, Theme, "No themes yet. New theme starts the first one.", Find a theme |
| Theme Lab, Overview, signals | Burst, "+21.4σ" | Jump, "21.4" |
| Company page | Log engagement | Log contact |
| Inbox, From the report | object:pay_component:base-salary | Base salary |
| Argus Review and Inbox, amounts | 30,734 $ In millions; 257 $ millions | 30,734 USD m; 257 USD m |

- The keys E, A and R stay. A signal without a number stays "new", a negative one "-3.2".
- **Codes in the Inbox.** A line `object:<kind>:<name>…` under "From the report" follows `entryWords` of the Data Library; if that gives nothing, the line is left out. Every other line stays as it is.
- **Amounts.** The Inbox and Argus Review show an amount with a currency and a scale as `valueLabel` does: in millions, "8,500 EUR m". This covers every fact with an amount in the Inbox (Value, Value now, Value before, New value, Changed to), the amount in its list of values, and the column Reads and the panel in Argus Review. The server finds the currency for both: the Inbox gets the finished text, a review item gets the field `currency`. The currency is the one in the unit, else the one the extraction read (`canonical_unit`). A bare "$" without it is USD when the country of the company in the company register is the United States, else it stays "$": "257 $ m". A unit without a currency ("in millions") and without one read stays as it is, and so does a unit that names more than an amount ("€ million; %"). A correction is still typed in the stored unit, and that label shows the stored unit.

## Slice 7: the year of a proxy statement

- A document of type `DEF-14A` passes step 2 also with the year after the expected one, whatever its period end, and then always reads "✓ Nucor Corp, meeting in 2026". It is then kept like every file that passes, and is not among those that need a look. With the expected year it passes as today. Any other year, any other type, and a file in which the company is not found stay as today.
- The rule holds wherever the check is made: files in the folder, filings stored without a file, and what the run takes along.
- The field "Reporting year" shows all four digits beside the browser's arrows, at 1440 and at 390 px, with a mouse and with a finger.

## Slices

| Slice | What | After | Rows |
|---|---|---|---|
| 1 | Letter and Log contact | wave 1, slices 3 and 4 | AC-1 to AC-13, AC-79 to AC-81 |
| 2 | Search in the address | wave 1, slices 3 and 5 | AC-14 to AC-23 |
| 3 | A failure in plain words | wave 1, slice 4 | AC-24 to AC-32, AC-82 to AC-84 |
| 4 | Theme Lab | none | AC-33 to AC-42, AC-85 to AC-89 |
| 5 | Empty pages and tabs | none | AC-43 to AC-58, AC-90 to AC-94 |
| 6 | One name | wave 1, slice 5; slices 2 and 4 | AC-59 to AC-71, AC-95, AC-96 |
| 7 | Proxy statements | none | AC-72 to AC-78, AC-97 |

`DESIGN.md` gets one line per rule that holds for every screen: the date as text (1), the search in the address (2), "Could not be saved" (3), the browser tab (5), Change and Changed (6). Slices 4, 5 and 6 commit the regenerated API contract where they add a field.

## Acceptance

Superseded, as far as they expect the old words:

- `agent-turn-router` AC-26 and `one-ask-loop` AC-42: the text of the 502.
- `company-360` AC-60, AC-72, AC-74, AC-84, AC-86 and `company-stewardship-page` AC-51: "Log engagement" is "Log contact".
- `theme-lab-three-pages` AC-98, AC-100, AC-102, AC-106, `theme-lab-values` AC-62, `context-panel` AC-20, `research-workbench` AC-46, `app-a1b-layout` AC-36 and `six-severe-ux-findings` AC-70: "Override" is "Change", "Overridden" is "Changed".
- `design-studio-linear` AC-10 and AC-12, `theme-radar-screen` AC-56, and `legacy-screens-linear` AC-24 where it still runs: the title of the tab has the workspace. AC-11 and AC-11b of `design-studio-linear` stay, and so does the head of the panel in AC-12.
- `night-desk-landing` AC-6: `#/nonsense` shows "Page not found".
- `six-severe-ux-findings`: "Corrected: …" in the line above the table is "Changed: …".

`theme-lab-three-pages` AC-39 stays: a theme without a run reads "Not chosen yet". `theme-lab-stages` AC-23 stays: no company of its run waits for a person unread.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | An engagement on the theme Individual with the goal "2030 coal exit in Germany." and no letter | the letter form is opened | Subject reads "2030 coal exit in Germany" | holdout |
| AC-2 | The same with a letter sent before | the letter form is opened | Subject reads "Reminder: 2030 coal exit in Germany" | unit |
| AC-3 | An engagement without a goal, with a letter sent before | the letter form is opened | Subject is empty | unit |
| AC-4 | Log contact, a call, a company chosen, the notes "  They plan the exit for 2030. " | "Fill in by hand" is pressed | "What was said" reads "They plan the exit for 2030." and Notes still has its text | holdout |
| AC-5 | AC-4, then Notes is changed | "What was said" is read | it still reads "They plan the exit for 2030." | unit |
| AC-6 | "Read notes" failed with a message | "Fill in by hand" is pressed | the message is gone | unit |
| AC-7 | "Read notes" answers with the summary "Exit in 2030" | the fields open | "What was said" reads "Exit in 2030" (must not change) | unit |
| AC-8 | Journey: AC-4 for a company with an open engagement | the form is saved and the contact is opened and reloaded | it has the summary "They plan the exit for 2030." and the notes | holdout |
| AC-9 | Next step due | "31.12.2026" is typed and the field is left | it reads "31 Dec 2026" | holdout |
| AC-10 | Journey: AC-9 with a next step | the form is saved, the engagement opened and reloaded | the next step is there with 31 Dec 2026; the stored due day is 2026-12-31 | holdout |
| AC-11 | Next step due | each of "01/02/2026", "31 Feb 2026" and "soon" is typed and Save is pressed | the text stays, "Write the date as 31 Dec 2026." is shown and no request is sent | unit |
| AC-12 | Log contact is opened on 31 Dec 2026 | the contact's date is read | "31 Dec 2026" | unit |
| AC-13 | Log contact at 390 px with a finger | "Choose a date" is pressed and a day is chosen | the field shows that day as in AC-9 | evaluator |
| AC-14 | `#/companies` | "nucor" is typed and 1 second passes | the address has `q=nucor` | holdout |
| AC-15 | AC-14 | the page is reloaded | the field reads "nucor" and the list has the same rows | holdout |
| AC-16 | One test for each of the seven lists, with more than 10 rows | an address with `?q=<text of one row>` is opened | the field has the text and the list only rows that match | unit |
| AC-17 | Security Master > Companies, "nucor" searched, a company opened | "Back" is pressed | the field reads "nucor" and the list has the same rows | holdout |
| AC-18 | A page, then `#/companies`, then "nucor" typed letter by letter | "Back" is pressed once | the page before `#/companies` is open | holdout |
| AC-19 | Standards with a search | a guideline is opened, then closed | after each, `q` is still in the address and the field keeps its text | unit |
| AC-20 | `#/companies?q=nucor` | the link of the navigation to Companies is pressed | the address has no `q` and the field is empty | holdout |
| AC-21 | `#/companies`, scrolled down by 200 px | a letter is typed in the search and 1 second passes | the field has the focus and the page has not scrolled by itself | unit |
| AC-22 | The holdings list with `q` and no match | "Show all" is pressed | the field is empty and the address has no `q` | unit |
| AC-23 | A list that uses `useListSearch` and is not one of the seven | a text is typed | the address does not change | unit |
| AC-24 | New engagement, filled in; the connection fails at once | Save is pressed | "Could not be saved. Your text is still here. Try again." in a `role="alert"`; every field keeps its text; "Failed to fetch" is nowhere | holdout |
| AC-25 | The same, the server answers 500 with the body "Internal Server Error" | Save is pressed | the text of AC-24 | holdout |
| AC-26 | The same, the server answers 422 with the detail "until: choose a day" | Save is pressed | "until: choose a day" as today | unit |
| AC-27 | The same, the server answers 504, or the connection breaks 6 seconds after the press | Save is pressed | the text begins "No answer yet. It may have been saved." | unit |
| AC-28 | AC-24, then the connection is back | Save is pressed again | the engagement is stored once and the message is gone | holdout |
| AC-29 | The model raises "Cannot connect to host 127.0.0.1" | `POST /api/agent/turns/stream` is called | the last event is `error` with the detail "The model service did not answer." and a `technical` that has "127.0.0.1" | unit |
| AC-30 | The same | `POST /api/agent/turns` is called | 502 `{"detail": "The model service did not answer."}`; no turn is stored | holdout |
| AC-31 | The same | a question is asked in Agent ARP | the chat reads "The model service did not answer. Nothing was saved. Try again to send your question once more."; "127.0.0.1" is not in the chat | holdout |
| AC-32 | AC-31 | "Technical detail" in Steps is opened | "127.0.0.1" is there; before, the detail was closed | unit |
| AC-33 | An approved theme without an index whose newest run has 29 companies | the overview is open | Companies reads "29 companies, from an earlier run" | holdout |
| AC-34 | The same with 1 company in the run | the overview is open | "1 company, from an earlier run" | unit |
| AC-35 | AC-33, the theme waits for the choice of companies | the overview is open | the text is amber (`tb-warn`) | unit |
| AC-36 | A theme with a chosen index of 1,249 companies and a run of 29 | the overview is open | "1,249, MSCI World" (must not change) | unit |
| AC-37 | A run with 29 companies that have a report; one has `not_read` = `no_matching_chunks` and waits for a person | Result is open | the number before "checked against the theme" is 28 | holdout |
| AC-38 | AC-37 | the outcomes are read | "Needs you" has the same number as before the change, and the numbers of the outcomes add up to "fit or may fit the theme" | holdout |
| AC-39 | AC-37 | the button "1 not read" is pressed | it reads "No matching passage in the report, goes to you", and the list below names this company alone | holdout |
| AC-40 | A run in which every company was read | Result is open | no button "not read"; all numbers as today (must not change) | unit |
| AC-41 | A company that reads "No level yet" and has the confidence 0 | Review is open and it is chosen | Confidence reads "–"; the panel has no "Confidence" | holdout |
| AC-42 | A company "In the theme, minor" with the confidence 0 | Review is open | Confidence reads "0%" | unit |
| AC-43 | Proxy USA without companies | Results is open, next and past meetings | "This project has no companies yet." and the link "Open Setup" to the Setup of this project | holdout |
| AC-44 | Proxy USA with a company that has no meeting | Results is open | "No meeting of this project's companies in the next 90 days." (must not change) | unit |
| AC-45 | The feed ESG with 6 simulated loads and no other | Feeds is open | its status text is "6 simulated loads, no file loaded yet" and its status `empty` | holdout |
| AC-46 | The feed ESG without any load | Feeds is open | "Not loaded yet" (must not change) | unit |
| AC-47 | AC-45 plus a file that waits for release | Feeds is open | "Waits for release" | unit |
| AC-48 | The current year, no target, no engagement answered, 2 open | Figures is open | Engagements reads "0" with the small text "answered, 2 open" | holdout |
| AC-49 | The current year, 3 answered with 3 companies, 2 more open, no target | Figures is open | the small text is "with 3 companies, 2 open" | unit |
| AC-50 | A past year | Figures is open | the small text of Engagements has no "open" | unit |
| AC-51 | No engagement list for 2026 | Figures of 2026 is open | Engagement list reads "–" with "No engagement list for 2026 yet" | holdout |
| AC-52 | A list with 4 companies, none engaged | Figures is open | "0 of 4" with "engaged in 2026" (must not change) | unit |
| AC-53 | Signed in | `#/nonsense` is opened | the heading "Page not found" and the text "This page does not exist. The link may be old or mistyped."; the address is still `#/nonsense` | holdout |
| AC-54 | AC-53 | "Open Home" is pressed | `#/home` is open | holdout |
| AC-55 | Every address in the lists of old and moved pages (`lib/nav.ts`), `#/themeMachine`, `#/designStudio` and `#/processes` | each is opened | none shows "Page not found" (must not change) | unit |
| AC-56 | The page Companies of StewardIQ | the tab is read | "Companies · StewardIQ · ARP" | holdout |
| AC-57 | The pages `#/argus`, `#/argus/new` and `#/argus/runs` | the tabs are read | three different titles, each `<h1 of the page> · Argus View · ARP` | holdout |
| AC-58 | A company page and Home | the tabs are read | "<company> · ARP" and "Home · ARP" | unit |
| AC-59 | A value of an Argus run is chosen in Argus Review | the panel is read | the buttons are Approve, Change, Reject; "Override" is nowhere on the page | holdout |
| AC-60 | AC-59 | Change is pressed, 5 typed and confirmed | the line above the table begins "Changed: " | holdout |
| AC-61 | A theme's company that needs a decision | E is pressed in Review, Significant chosen, a reason given and saved | the table reads Changed 1; "Overridden" is nowhere on the page | holdout |
| AC-62 | Theme Lab with a theme | the overview is open | the link "New theme", the heading "Your themes" and the column "Theme"; "New list" and "Your lists" are nowhere | holdout |
| AC-63 | A company page as analyst | the head is read | a button "Log contact", none "Log engagement" | holdout |
| AC-64 | Journey: a company without a contact, with an open engagement | "Log contact" on its page is pressed, the form filled in and saved, the page reloaded | the contact is on its Stewardship page | holdout |
| AC-65 | A value waiting in the Inbox with the basis `object:pay_component:base-salary` | its task is opened | "From the report" has the line "Base salary"; "object:" is nowhere | holdout |
| AC-66 | The same with the basis "Total: net of hedges" | its task is opened | the line reads "Total: net of hedges" (must not change) | unit |
| AC-67 | A value 30734 with the unit "$ In millions" and the currency USD read | the Inbox and Argus Review are open | both read "30,734 USD m" | holdout |
| AC-68 | A value 257 with the unit "$ millions", no currency read, a company with the country US | both are open | "257 USD m" | holdout |
| AC-69 | The same, a company with the country CA or without one | both are open | "257 $ m" | unit |
| AC-70 | Values with the units "€ million; %", "in millions" (no currency read) and "%" | both are open | the number with the unit as it is stored | unit |
| AC-71 | AC-67 | Change is pressed | the unit beside the field reads "$ In millions" | unit |
| AC-72 | An extraction for 2025, a `DEF-14A` of Nucor Corp with the year 2026 | step 2 is open | "✓ Nucor Corp, meeting in 2026"; the file is kept and not counted under "need a look" | holdout |
| AC-73 | The same with the years 2025, 2027 and 2024 | step 2 is open | "✓ Nucor Corp, 2025"; "Year 2027, expected 2025"; "Year 2024, expected 2025" | unit |
| AC-74 | An annual report with the year 2026 without a period end | step 2 is open | "Year 2026, expected 2025" (must not change) | unit |
| AC-75 | A `DEF-14A` of 2026 in which the company is not found | step 2 is open | the text for a company that is not found, and the file does not pass (must not change) | unit |
| AC-76 | A `DEF-14A` that is stored without a file in the folder, year 2026 | step 2 is open | as AC-72 | unit |
| AC-77 | AC-72 | the run is started | it reads this document | unit |
| AC-78 | Step 2 at 1440 px and at 390 px | the field "Reporting year" is measured | the text "2025" fits into the room left of the arrows | evaluator |
| AC-79 | Next step due | "1 Sept 2026" is typed and the field is left | it reads "1 Sep 2026", and the form can be sent with 2026-09-01 | unit |
| AC-80 | The contact's date, today is 31 Dec 2026 | "1 Jan 2027" is typed and Save is pressed | "The date cannot be after today." and no request | unit |
| AC-81 | An engagement whose goal is "Exit coal<line break>by 2030!" | the letter form is opened | Subject reads "Exit coal by 2030!" | unit |
| AC-82 | New engagement; the server answers 413 with an HTML page | Save is pressed | the text of AC-24 | unit |
| AC-83 | No model is set up | the stream and the POST are called with a question | both say the same text, the one of the POST today; "did not answer" is not in it | unit |
| AC-84 | The model service answers 429 | a question is asked in Agent ARP | "The model service has reached its limit. Try again later." | unit |
| AC-85 | An approved theme without an index, its run of 29 companies is running | the overview is open | "29 companies, in this run" | unit |
| AC-86 | The same, the run failed | the overview is open | "29 companies, from an earlier run" | unit |
| AC-87 | AC-37 | the stages of the theme are read through the API | this company has `outcome` `needs_person` and `not_read` `no_matching_chunks`; a read one has `not_read` null | holdout |
| AC-88 | A company with `not_read` = `known_only` that waits for a person | Result is open | it is counted neither under "have a usable report" nor under "checked against the theme"; a button reads "1 not read", "No report, but ARP knows something, goes to you" | unit |
| AC-89 | A company with `not_read` = `screened_out` that waits for a person | Result is open | its button "1 not read" stands below "reach the model" | unit |
| AC-90 | The current year, target 400, no engagement answered, 2 open | Figures is open | "0 of 400" with "answered, 2 open, 400 to go until the end of the year" | unit |
| AC-91 | AC-48 | the figures of the year are read through the API | `open` is 2 | holdout |
| AC-92 | `#/nonsense` is open | the tab is read | "Page not found · ARP" | holdout |
| AC-93 | A page of Portfolios and Agent ARP | the tabs are read | "<h1> · ARP" each, without a workspace | unit |
| AC-94 | `#/argus` is open | the head of the right panel is read | "Argus View" (must not change) | unit |
| AC-95 | Theme Lab with a signal whose jump is 21.4 | the overview is open | its column is "Jump" and reads "21.4"; "σ" is nowhere | holdout |
| AC-96 | A value with the unit "$ In millions" and USD read, changed from 30734 to 32494, waits for a second person | its task in the Inbox is opened | "Changed to" reads "32,494 USD m" | unit |
| AC-97 | A `DEF-14A` with the year 2026 and a period end of 31 March 2026, expected 2025 | step 2 is open | "✓ Nucor Corp, meeting in 2026" | unit |

Must not change: what is stored for letters, contacts, corrections and values; the names of fields and decisions in the API; which files besides proxy statements pass step 2; the text of every message with a `detail`; the page heads; the Data Library's search; every number of Theme Lab's Result for a run in which all companies were read.
