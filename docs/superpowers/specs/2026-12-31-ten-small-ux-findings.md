# Ten small findings of the screen review: true counts, one main button, targets that can be hit

Status: Approved (2026-12-31)
Slug: `ten-small-ux-findings`
Risk: `risk:normal`. No table, column or Alembic revision, no new dependency, no model call.
Size: `M`, four slices, one PR each. Each PR says `Spec: ten-small-ux-findings` and has a line `Rows:` with its ids from "Slices".

## Summary

For everybody who works in ARP. The review of all screens on 2026-12-31 found ten small faults and a short list of things to remove. After this change cash is not counted as a holding, a small position does not read as zero, a shareholder meeting that is over asks for no decision, a view has one blue button, links and checkboxes are easy to hit and to recognise, headings and scroll areas work with a screen reader and a keyboard, and six pieces of text that say nothing or something false are gone.

## Basis

The owner saw today beside new as a prototype and chose "Ja, so bauen" on 2026-12-31. The prototype fixes the look and the wording. Where the two differ, this spec counts; the differences are the decisions 1 to 7. The faults that the prototype does not show were measured on the running app at 1440 px.

## Decisions taken (defaults; any can be changed before approval)

1. **A meeting is over from the day after its date**, by the UTC date, which the Inbox uses for its due day already. A meeting without a date is not over. A passed cutoff alone changes nothing.
2. **A requested override of a meeting that is over still waits for the second person.** Somebody asked for it by hand; it must not vanish unanswered.
3. **The onward step in the page head stays the blue button, also while it is disabled.** The step that has to come first, "Confirm companies" for example, is outlined; the text beside the disabled button names it, as today.
4. **An extraction project whose companies are all unticked** can still be emptied: the button then reads "Remove all companies". Today it reads "Add 0 companies".
5. **The checkboxes grow in the form New report only**, for every kind of report that asks for portfolios. All other checkboxes already have a row to click on.
6. **The text of a guideline loses its internal id on Standards only.** The stored policy and the Proxy Desk, where the text is edited, stay as they are.
7. **The technical id of a schema leaves the cards of the crate.** The front card of the holder beside it keeps the id, and the search still finds it.

## Non-goals

- Counts in the Data Hub (Feeds, Release: positions and lines of a file), answers of the agent, exports of the server and RFP figures: as today.
- Decimal places of screens that do not use `formatVolume` or `formatShare`. The Data Hub screens that use `formatVolume` (loads, comparison of states, preview of a portfolio) change with it.
- Clearing or closing old recommendations in the database. Nothing stored changes.
- The size of buttons, tabs and fields; the size of links on a phone.
- A new order of headings that anybody can see, and colours other than those named.
- Internal ids in Proxy Desk, in Audit Trail and in the details of a schema.

## Slice 1: counts and small amounts in Portfolios

**Cash is not a holding.** The position with the key `cash` ("Cash, funds and derivatives") is not counted

- in `holdings` of `GET /api/portfolio/summary` and in `totals` of `figures.ts`, so also not in Holdings of the list of portfolios, its total, the key figures, a comparison, the exclusions before and after, and in the measure Holdings of every widget (the group "Cash and other" has 0);
- in the page Holdings: the number in the title "Holdings, <n>", in the note "Shown: the … largest of <n>", in "<n> companies are hidden", in "In both" and "Only in <portfolio>";
- in "<n> companies out" of the exclusions, when a rule takes the cash row out too. The table of what goes out still lists the row.

The row itself stays in the table with its value and weight, can be opened and filtered as today, its panel keeps "Exclude in simulation", and it still belongs to the first portfolio, the second or both: these three read whether the row is held, no longer the number of holdings. Volume, weights, coverage and the figure Overlap stay as they are.

**A value that is not zero does not read as zero.** `formatVolume` and `formatShare` show one decimal place as today. When that would read 0.0 although the value is not zero, they show up to two significant digits, without zeros at the end: "EUR 0.03m", "0.03%", "0.0042%". Below 0.0001 the text is "<EUR 0.0001m" or "<0.0001%". The minus stands before the number, "EUR -0.03m"; an amount between -100 and 0 EUR reads ">EUR -0.0001m". A real zero reads "EUR 0.0m" and "0.0%". Every difference (`formatDifference`, also of two volumes, `formatRelative`, `formatPoints`) keeps one decimal place and today's rule for the sign, and `formatSmallShare` stays too. The narrow cells of the heat map (`grids.tsx`) keep the "<".

