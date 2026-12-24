# Engagement case studies: one clean page from the engagement record

Status: Draft 2026-12-22
Slug: `engagement-case-studies`
Risk: slices 1 to 3 `risk:normal`. No new table or column, no Alembic revision, no new dependency, no model.
Size: `M`, three slices, one PR each, in the order 1 → 2 → 3. Each PR says `Spec: engagement-case-studies` and lists its
rows in a line `Rows: AC-…`.
Depends: slice 2 needs slices 3 and 4 of `fast-rfp-and-reports` on `main` (report content, release check).

## Summary

For stewardship analysts and the people who show their work to senior management and clients. Any engagement becomes a
one-page case study: why, what we asked for, what happened when, what changed, what comes next. The app fills it from
the engagement record, says plainly what the record does not contain, a second person releases it, and it comes out as
PowerPoint, Word or PDF, alone or as a collection, named or anonymous.

## Basis (v2 `main` aa4d4fc4)

- `stewardship/case_study.py::case_study` returns plain text for closed issues only, through
  `GET /api/stewardship/case-study/{company_id}/{issue_id}`. It ignores objectives, rationale and milestones and prints the
  names of the people who decided. No screen shows it and there is no file.
- The record (`schemas/engagement.py`) holds what a case study needs: rationale, objectives with result and outcome,
  dated milestones and escalation steps, activities, commitments with evidence.
- Four-eyes rule `domains/stewardiq/rbac.py::check_approval`; phrase check `stewardship/style.py`; influence levels under
  review are masked in the view `v_voice_layer_a_external` (`reporting/layer_a.py::is_held`).
- Demo engagements have the data source `mock_voice_seed`, `voice_demo` or `cockpit_demo` and are simulated.
- An issue has no close date. `close()` logs an activity `Outcome (<status>): <text>` and a status event; imported issues have
  neither. Imported companies often have no sector.

## Decisions taken (defaults; any can be changed before approval)

1. **No model.** The text comes from the record or from a person. The Ask skill `stewardship-case-study-draft` stays.
2. **Open engagements too.** They are marked "Ongoing".
3. **One text, two versions.** Named and anonymous are made from the same text. Each is released on its own; both can
   be released at the same time.
4. **A second person releases what people wrote.** Nobody releases a text or figure of their own. A case study nobody
   edited is the record as it stands; any approver may release it.
5. **Only released versions leave as finished files.** A draft can be downloaded and says so on the page.
6. **A gap is shown, not filled.** It blocks the release until a person writes the part.
7. **People are not named**, in either version. A name that is still in a text blocks the release.
8. **Simulated engagements and restricted companies** (`companies.is_restricted`) can be opened, never released. A
   company without a link to the company register counts as not restricted; the page says "Not linked to the register".

## Slice 1: content, editing, release

New package `arp/domains/stewardiq/case_studies/` (`content.py` pure code, `store.py`), exported through
`stewardiq.public`; router `arp/api/routers/stewardship_case_studies.py`. Stored in `app_documents`, namespace
`case_studies`, key = issue id (unique without the company). Every change runs inside `JsonDocumentRepo.update`, so
version check, checks and write are one step.

**The parts**, built from the record:

| Part | From the record | Limit | Empty when |
|---|---|---|---|
| Header | company; sector (record, else `companies.sector`, else left out); theme (FIR label, else the theme text); pillars; period; "Ongoing" (open, stalled), "Resolved" or "Closed" | theme 80 | never |
| Reason | `rationale`, else `source_detail` | 600 | both blank |
| Goal | `description` of every objective, with its target date | 600 | no objective |
| Timeline | date and kind only, never text of the record: "Opened"; "Milestone: contacted"; "Escalation: escalation to chair"; an activity by `activity_type`, else `type` ("Meeting"); "Commitment made", "verified", "missed"; "Resolved" or "Closed" | 8 entries | never |
| Result | per objective its result, influence level and `outcome`; verified and missed commitments with `evidence`; the closing text | 600 | none of these |
| Before and after | optional: one ledger field and two years, chosen by a person | one figure | not chosen, no problem |
| Next step | open issue: open commitments with their target date; closed issue: only "The engagement is closed." | 300 | open issue without an open commitment |

