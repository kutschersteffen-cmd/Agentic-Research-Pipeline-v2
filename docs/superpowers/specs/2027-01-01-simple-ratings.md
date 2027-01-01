# Simple ratings: points for each yes, categories such as LEADER

Status: approved by Steffen on 2027-01-01 (decision card, PR 1589). He asked on 2027-01-01 for a transition rating with categories of his own, for example 30 yes for `LEADER`, and approved the prototype the same day (decision card "Ja, alles so").
Slug: `simple-ratings`
Risk: `risk:normal` for both slices. No migration.

Built after `2027-01-01-rule-core.md` ("the core spec") and `2027-01-01-formula-specialist.md` ("the specialist spec"), as Steffen decided on the card of 19:14. The look comes from the prototype, screen `Transition rating`; `DESIGN.md` wins.

The backend still has the rating builder of `2026-12-06-rating-builder-2.md` with pillars, weights and letters; its screens were removed on 2026-12-22. This spec adds a simpler kind of rating with a screen: questions that are answered yes or no, points for each yes, and categories by points.

## Goals

1. An analyst builds a rating without a developer: questions, points, categories, exceptions.
2. A missing answer is never counted as no. The category stays open only if the missing answers could change it.
3. Every category can be traced to the questions, the stored values and their quotes.
4. A released rating stands on the company page.

## Non-goals

- Weights, pillars, ranks among companies, and a screen for the old format. Old ratings and their API stay as they are.
- Negative points, points for levels or numbers other than through a yes/no formula.
- Values of earlier years in a question: `year_before`, `falls`, `rises`, `value_in`, `nearest`, `total`. The prototype's questions `Cuts at least 40 % by 2030` and `Emissions fell over the year` therefore wait until a rating can read calculated fields.
- Changing one company's category by hand. The answer behind it is corrected where it was read.
- Voting rules or engagement that read the rating; YAML files for ratings.
- A ready-made Transition rating. Which questions count is the analysts' decision.

## The rating

A definition of this kind has `questions`:

```json
{"questions": [{"id": "q1", "topic": "Targets", "name": "Target for 2030", "points": 1, "formula": "[Target for 2030]"}],
 "categories": [{"name": "LEADER", "from": 1}, {"name": "LAGGARD", "from": 0}],
 "exceptions": [{"question": "q1", "at_most": "LAGGARD"}]}
```

- **Questions**: 1 to 100, each with a topic and a name (1 to 100 characters, the name unique in the rating whatever the capitals), whole points from 0 to 10, and a formula of the core that gives yes or no. A yes/no field alone is enough; `= yes` is added, as elsewhere.
  A formula reads every live field of the kinds number, amount, percentage, yes/no, choice, text and date of all schemas, with or without a value. A name that several fields have is written as `[<field id>]`, as the core does, also in the texts that ARP gives back. Allowed are all functions but `answer`, `year_before`, `falls`, `rises`, `value_in`, `total`, `nearest`, `peer_rank` and `shares`, which give `<function> cannot be used here.`
- **Categories**: 2 to 10, each with a name (1 to 30 characters, unique whatever the capitals) and the whole number of points from which it counts, each number once, one of them 0, none above the sum of all points.
- **Exceptions**: 0 to 5. When the answer to the question is no, the category is at most the named one. They apply in the order of the list.