## Slice 2: a meeting that is over

"Over" is decision 1. `ResearchedMeeting` and `MeetingDetail` get the field `held` (bool), so that the page and the server use one rule.

- **Waiting.** `ballots` of `GET /api/waiting`, `ballots` and `to_decide` of the review queue, and the Inbox tasks `ballots:<meeting>` leave out unrated recommendations of meetings that are over. Requested overrides stay counted (decision 2). The part of such a task answers 404, like one that is done.
- **Overview & Ingestion.** "Open for analysts" and "more to confirm" count only meetings that are not over. If there are meetings and all are over, the small text is "No meeting ahead". At 0 the figure is not amber, as today. In the column Status such a meeting reads "2 / 10 against" and then, in grey, "Meeting held", without "<n> open".
- **Research & Ballot.** Below the head of the ballot stands in grey: "The meeting was on 14 May 2026. Nothing waits for you. You can still record a rating." The last sentence is left out for a person who may not rate and while another policy than the house policy is viewed. While the meeting has a requested override, "Nothing waits for you." reads "1 override waits for a second person." ("2 overrides wait …"). The filter "Open <n>" reads "Not decided <n>" and counts the same items. An item with the direction `refer` reads "Not decided" in grey instead of "Open" in amber, in the columns Engine and Your rating; one that was never evaluated keeps "–". Confirm, Decide, Override, Undo and all other buttons work as today.

## Slice 3: one main button, and what goes

**One blue button.** In `main` of these views only the button in the last column has the blue fill; the others named keep their place, text and function and are outlined (`secondary`). A window and the right panel count for themselves.

| View | Outlined | Stays blue |
|---|---|---|
| Theme Lab, Review, companies and values | "Approve all <n>", "Approve <n>" for ticked rows | "Next: Result" |
| Theme Lab, Run | "Decide" | "Next: Result", or "Next: Review" where it stands today |
| Theme Lab, Search without an index | "Go to Companies" | "Start run" |
| Transition Barriers, a pathway and a rating | "Search", "Draft with Pathway Research Agent", "Draft with Barrier Research Agent" | "Save as proposal" |
| Argus, companies of a new extraction | "Confirm companies", "Confirm <n> companies" | "Continue to extraction profile" |
| Proxy Desk, Voting Policy Engine without rules | "Start from the draft rules" | "New rule" |
| StewardIQ, tracker | "Turn on in Settings" | "Log a contact" |
| Agent ARP, Reports and RFP | "Create report", "Upload a questionnaire" | "Ask" |

**No button with a zero.** Nothing chosen, or a chosen list with 0 companies:

- The two buttons of the company picker (`CompanyPicker.tsx`) read "Add companies" and are disabled.
- In a project's page Add companies, while the count is 0 or not there yet, the button reads "Add companies" and is disabled. Only when nothing at all is ticked and the draft of Setup, as it was when the page opened, had a source, it reads "Remove all companies" and can be pressed (decision 4).
- The line at the end of the documents of an extraction reads "No file kept yet" instead of "Continue with 0 files for 0 companies".
- Holdings: "Send companies to …" instead of "Send 0 companies to …", disabled as today.

With 1 or more, the texts are as today.

**What goes.**

- The link "Proxy Desk" in the head of Thematic universes.
- For an approved theme without a graph, on Theme Machine and in the graph step: "This theme is approved. To change it, start version 2. Version 1 and its results stay as they are." With a graph the sentence is as today. Until the answer is there, the short sentence stands.
- Standards: a round bracket whose whole content is the `issue_id` of a position in the policy version shown is left out of a guideline's text, with the space before it: "… only via the escalation ladder." `GET` of the standards gives the text already without it. Other brackets stay.
- The technical id on the cards of the schema crate (decision 7).
- Transition Barriers, Redlines: the id behind a rule ("tc_new_blast_furnace").
- Agent ARP at a used-up limit: the text says "Try again" once. It reads "The model service has reached its limit. Try again later. Nothing was saved." with the button "Try again" as today. The text for a model that did not answer stays.