- **Timeline** by date. More than 8 entries: the first and the last, then up to 6 in this order of priority: escalation
  steps, commitments, milestones, activities, the latest first within a kind; then "and <n> further entries", n = all −
  8. On the same day the order is Opened, escalation, commitment, milestone, activity, Closed; an item without a date
  is left out, except Closed. An activity whose summary starts with `Outcome (` is no entry; for a closed issue the
  text of the latest one after `): ` is the closing text.
- **Close date:** the `at` of the issue's last `issue_status_changed` event to resolved or closed. Without one the last
  entry is "Closed, date not recorded" and the period ends with "closed".
- **Influence level:** the level of the VOICE rule (spec `voice-influence`, decision 12) once the goal is closed, never a stored
  assessment or `Objective.influence_level`. Goal open or without a level: nothing is shown. Released texts stay as they are.
- **People.** In texts of the record, the full name of a contact becomes the contact's role, and the values of
  `logged_by`, `decided_by`, `validated_by` and `recorded_by` with at least 4 characters become "a colleague". Texts
  written in the case study are not changed, only checked (`person`).

**Figure.** The company in the ledger is `stw_companies.company_uuid`; without it no figure can be chosen. Per year the
fact with the latest `period_end` counts; where a field has several bases, the choice names one. Allowed are facts with
the status `approved`, `edited` or `auto_accepted`, not simulated, not from a source with the licence `internal_only`.
The change is calculated on `canonical_value`: percent with one decimal, "n/a" from 0. Shown are both values, unit and
source.

**Editing.** `PUT /api/stewardship/case-studies/{company_id}/{issue_id}` (analyst) with `{"version": n, "texts":
{"theme" | "reason" | "goal" | "result" | "next_step": str | null}, "figure": {"field_id", "basis", "year_from",
"year_to"} | null}`. Only the keys sent change; a text longer than its limit is 422; `null` goes back to the record.
`version` is 0 before the first save and goes up by 1 with each; an old one is 409 with the current state. Each text
and the figure keep the user ids of everyone who wrote them since the part last followed the record; saving the stored
value again adds nobody, `null` clears the list. `version` is a counter in the document, not `app_documents.version`;
release and withdrawal do not change it. Parts nobody wrote follow the record.

**Problems**, computed on every read:

| Code | When |
|---|---|
| `gap` | a part is empty |
| `too_long` | a part from the record is longer than its limit |
| `number` | a number in a person's text that is in no text of the record, no full date or year of it and not in the figure; compared by value (`1,000` = `1000`), and the day or month of a date alone does not count |
| `phrase` | a phrase of the active blocklist (`phrase_blocklist`) |
| `person` | the full name of a contact or colleague of the record, or a word of at least 4 letters from it, stands in a text as a whole word; words of 5 letters or more in any case. User ids are split at every character that is no letter (`k.weber`) |
| `figure` | a chosen value is missing, not allowed or without a canonical value, or the two canonical units differ |
| `simulated`, `restricted` | see decision 8 |
| `name` | anonymous version only: the company can still be found in it |

**Anonymous version.** Company names (`stw_companies`, `companies` and companies merged into it; each also without its
legal form: AG, SE, KGaA, plc, Inc, Corp, Ltd, NV, SA, SpA, AB, ASA, Oyj) and all values of ISIN, LEI and TICKER, also
expired ones, become "the company". Names and tickers with fewer than 4 letters only match as whole words in the same
case; tickers under 3 letters are left alone. The header reads "<Sector> company", without a sector "A company". The
source of a figure reads "Company report" or "Data provider"; evidence loses everything before the quote, in both forms
of `evidence_text` (`<title>, page n: ` and `<title>: `). Ids are not part of the content. `name` is the problem when,
after this, there is still text in the form of an ISIN or LEI, or a word of at least 4 letters from a company name, in
any case, that is not in the list of general words in `content.py` (steel, energy, group, holding, bank, …) or in the
sector name.