**Result of a company.** The values are those of today's ratings: the newest approved, accepted or corrected value of a field, not older than a year behind the company's newest. Each question is `yes`, `no` or `open` (undecided, with the core's reason).

- `points_low` is the sum of the points of the yes answers, `points_high` adds the open ones.
- The category of a number of points is the highest one that it reaches.
- `best` is the category of `points_high`, `worst` that of `points_low`; then the exceptions: an exception whose answer is no limits both, one whose answer is open limits `worst` only. `limited_by` names each question that lowered `best` or `worst` at its turn.
- When `best` and `worst` are the same, this is the `category`. Else `category` is null and the company is open between the two.
- Each open answer counts on its own, also when two questions read the same field.
- `found([F])` is no when ARP has no stored value of F. So `found` asks whether ARP has a value, not whether the report was read.
- A rating covers the companies with a stored value for at least one field that its questions read.

**Storage.** A version is a row of `scorecards`, as today's ratings: `groups_jsonb` holds the questions with their trees, `rating_scale_jsonb` the categories, `conditional_functions_jsonb` `{"format": 3, "exceptions": […]}`, `indicator_rules_jsonb` `{}`. Draft, versions and release are today's: an analyst edits the draft, an approver releases it, a released version never changes.

**API**, the calls of today's `/api/ratings`. A body whose `definition` has `questions` is of this kind, one with `pillars` of the old one. A rating keeps its kind: 422 `This rating has another form. Create a new one.`

- `POST`, `PUT`, `POST /preview`, `GET /{id}`, `GET …/results`, `…/results.csv`, `…/ratify` work for both. A formula goes in and comes out as text with today's field names.
- A row of `companies` has `issuer_ref`, `company`, `points_low`, `points_high`, `category`, `best`, `worst`, `limited_by` (names of questions) and `answers: [{id, answer, reason, inputs: [{field_id, name, value, status, citation}]}]`. Rows are sorted by `points_low`, highest first, then by name.
- `POST /preview` answers `{errors, companies}`, `errors` empty for a valid definition. It also takes one with mistakes: `errors` `[{question, message, start, end}]` and no companies; for a mistake in the categories or exceptions `question` is null. Saving with a mistake: 422 with the first message: questions from top to bottom (topic, name, points, formula), then categories, then exceptions; in each group first the number of entries, then the entries from top to bottom, then the rules across entries.
- The CSV has one line per company: `company`, `issuer_ref`, `points_low`, `points_high`, `category`, `best`, `worst`, one column per question, headed by its name, with `yes`, `no` or nothing, then `rating_version` and `rating_status`.
- `GET /by-company/{ref}` adds `category`, `best`, `worst` and `kind` (`points` or `letters`); for `points` `letter` and `score` are null and `provisional` is false, for `letters` the first three are null.
- Overrides of a rating of this kind: 422 `This rating has no overrides. Correct the answer instead.`
- `POST /api/ratings/start` `{schema_id}` -> `{questions}`: one question with 1 point for every yes/no field in the newest version of the schema, topic the field's group or `General`, name the field's name. Role `analyst`, 404 for an unknown schema; it stores nothing.
- `GET /api/ratings/formula-fields` -> `[{field_id, name, kind, unit, allowed_values, schema}]` for the suggestions, which show the schema beside the name. `GET /api/ratings/fields` stays as it is.
- `POST /api/ratings/specialist`, role `analyst`: body and answer of the specialist spec for a formula that gives yes or no. The model gets the fields that have a counted value for at least one company and those that `current` reads, with the values of all companies. A name that several fields have is sent as `[<field id>]` with its name and schema.

| Mistake | Message |
|---|---|
| a formula | the core's message; for a number or text `A question needs yes or no.`; an unknown name `There is no field “<name>”.` |
| number of entries | `A rating has 1 to 100 questions.`, `A rating has 2 to 10 categories.`, `A rating has at most 5 exceptions.` |
| names | `A question has no topic.`, `A name or topic is limited to 100 characters.`, `A category name is limited to 30 characters.`, `A question has no name.`, `Two questions are called “<name>”.`, `A category has no name.`, `Two categories are called “<name>”.` |
| points of a question | `The points of “<name>” must be a whole number from 0 to 10.` |
| categories | `A category must start at a whole number from 0.`, `Two categories start at <n> points.`, `One category must start at 0.`, `No company can reach <n> points. The questions give at most <m>.` |
| an exception | `The exception names a question or category that does not exist.` |

## On the screen

**Page** `#/transition/ratings`, `Ratings`, in Design Studio after `Reference Tables`. The list has every rating of this kind with name, state and number of companies per category, and `New rating`. A new rating starts empty or `From a schema`, which fills the questions with `POST /start`.

**A rating** `#/transition/ratings/{id}` shows from top to bottom:

1. Name, state (`Draft of version 2`, `Released, version 1`), `Discard changes`, `Save draft`, `Release`, `Export CSV`.
2. `Categories`: name, `From points`, number of companies, `Add category`.
3. `Exceptions`: `At most <category> when the answer is no: <question>`, `Add exception`.
4. `Companies`: points (`27` or `28 to 33`), category (`Open: ADVANCED or LEADER` with the amber dot), and why. A category that differs from the released version shows the released one struck through before it.
5. `Questions` by topic, each with its points. A click on a question opens its name, topic, points and formula in the panel on the right, with `Remove`; `Add question` opens an empty one with 1 point. `Ask the specialist` stands there as in the other editors.

`Discard changes` drops what is not saved. `Save draft` changes the draft, or makes the next version when the newest one is released. `Release` is off while something is not saved. Leaving with changes asks `Discard your changes?`

Results follow while the person types, through `/preview`. A click on a company opens the panel: the category, the points per topic, and every question with `Yes`, `No` or, when it is open, `Not found` for a missing value and `Open` for another reason, the value, and the quote with its page.
`Why` has these parts, each only where it applies, joined by full stops:

1. `<best by points> by points, limited because “<question>” is no`, for each exception of `limited_by` whose answer is no
2. `“<question>” is open and could limit to <at_most>`, for each one whose answer is open
3. `Open answers: <n>`, with `, no effect on the category` when there is a category
4. without 1 to 3: `<n> of <m> answers are yes`

`Release` asks first: `Release version 1?` the first time, else `Companies with another category: <n>.` A company counts when its `category`, `best` or `worst` differs or only one of the two versions covers it. Without the role `approver` the button is off.

**Company page**: in the figure `Rating` and the line `Plan rating` of `Overview` and in the ratings of the ledger, a rating of this kind shows its category, or `Open: <worst> or <best>`, in place of a letter. Which rating each place picks stays as it is. From slice 2 on the category leads to `#/transition/ratings/{id}?company=<issuer_ref>`, the rating with this company open.

`GET /api/rules` of the specialist spec also lists each rating of this kind: kind `rating`, label `Rating`, `belongs_to` `Ratings`, `visible_in` `Company page, Overview`, `state` as for a calculation, `href` its page.

## Slices

| Slice | PR content | Rows |
|---|---|---|
| 1 | the new kind in `/api/ratings`, CSV, company page | AC-1 to AC-21b |
| 2 | the page `Ratings`, its links, the specialist, the list `All rules` | AC-22 to AC-32 |

## Supersedes

- Core spec, "Ratings": its last two sentences. Steffen decided on 2027-01-01 that the rating screens come back after the core, and approved this simpler form.
- Specialist spec: AC-38, where `Ratings` stands after `Reference Tables` from slice 2 on.

## Acceptance

Unless a row says otherwise: the app as `backend/scripts/e2e_stack.sh up` starts it, role `approver` without sign-in, 1440 × 960. Every field, company and value is added by the test, as approved facts for 2025 with a quote and page 12. Results are those of these four companies. Names of fields, schemas and companies carry a suffix of their own in each test, which the rows leave out, also in formulas and messages. Names of questions and categories carry none, unless ARP takes them from the fields.
`R` has the questions `q1` to `q4`, each with 1 point: `Target for 2030` (topic `Targets`), `Plan approved` (`Plan`) and `Board oversees climate` (`Board`) on the yes/no fields of these names, and `Coal exit by 2030` (`Plan`) with the formula `[Coal exit year] <= 2030`; the categories `LEADER` from 3, `FOLLOWER` from 2, `LAGGARD` from 0; no exceptions.

| Company | Target for 2030 | Plan approved | Board oversees climate | Coal exit year |
|---|---|---|---|---|
| Alpha | yes | yes | yes | 2029 |
| Beta | yes | yes | none | none |
| Gamma | no | yes | yes | 2028 |
| Delta | no | no | no | none |

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|---|-------|------|--------------------------|------------|
| AC-1 | 1 | `R` | preview | Alpha 4 to 4, `LEADER`; Gamma 3 to 3, `LEADER`; Delta 0 to 1, `LAGGARD` | holdout |
| AC-2 | 1 | `R` | preview | Beta 2 to 4, `category` null, `best` `LEADER`, `worst` `FOLLOWER` | holdout |
| AC-3 | 1 | `R` with `LEADER` from 4 | preview | Gamma `FOLLOWER` | holdout |
| AC-4 | 1 | `R` with the exception `q1`, at most `FOLLOWER` | preview | Gamma `FOLLOWER`, `limited_by` `["Target for 2030"]`; Alpha `LEADER`, `limited_by` empty | holdout |
| AC-5 | 1 | `R` with `FOLLOWER` from 1 and the exception `q3`, at most `LAGGARD` | preview | Beta `best` `LEADER`, `worst` `LAGGARD`, `limited_by` `["Board oversees climate"]` | holdout |
| AC-5b | 1 | `R` with the exceptions `q1`, at most `FOLLOWER`, then `q1`, at most `LAGGARD`; then in the other order | preview | Gamma `LAGGARD` both times; `limited_by` names `Target for 2030` twice, then once | holdout |
| AC-6 | 1 | `R` with `q2` at 3 points | preview | Delta 0 to 1; Beta 4 to 6, `LEADER` | holdout |
| AC-7 | 1 | `R` | preview | `errors` is empty; Delta's answer to `q4` is `open` with a `reason` that names `Coal exit year`; Alpha's is `yes` with the input 2029, its quote and page 12 | holdout |
| AC-8 | 1 | `R` with `q4` as `found([Coal exit year])` | preview | Beta's answer to `q4` is `no` | holdout |
| AC-9 | 1 | `R` with `q4` as `[Coal exit year]`; as `[Coal exit] <= 2030`; as `falls([Coal exit year], 3)` | preview | `errors` has one entry with `question` `q4`: `A question needs yes or no.`; `There is no field “Coal exit”.`; `falls cannot be used here.`; `companies` is empty | holdout |
| AC-9b | 1 | two schemas that both have a field `Plan approved` | preview `R`; then with `q2` as `[<id of the first>]`; save and `GET /{id}` | `errors` has one entry for `q2`; then none; the formula comes back with this id | holdout |
| AC-10 | 1 | `R` without a category from 0; with `LEADER` from 5; with a further category `MIDDLE` from 2; with `Leader` from 1 beside `LEADER`; with `LAGGARD` as the only category | `POST /api/ratings` | 422 each: `One category must start at 0.`; `No company can reach 5 points. The questions give at most 4.`; `Two categories start at 2 points.`; `Two categories are called “Leader”.`; `A rating has 2 to 10 categories.` | holdout |
| AC-12b | 1 | `R` saved; a rating with pillars saved | `PUT` each with the other's definition | 422 `This rating has another form. Create a new one.` both times | holdout |
| AC-11 | 1 | `R` with points 11 for `q1`; with two questions `Plan approved`; with an exception on `q9` | `POST /api/ratings` | 422 each: `The points of “Target for 2030” must be a whole number from 0 to 10.`; `Two questions are called “Plan approved”.`; `The exception names a question or category that does not exist.` | holdout |
| AC-12 | 1 | `R` saved and released | `PUT` its version 1; then `POST …/versions` with `LEADER` from 4 | 409 `scorecard version 1 is ratified`; 201 with version 2 as draft, version 1 unchanged | holdout |
| AC-13 | 1 | `R` saved | release as `analyst`; as `approver` | 403; 200 | unit |
| AC-14 | 1 | `R` released, then a draft version 2 with `LEADER` from 4 | `GET /by-company` of Gamma | one entry with version 1, `category` `LEADER`, `kind` `points`, `letter` null, `provisional` false | holdout |
| AC-15 | 1 | `R` saved | `GET …/results.csv` | the header is `company,issuer_ref,points_low,points_high,category,best,worst,Target for 2030,Plan approved,Board oversees climate,Coal exit by 2030,rating_version,rating_status`; Beta's line is `Beta,<ref>,2,4,,LEADER,FOLLOWER,yes,yes,,,1,draft` | holdout |
| AC-16 | 1 | `R` saved | `POST …/overrides` | 422 `This rating has no overrides. Correct the answer instead.` | holdout |
| AC-17 | 1 | a schema with 3 yes/no fields, two in the group `Targets` and one without a group, and one number, none with a value | `POST /api/ratings/start`; preview of its questions with the categories `A` from 1 and `B` from 0 | 3 questions with 1 point, the fields' names, the topics `Targets`, `Targets`, `General`; `errors` empty | holdout |
| AC-18 | 1 | `R` saved, then the field `Plan approved` is renamed `Plan signed` | `GET /{id}`; results | the formula of `q2` names `Plan signed`; the results are the same | unit |
| AC-19 | 1 | must not change: a rating with pillars | preview, save, release, results, CSV, override, `GET /by-company` | as on `main`, besides the new keys of `/by-company`: `kind` `letters`, the other three null | holdout |
| AC-20 | 1 | `R` released | open the company page of Alpha and of Beta | the figure `Rating` shows `LEADER`; `Open: FOLLOWER or LEADER` | holdout |
| AC-21 | 1 | rule SR1: a released version never changes | any order of save, new version and release in a new model `backend/tests/state_models/test_simple_ratings.py` | SR1 holds | unit |
| AC-21b | 1 | rule SR2: a company page never shows a draft | the same | SR2 holds | unit |
| AC-22 | 2 | a schema with the yes/no fields `T1`, `T2`, `T3`; company One answers yes, yes, no, company Two no, no, yes | Journey: Design Studio, `Ratings`, `New rating`, `From a schema`, name it, `LEADER` from 2 and `LAGGARD` from 0, `Add exception` `At most LAGGARD` for `T3`, `Save draft`, `Release`, reload | the page shows `Released, version 1`, three questions and `LAGGARD` for both companies; the company page of One shows `LAGGARD` | holdout |
| AC-23 | 2 | `R` released | set `LEADER` to 4 on the page, without saving | Gamma shows `LEADER` struck through and `FOLLOWER`; after a reload `LEADER` is at 3 again | holdout |
| AC-24 | 2 | `R` | click Beta, then Alpha | `Open: FOLLOWER or LEADER`, `2 to 4` points, two answers `Yes` and two `Not found`; for Alpha `Target for 2030` shows `Yes`, its quote and page 12 | holdout |
| AC-25 | 2 | `R` with the exception of AC-4; with that of AC-5 | look at `Why` of Gamma; of Beta | `LEADER by points, limited because “Target for 2030” is no`; `“Board oversees climate” is open and could limit to LAGGARD. Open answers: 2` | holdout |
| AC-26 | 2 | `R` | add a question `Early exit` with `[Coal exit year] < 2029` in the topic `Plan`, save, reload | it stands in `Plan` with 1 point; Gamma has 4 points | holdout |
| AC-27 | 2 | `R` with `LEADER` set to 9 | look at the page | the message `No company can reach 9 points. The questions give at most 4.`; `Save draft` and `Release` are off; no results are shown | holdout |
| AC-28 | 2 | role `analyst`, `R` as a draft | open it | `Release` is off, `Save draft` works | unit |
| AC-28b | 2 | `R` released, on the page `LEADER` from 4 | `Save draft`, `Release` | the page said `Draft of version 2`; the question says `Companies with another category: 1.` (Gamma) | holdout |
| AC-29 | 2 | the list and a rating with 40 questions and 300 companies, 1440 and 390 px, dark and light | look at them | as `DESIGN.md` and the prototype; long lists scroll in their own window; amber only at an open category and an open answer | evaluator |
| AC-30 | 2 | `R` released | click the category on Gamma's company page | the rating opens with Gamma in the panel | holdout |
| AC-31 | 2 | the stand-in for the specialist answers `[Coal exit year] < 2029` | Journey: `R`, `Add question` `Early exit`, ask, `Use as draft`, `Save draft`, reload | the question stands there with this formula | holdout |
| AC-32 | 2 | `R` released | open `All rules`; open Design Studio | an entry with the kind `Rating` that leads to `R`; `Ratings` stands after `Reference Tables` | holdout |

Must not change: ratings with pillars (AC-19), the assessments of transition plans, the other parts of the company page.