## Slice 4: easy to hit, to see and to reach

**Links and text buttons, from 700 px.** A link or a `.link-button` that stands alone in a table cell, a list row or a line of its own can be pressed over a height of at least 24 px, and so can `.pb-item`, `.tl-pick`, `.pd-pick`, `.rq-pick`, `.row-pick`, `.run-cell`, `.ibx-open` and `summary` in `main`. Text size and place stay; a table row grows by at most 6 px. A link inside a sentence is not meant.

**Checkboxes.** In New report the boxes of Portfolios are 18 px, every row is at least 28 px high, and a press anywhere in the row's name or box ticks it. On a phone the box stays 22 px.

**Links in a sentence** are underlined: "Themes & Radar" on Background agents, and the link to the ACT method on the Transition page of a company.

**Headings.** On these pages the order of the headings has no jump (a level is at most one deeper than the one before), and nothing looks different: Filings of a company (the section's name becomes a heading of level 2 that only a screen reader sees, the headings in the text level 3), Ledger of a company with the views risks and segments and with Identifiers, Report runs in `#/stewardiq/reports/outcomes`, and the graph step of Theme Machine (column Materials).

**Scroll areas** can be reached with Tab, scroll with the arrow keys, show the app's focus ring and have a name (`role="region"`, `aria-label`). An area that has all this today stays as it is.

| Area | Name |
|---|---|
| Argus Review, view Passage, `.rv-page` | "Page of the report" |
| Transition page of a company, `.scroll-groups` | "Indicators" |
| `.dh-points-box` (Data Hub), `.swb-fields` (Schema Workbench), `.co-scroll` (Transition page of a company), `.scroll-groups` and `.table-wrap` in the ledger of a company | the label or caption of the table inside; without one, the nearest heading above; two areas of one page with the same text get their section's heading in front, "<heading>, <text>" |

## Slices

| Slice | What | After | Rows |
|---|---|---|---|
| 1 | Portfolios: cash, small amounts | none | AC-1 to AC-13, AC-63 to AC-69 |
| 2 | Meetings that are over | none | AC-14 to AC-28, AC-70 to AC-73 |
| 3 | One main button, zeros, what goes | none | AC-29 to AC-49, AC-74 to AC-77 |
| 4 | Links, checkboxes, headings, keyboard | slice 3 | AC-50 to AC-62, AC-78 to AC-80 |

`DESIGN.md` gets one line per rule for every screen: a small amount never reads as zero (1), one blue button per view (3), 24 px for a link that stands alone, underlined links in a sentence, a scroll area takes the focus (4). Slice 2 commits the regenerated API contract.

## Acceptance

"P", "P1", "P2" and "Fund One" are the fixture of `portfolios-workspace`; "M1", F-meeting, F-facts and "Evaluated" those of `stewardiq-stewardos`. M1 is dated 2025-05-14 there, so it is over.

Superseded:

- `portfolios-workspace` AC-9, AC-12, AC-26 and AC-32: `holdings` of P1 is 2. AC-50: "Only in Fund One" 1. AC-59: Holdings 2 to 1.
- `stewardiq-stewardos` AC-24 and `proxy-desk` AC-72: they hold for a meeting that is not over; for M1 with its date `ballots` has none of its votes.
- `nine-medium-ux-findings` AC-84: the text in the chat is the one of AC-48 here.
- The unit test `test_a_past_day_is_no_deadline`: a meeting of 2020 has no task any more; the one of 2999 stays.
- Unit tests that count the votes of M1 or press "Open <n>" keep their numbers with a meeting date in the future: `test_stewardship_voting_api.py`, `test_vote_reviews.py`, `ProxyDesk.test.tsx`.
- Unit tests that name "Continue with 0 files for 0 companies" (`argusFlow.test.ts`).

`home-inbox-tasks` AC-62 stays: its meeting has no date.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | P | `GET /api/portfolio/summary` | `holdings` of P1 is 2; its `market_value_eur` is 160000000 | holdout |
| AC-2 | P1 with its cash position | its Overview is open | the key figure Holdings reads "2" | holdout |
| AC-3 | P1 | `#/portfolios` is open | the row Fund One reads 2 under Holdings, and its Volume "EUR 160.0m" | holdout |
| AC-4 | P1 | its page Holdings is open as a table | the title is "Holdings, 2", and the table has three rows, one of them "Cash, funds and derivatives" with the weight "6.3%" | holdout |
| AC-5 | P1 compared with P2 | the page Holdings is open | "Overlap" "40.0%", "In both" 1, "Only in Fund One" 1, "Only in Fund Two" 1 | holdout |
| AC-6 | Two portfolios that both have cash and share one company | they are compared | "In both" 1; the cash row is there with "Held in" set to both | unit |
| AC-7 | P1, a widget by sector with the measure Holdings | it is read as a table | "Cash and other" reads 0; the other sectors as today | unit |
| AC-8 | The positions of P1 | `totals` in `figures.ts` and the summary of the server are compared | both have 2 holdings and the same volume | unit |
| AC-9 | A portfolio of EUR 100m in 3,369 equal positions | its page Holdings is open as a table | a row reads "EUR 0.03m" and "0.03%" | holdout |
| AC-10 | The amounts 0, 40 and 49,000 EUR, and 51,000 EUR | `formatVolume` writes them | "EUR 0.0m", "<EUR 0.0001m", "EUR 0.049m", "EUR 0.1m" | unit |
| AC-11 | The shares 0, 0.000000042, 0.000042, 0.0004 and 0.313 | `formatShare` writes them | "0.0%", "<0.0001%", "0.0042%", "0.04%", "31.3%" | unit |
| AC-12 | The amounts -30,000 and -40 EUR | `formatVolume` writes them | "EUR -0.03m", ">EUR -0.0001m" | unit |
| AC-13 | Two values that differ by 0.01 % | `formatRelative` writes the difference | "0.0%" (must not change) | unit |
| AC-14 | F-meeting, Evaluated, M1 dated 2025-05-14, no override | `GET /api/waiting` | `ballots` is 0 | holdout |
| AC-15 | The same, M1 dated 2099-05-14 | `GET /api/waiting` | `ballots` is 7 | holdout |
| AC-16 | The same, M1 dated today (UTC); then without a date | `GET /api/waiting` | 7 each time | unit |
| AC-17 | AC-14 | the review queue is read through the API | `ballots` 0 and `to_decide` 0 | holdout |
| AC-18 | AC-14 | `GET /api/inbox` | no task `ballots:M1` in `you` or `waiting` | holdout |
| AC-19 | M1 over, one item with a requested override | `GET /api/waiting` | `ballots` is 1 | unit |
| AC-20 | F-facts, F-rules, Evaluated, M1 over, the only meeting with research | `#/proxybeacon` is open | "Open for analysts" reads "0" with "No meeting ahead"; the figure is not amber | holdout |
| AC-21 | AC-20 | the row Test Corp is read | its Status has "Meeting held" and not "open" | holdout |
| AC-22 | AC-20 and a second meeting dated 2099-05-14 with 1 item for an analyst and 3 to confirm | `#/proxybeacon` is open | "Open for analysts" reads "1" in amber with "3 more to confirm" | unit |
| AC-23 | AC-20, as analyst | Research & Ballot of M1 is open | "The meeting was on 14 May 2025. Nothing waits for you. You can still record a rating."; the filter reads "Not decided 1", none "Open" | holdout |
| AC-24 | AC-20, as a person who may only read; then as analyst with another policy viewed | Research & Ballot of M1 is open | the line ends with "Nothing waits for you." both times | unit |
| AC-25 | AC-23, an item with the direction `refer` and one that was never evaluated | their rows are read | Engine reads "Not decided", not in amber, and "–" | unit |
| AC-26 | Journey: AC-23 | Decide on that item, Against, Judgement, a reason, saved, the page reloaded | its rating reads "AGAINST" and "Not decided 0" | holdout |
| AC-27 | F-facts, F-rules, Evaluated, M1 dated 2099-05-14 | Research & Ballot of M1 is open | the filter reads "Open 1" and there is no line about the meeting's day (must not change) | holdout |
| AC-28 | AC-14 | M1 is read in the list of meetings with research | `held` is true; with the date 2099-05-14 it is false | holdout |
| AC-29 | A theme with companies that need a decision and a group of clear results | Review is open | of "Next: Result" and "Approve all <n>" only "Next: Result" has the fill `--arp-btn` | holdout |
| AC-30 | AC-29 | "Approve all <n>" is pressed | the group is approved as today | holdout |
| AC-31 | `#/transitionBarrier/pathways/Steel` | it is open | only "Save as proposal" has the fill; "Search" and "Draft with Pathway Research Agent" are there and outlined | holdout |
| AC-32 | Each other view of the table "One blue button" | it is rendered with the buttons named there | each button named under "Outlined" has the class `secondary`, the one of the last column does not | unit |
| AC-33 | The views of the table "One blue button" in Marine and Schneeweiß | each is looked at | one blue button per view; the outlined ones are readable and in place | evaluator |
| AC-34 | `#/argus/new`, nothing chosen | the picker is read, "Search" and "Portfolio or index" | both buttons read "Add companies" and are disabled | holdout |
| AC-35 | AC-34 | one company is ticked, then a second | "Add 1 company", then "Add 2 companies", enabled (must not change) | holdout |
| AC-36 | A list with 0 companies is chosen in the picker | the button is read | "Add companies", disabled | unit |
| AC-37 | A project without companies | its page Add companies is open, nothing ticked | the button reads "Add companies" and is disabled | holdout |
| AC-38 | Journey: a project with one list saved | on Add companies the list is unticked, "Remove all companies" pressed, Setup saved and reloaded | Companies in Setup lists no source | holdout |
| AC-39 | An extraction with no kept file | the end of its documents is read | "No file kept yet"; "0 files" is nowhere | unit |
| AC-40 | The page Holdings with a filter that leaves the cash row only | the button is read | "Send companies to …", disabled | unit |
| AC-41 | `#/engagements/universes` | the head is read | no link "Proxy Desk" in `main` | holdout |
| AC-42 | An approved theme, version 1, without a graph | its graph step and its Theme Machine page are open | "This theme is approved. To change it, start version 2. Version 1 and its results stay as they are."; "graph is fixed" is nowhere | holdout |
| AC-43 | The same with a graph | both are open | "This theme is approved, so its graph is fixed. …" (must not change) | unit |
| AC-44 | The house policy as shipped | `#/stewardiq/standards` is open and searched for "Nature laggards" | the text ends "only via the escalation ladder."; "stewardship.engagement_escalation" is nowhere | holdout |
| AC-45 | A guideline "Vote against (see gov.unknown) if late (30 days) (gov.unknown)." | the standards are read through the API | its text is unchanged | unit |
| AC-46 | The schema crate with `sch_transition_capex` | `#/transition/workbench?list=crate` is open and searched for "sch_transition_capex" | its card is the only one in the crate, and it does not show the id | holdout |
| AC-47 | `#/transitionBarrier/pathways/Steel` | Redlines is read | "No new blast furnace without CCS or a near-zero route"; "tc_" is nowhere on the page | holdout |
| AC-48 | The model service answers 429 | a question is asked in Agent ARP | "The model service has reached its limit. Try again later. Nothing was saved." and a button "Try again" | unit |
| AC-49 | The model service does not answer | a question is asked in Agent ARP | "The model service did not answer. Nothing was saved. Try again to send your question once more." (must not change) | unit |
| AC-50 | `#/portfolios`, `#/transitionBarrier?tab=pathways`, `#/stewardiq/standards`, `#/stewardship/review`, `#/proxybeacon/research` at 1440 px | the height over which each link and text button in a table cell can be pressed is measured | at least 24 px each | holdout |
| AC-51 | AC-50 and `#/argus/review`, a run of Argus, `#/rdLab/theme/<id>`, `#/proxybeacon/policy?tab=positions`, `#/securityMaster`, `#/stewardiq/reports/ledger`, `#/inbox`, in both palettes | the same is measured for the classes named in slice 4 | none below 24 px; no text is cut or overlaps; no table row is more than 6 px higher than on `main` at the start of the slice | evaluator |
| AC-52 | New report, VOICE influence report, with 8 portfolios, 1440 px | the rows of the portfolios are measured | each is at least 28 px high | holdout |
| AC-53 | AC-52 | the name "DAX" is pressed | its box is ticked | unit |
| AC-54 | Background agents, and the Transition page of a company with the link to the ACT method | the two links are read | `text-decoration-line` is `underline` | holdout |
| AC-55 | Filings of a company with an annual report whose text has headings | the headings are read in order | level 1 the company, level 2 the name of the section, level 3 the headings of the text | holdout |
| AC-56 | Each other page named under "Headings" | the levels are read in order | none is more than one deeper than the one before | unit |
| AC-57 | The pages named under "Headings", on `main` at the start of the slice and after it | they are looked at | they look the same | evaluator |
| AC-58 | Argus Review, view Passage, a value whose passage is longer than the box | Tab is pressed until the region "Page of the report" has the focus, then the down arrow | the region has scrolled | holdout |
| AC-59 | AC-58 | the page of the report is looked at | the focus ring is visible on all four sides | evaluator |
| AC-60 | Each other scroll area named in slice 4 | it is rendered | `tabindex="0"`, `role="region"` and the name of the table "Area, Name" | unit |
| AC-61 | Two scroll areas on one page | their names are read | they differ | unit |
| AC-62 | The pages of slice 4 at 390 px | they are looked at | nothing is wider than the screen, links and boxes as large as before or larger | evaluator |
| AC-63 | P1, Exclusions, without a rule | the rule "Coal revenue above %" 5 is added | the table reads Holdings 2 to 1, and the line "1 company out, 62.50% of the portfolio" | holdout |
| AC-64 | P1, a rule that takes out the cash row and Beta Steel | the line above the table is read | "1 company out", with the weight of both | unit |
| AC-65 | P1, the page Holdings, Sector Materials | the line about hidden rows is read | "1 company is hidden" | unit |
| AC-66 | P | the total of the list of portfolios is read | Holdings is the sum of the `holdings` of P1, P2 and P0 in the summary | unit |
| AC-67 | P1, its cash row | it is opened | the panel has "Exclude in simulation" (must not change) | unit |
| AC-68 | Two volumes that differ by 30,000 EUR, and two by 60,000 EUR | the difference is written | "EUR 0.0m" and "+EUR 0.1m" (must not change) | unit |
| AC-69 | The share 0.00000004 in a narrow cell of the heat map | the cell is read | "<0.0001" | unit |
| AC-70 | AC-14 | the part of `ballots:M1` is read through the API | 404 | holdout |
| AC-71 | AC-19 | `GET /api/inbox` as a second person | the task of the override is in `you` | unit |
| AC-72 | M1 over with one requested override | Research & Ballot of M1 is open | "The meeting was on 14 May 2025. 1 override waits for a second person. You can still record a rating." | unit |
| AC-73 | AC-14 | M1 itself is read through the API | `held` is true | holdout |
| AC-74 | A project with a saved list; another list with 0 companies is ticked alone | the button is read | "Add companies", disabled | unit |
| AC-75 | The same page while the count is loading | the button is read | "Add companies", disabled | unit |
| AC-76 | AC-44 | the active policy `voting_guidelines` is read through the API | the rationale still ends "(stewardship.engagement_escalation)." (must not change) | unit |
| AC-77 | AC-46 | the front card of the holder is read | it shows "sch_transition_capex" (must not change) | unit |
| AC-78 | AC-52 | the boxes are measured | each is 18 by 18 px | holdout |
| AC-79 | AC-58 | the accessible name of `.rv-page` is read | "Page of the report" | unit |
| AC-80 | `DESIGN.md` | it is read | it has the rules for a small amount, one blue button, 24 px, underlined links and the focus of scroll areas | unit |

Must not change: stored recommendations, ratings, policies and holdings; weights, volumes, coverage and emissions; what a button does; the number of open votes of a meeting that is not over; the Inbox task of a requested override; the search for a schema by its id.