**Release.** `POST /api/stewardship/case-studies/{company_id}/{issue_id}/release` with `{"content_sha256": …,
"anonymous": bool, "identity_checked": bool}`. Order: 404; 409 when the content is not the one the person saw;
`check_approval` with all these writers of the texts and the figure as authors and the action `releasing a case study`
(403); 409 with the problems of this version when there are any; 422 when `anonymous` and `identity_checked` is not
true ("Nothing in the text points to the company"). The content is frozen in the slot `named` or `anonymous` with
releaser and time, and replaces the older one there. `content_sha256` covers all parts, the figure and the influence
levels of that version. `POST …/withdraw` on the same path (approver) with `{"anonymous": bool}` empties the slot; an
empty slot is 404. The current text is not touched by either.

**Reading.** Every signed-in person. `GET /api/stewardship/case-studies/{company_id}/{issue_id}` returns `version`, for
`named` and `anonymous` each the current `content`, `content_sha256`, `problems` and `released` (content, by, at,
`record_changed`) or null. `record_changed`: the parts compiled from the record differ from those at the release; a
person's text does not count. `GET /api/stewardship/case-studies` lists all issues with company, theme, period, number
of problems and which slots are released; the number of queries does not grow with the number of issues.

## Slice 2: the files

- `GET /api/stewardship/case-studies/{company_id}/{issue_id}/file?format=pptx|docx|pdf&anonymous=bool&draft=bool`.
  Without `draft` the released content of that slot, 404 when empty. With `draft=true` the current content (analyst),
  marked "Draft, not released"; gaps read "Not in the record".
- `POST /api/stewardship/case-studies/collection` (every signed-in person) with `{"items": [{"issue_id", "anonymous"}],
  "format"}`: 1 to 50, each issue once (422), each slot released (409 naming the issue).
- **One page each:** PowerPoint one 16:9 slide, Word and PDF one A4 page. Header band; left column reason, goal and
  next step; right column timeline and result; below that before and after as two figures with the change. Look: the
  house deck (`reporting/house_style.py`), for Word the existing document style. No font under 9 pt.
- Own renderers `arp/reporting/standard/one_page_{pptx,docx,pdf}.py`; content model (`ReportContent`, texts as
  `Quoted`) and release check are those of `fast-rfp-and-reports`. Its 90-character rule does not apply here: the
  limits per part make every page fit. The change is a `Num` with a ratio formula; this slice adds it to the release
  check: (b − a) ÷ a from the raw values, relative difference at most 1e-9, reason `total`. The last line reads "Data
  as of <date>." with the day of the release, in a draft and on a collection's cover the day of the download, and names
  the number of checked figures only when there is one.
- An anonymous file is also searched, with document properties and notes, for the names and identifiers above; a hit is
  a miss (409, no file). In a collection every anonymous page with its notes and contents line, and the document
  properties, are searched for the company of that page. One company both named and anonymous in one collection is 422.
  File and collection check `is_restricted` again: 409, also for a released version, which stays stored. File names:
  `case-study-<company>.<ext>`, anonymous `case-study.<ext>`, collections `case-studies.<ext>`.
- **Collection:** a cover with the number of case studies and themes, a contents page, then one page each in the order
  sent. Anonymous ones are headed "Company A", "Company B" by first appearance, the same company with the same letter.
- **Speed**, release check included: PowerPoint and Word at most 5 s, PDF 10 s, a collection of 20 at most 30 s.

## Slice 3: the screen

`#/engagements/case-studies`, a third tab "Case studies" on the Engagements page;
`#/engagements/case-studies/<company_id>/<issue_id>` one case study (`App.tsx` passes all route parameters to the
page).

- **List:** company, theme, period, released versions, problems; filter by theme and "released only"; tick boxes and
  "Download collection" with format and "anonymous", active when every ticked one has that version released, else with
  the reason next to it.
- **Case study:** the page with its parts in the order and columns of the file; each part editable in place, the
  record's own text one click away ("Back to the record"). A gap is an amber box that says what is missing and links to
  the engagement. Beside it the switch named / anonymous, the problems, the figure, and "Release" for an approver who
  wrote nothing in it.
- "Case study" on the engagement's panel opens it. `record_changed` shows "The record has changed since the release."

## Non-goals

- Text written by a model, translations, photos, logos, client layouts, sending.
- Changing the engagement record from the case study. New record fields.
- The old text route and `reporting/layer_b` stay as they are.
- Finding out whether an anonymous text gives the company away by its facts: the releasing person confirms that.

## Superseded rows

None.

## Test setup

Holdout rows create the records through `ARP_POSTGRES_DSN` and clean them up. "Issue X": company `Alpha Steel AG`, ISIN
`DE000A0TEST1`, sector `Steel`; opened 2025-02-03, rationale `No target for scope 1 emissions.`; contact
`Erika Muster`, role `Chair`; objective `Set a 2030 target`, target date 2026-06-30, result `achieved`, outcome
`Target of 30 % published.`; meeting on 2025-04-10 with the summary `Met Erika Muster.`; commitment `Publish a target`, made
2025-04-10, verified 2026-04-20, evidence `Report 2025`; closed by a status event of 2026-05-04 with the activity
`Outcome (closed): Target set.`; data source `app`. "CS" = `/api/stewardship/case-studies/{company}/{issue}` of issue X
unless said otherwise; without "anonymous" the named version is meant.

## Acceptance

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|---|-------|------|--------------------------|------------|
| AC-1 | 1 | issue X, nothing saved | `GET` CS | version 0; reason `No target for scope 1 emissions.`; next step `The engagement is closed.`; no problems | holdout |
| AC-2 | 1 | same | read goal and result | the goal contains `Set a 2030 target` and `2026-06-30`; the result contains `Target of 30 % published.`, `Report 2025` and `Target set.` | holdout |
| AC-3 | 1 | same | read the timeline | 2025-02-03 Opened; 2025-04-10 Commitment made; 2025-04-10 Meeting; 2026-04-20 Commitment verified; 2026-05-04 Closed; nothing else | holdout |
| AC-4 | 1 | same | search the whole response | `Met Erika Muster.` is not in it | holdout |
| AC-5 | 1 | issue X without rationale and source detail | `GET` CS | the reason is empty; the only problem is `gap` for `reason` | holdout |
| AC-6 | 1 | issue X without objective | `GET` CS | problem `gap` for `goal` | unit |
| AC-7 | 1 | issue X with the outcome `Erika Muster agreed.` | `GET` CS | the result contains `Chair agreed.`; no problem `person` | holdout |
| AC-8 | 1 | issue X with the outcome `Ms Muster agreed.` | `GET` CS | one problem `person` with `Muster` | holdout |
| AC-9 | 1 | contact `Li Wu`; a person wrote `Li Wu agreed.` | `GET` CS | problem `person` | unit |
| AC-10 | 1 | `logged_by` `k.weber`; a person wrote `Weber agreed.` | `GET` CS | problem `person` | unit |
| AC-11 | 1 | an issue closed by `k.weber` with `Agreed with k.weber.` | `GET` CS | the result contains `Agreed with a colleague.` | unit |
| AC-12 | 1 | an open issue with an open commitment due 2026-12-01 | `GET` CS | status `Ongoing`; the next step contains the commitment and `2026-12-01` | unit |
| AC-13 | 1 | an open issue without a commitment | `GET` CS | problem `gap` for `next_step` | unit |
| AC-14 | 1 | an open issue with 30 activities (the last entry is one), 5 milestones, 2 escalation steps | `GET` CS | 8 entries: Opened, 2 escalations, the 4 latest milestones, the last activity; `and 30 further entries` | unit |
| AC-15 | 1 | an imported closed issue without a status event | `GET` CS | the last entry is `Closed, date not recorded` | unit |
| AC-16 | 1 | an objective with a stored assessment and no level by the VOICE rule | `GET` CS | no influence level for it | unit |
| AC-17 | 1 | a closed objective with level 3 by the VOICE rule and a stored assessment of 2 | `GET` CS | the influence level is 3 | unit |
| AC-18 | 1 | issue X with a goal of 3,000 characters in the record | `GET` CS | problem `too_long` for `goal` | unit |
| AC-19 | 1 | issue X | analyst: `PUT` CS version 0, reason `Emissions had no target.` | version 1; the reason is this text | holdout |
| AC-20 | 1 | same | `PUT` with version 0 again | `409` with version 1 and the text of the first save | holdout |
| AC-21 | 1 | same | `PUT` version 1 with `reason: null` | the reason is `No target for scope 1 emissions.` | unit |
| AC-22 | 1 | issue X | `PUT` the result `Emissions fell by 45 %.` | one problem `number` with `45` | holdout |
| AC-23 | 1 | issue X (dates with the day 20) | `PUT` the result `Emissions fell by 20 %.` | problem `number` with `20` | unit |
| AC-24 | 1 | issue X | `PUT` the reason `Scope 1 had no target.` | no problem | unit |
| AC-25 | 1 | issue X | `PUT` a reason of 601 characters | `422` | unit |
| AC-26 | 1 | viewer | `PUT` CS | `403` | unit |
| AC-27 | 1 | scope 1 of 2024 = 100 t and 2026 = 80 t, both approved | `PUT` this figure | both values with unit and source; change `-20.0 %` | holdout |
| AC-28 | 1 | 2024 = 100 t, 2026 = 0.08 kt | `PUT` this figure | change `-20.0 %`, no problem | unit |
| AC-29 | 1 | canonical units `t` and `EUR` | `PUT` this figure | problem `figure` | unit |
| AC-30 | 1 | the 2026 value is `pending_review` | `PUT` this figure | problem `figure`; the value is not in the response | unit |
| AC-31 | 1 | the 2026 value comes from a source with the licence `internal_only` | `PUT` this figure | problem `figure` | unit |
| AC-32 | 1 | the values 0 and 80 | `PUT` this figure | change `n/a`, no problem | unit |
| AC-33 | 1 | analyst A wrote the reason, B (approver) the goal | B releases | `403` `Four-eyes rule: releasing a case study needs an approver who is not an author` | holdout |
| AC-34 | 1 | version released with A's reason; then C writes the goal | A (approver) releases | `403` | unit |
| AC-35 | 1 | approver B wrote the reason, analyst A changed one word of it | B releases | `403` | unit |
| AC-36 | 1 | issue X with a text by A | approver B releases with the current `content_sha256` | `released` holds the content, B and the time; the list shows it | holdout |
| AC-37 | 1 | issue X, nothing saved | approver B releases | `200` | unit |
| AC-38 | 1 | same, after that release | `PUT` with version 0 | version 1 | unit |
| AC-39 | 1 | issue X with a text by A | approver B releases with an older `content_sha256` | `409`; nothing released | holdout |
| AC-40 | 1 | a case study with a gap | approver B releases | `409` with the problem; nothing released | holdout |
| AC-41 | 1 | a text with a phrase from the active blocklist | approver B releases | `409` with the problem `phrase` | unit |
| AC-42 | 1 | an issue with the data source `mock_voice_seed` | approver B releases | `409` with the problem `simulated` | holdout |
| AC-43 | 1 | the company is restricted | approver B releases | `409` with the problem `restricted` | unit |
| AC-44 | 1 | a released case study | the objective's outcome in the record changes | `released` is unchanged; `record_changed` true | holdout |
| AC-45 | 1 | released with a person's reason, the record unchanged | `GET` CS | `record_changed` false | unit |
| AC-46 | 1 | a released case study | an analyst edits it | the released content is still returned, the current content has the new text | unit |
| AC-47 | 1 | named and anonymous released | approver withdraws the anonymous one | the named one is still released | unit |
| AC-48 | 1 | issue X | read the anonymous version | `Alpha` and `DE000A0TEST1` are nowhere in its content; header `Steel company`; no problems | holdout |
| AC-49 | 1 | issue X without a sector | read the anonymous version | header `A company` | unit |
| AC-50 | 1 | a figure from the document `Alpha Steel Annual Report` | read the anonymous version | the source is `Company report` | unit |
| AC-51 | 1 | evidence `Alpha Steel Annual Report, page 12: "Target set"` | read the anonymous version | the result contains `"Target set"` and not `Alpha` | unit |
| AC-52 | 1 | evidence `Alpha Steel Annual Report: "Target set"` | read the anonymous version | the result contains `"Target set"` and not `Alpha` | unit |
| AC-53 | 1 | a company `Thyssen Krupp AG`; a person wrote `Krupp agreed.` | read both versions | anonymous: problem `name` with `Krupp`; named: no problem | unit |
| AC-54 | 1 | a company `Aker BP ASA`; a person wrote `Aker agreed.` | read the anonymous version | problem `name` with `Aker` | unit |
| AC-55 | 1 | a company without a register link; a person wrote its ISIN | read the anonymous version | problem `name` | unit |
| AC-56 | 1 | a company with the ticker `ALL`; the text `All sites are covered.` | read the anonymous version | the text is unchanged | unit |
| AC-57 | 1 | issue X, anonymous, no problems | release without `identity_checked` | `422` | unit |
| AC-58 | 1 | signed in | an unknown issue | `404` | holdout |
| AC-59 | 1 | 20 and 200 issues | `GET` the list | the same number of database queries | unit |
| AC-60 | 1 | must not change: a closed issue | `GET /api/stewardship/case-study/{company}/{issue}` | same body as on `aa4d4fc4` | unit |
| AC-61 | 1 | state rule C1: released content never changes; it is only replaced by a release or removed by a withdrawal | any order of edits, record changes, releases, withdrawals | C1 holds in the new file `backend/tests/state_models/test_case_study.py` | unit |
| AC-62 | 1 | state rule C2: nobody whose text or figure is in the content releases it | same | C2 holds in the same file | unit |
| AC-63 | 2 | issue X released | the file in each format | `200`; the text contains `Alpha Steel AG`, `Set a 2030 target` and `Target of 30 % published.` | holdout |
| AC-64 | 2 | same | count slides and PDF pages | one slide; one page | holdout |
| AC-65 | 2 | issue X, not released | the file without `draft` | `404` | holdout |
| AC-66 | 2 | same | analyst: `draft=true` | the text contains `Draft, not released` | holdout |
| AC-67 | 2 | same | viewer: `draft=true` | `403` | unit |
| AC-68 | 2 | issue X released anonymously | the file in each format | neither the text nor the document properties nor the file name contain `Alpha` or `DE000A0TEST1` | holdout |
| AC-69 | 2 | the renderer is made to write the company name into the notes | get an anonymous deck | `409`, no file | unit |
| AC-70 | 2 | every part at its limit, 8 timeline entries, a figure | PowerPoint and PDF | one slide, one page; no slot overflows; no text under 9 pt | unit |
| AC-71 | 2 | same | the Word file opened in LibreOffice | one page | evaluator |
| AC-72 | 2 | a figure 100 and 80 whose change holds −0.25 and is rendered as `-25.0 %` | the release check | one miss `total` | unit |
| AC-73 | 2 | a case study without a figure, released on 2026-05-10 | the last line of the file | exactly `Data as of 2026-05-10.` | unit |
| AC-74 | 2 | X named, Y anonymous, Z named, all released | a collection as `pptx` | 5 slides: cover, contents, X, `Company A`, Z | holdout |
| AC-75 | 2 | two anonymous case studies of one company | a collection | both are headed `Company A` | unit |
| AC-76 | 2 | one company, one case study named and one anonymous | a collection | `422` | unit |
| AC-77 | 2 | the company name is written into the contents line of an anonymous page | a collection | `409`, no file | unit |
| AC-78 | 2 | a released case study whose company becomes restricted | the file | `409` | unit |
| AC-79 | 2 | same | a collection with it | `409` naming the issue | unit |
| AC-80 | 2 | one of two was never released | a collection | `409` naming that issue | holdout |
| AC-81 | 2 | 51 issues | a collection | `422` | unit |
| AC-82 | 2 | the same issue twice | a collection | `422` | unit |
| AC-83 | 2 | `python scripts/case_study_speed.py` creates 20 full case studies, releases them and removes them at the end | run it | slowest of 5: collection in each format at most 30 s, one PowerPoint or Word at most 5 s, one PDF at most 10 s | evaluator |
| AC-84 | 3 | journey: issue X without rationale; an analyst and an approver | the analyst opens Engagements, "Case studies", X and writes the reason; the approver releases it and downloads the PowerPoint | the list shows it as released; the file contains the reason | holdout |
| AC-85 | 3 | journey: two released case studies | tick both in the list, "Download collection" | a file with 4 slides is downloaded | holdout |
| AC-86 | 3 | demo pack | list and case study at 1440 and 390 px, dark and light | no horizontal page scroll; the gap is amber; the parts have the order and columns of the file | evaluator |
| AC-87 | 3 | one without a released version is ticked | look at "Download collection" | it is disabled and the reason stands next to it | unit |
| AC-88 | 3 | the approver wrote one of the texts | open the case study | "Release" is not offered; the page says why | unit |
