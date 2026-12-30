# Controversial activities: evidence map and source trail

Status: approved. Steffen approved the design on 2026-12-30 (decision card "Ja, so bauen", on the prototype below); he has not seen this wording. The project coordinator, a Claude session, agreed to it on 2026-12-30 under his standing delegation, from a description of the content. Amended the same day after the reviews of PR 1379: AC-28 to 37, stricter words and marks.

Risk: normal. One slice.

Prototype: https://claude.ai/artifact/RtfBPEc7jt4CkYgofNp7g7 (version "New"). Colours, type and controls follow `DESIGN.md`.

## Summary

Analysts open "Controversial activities" in a company's ledger to see what the company does not do. Today they get a table of
verdicts and a panel with lists. This change replaces the table with an **evidence map** (which business segment could contain
which activity) and the panel's lists with a **source trail** (each step from the report to the proposed verdict, with its quote,
its page and who made the step). Verdicts, rules, stored evidence and all actions stay as they are.

## Basis

- `frontend/src/features/data_hub/companies/`: `ControversialActivities.tsx` (block), `InvolvementTrail.tsx` (panel), `involvement.ts`,
  `involvement.css`, `VerdictText.tsx`.
- `backend/arp/domains/argus/involvement/overview.py` answers `GET /api/companies/{id}/involvement` from the stored evidence.
- The evidence stores a sort per passage (`sells`, `own_use`, `mention`, `denied` or none). The API gives only the number of passages.
- `arp involvement seed-demo` stores "Involvement Demo Motors": segments Cars (69.6 %) and Parts (30.0 %), thermal coal production
  involved, nuclear power denied, tobacco production with an open passage.

## API

`SearchSummary` gets `sorts`: an object with the five integers `sells`, `denied`, `own_use`, `mention`, `unsorted` (no sort). They add up
to `passages`. They are what the model found and do not change when a person rejects an item. It also gets
the integer `uncleared`: the passages sorted `sells` or not sorted that have no rejected item of kind `passage` with the same activity, `doc_id` and quote
(the passage's `quote`, else its `text`). Each rejected item clears one passage. `InvolvementOverview` gets
`group_revenue` (`value` and `unit`, or null), as the evidence stores it. Nothing else changes; no stored data changes.

## The block

From top to bottom. The notes above the block (outdated, dropped, newer year, failed collection) and the state without evidence stay.

1. **Headline.** `<company> is not involved in <n> of <m> activities`; n counts both `not_involved_*` verdicts, m all activities
   of the rules. The summary line of the closed block uses the same two numbers. With n = 0: `<company>: no activity can be ruled out yet`. Below it, only when
   `unexplained_pct` is null or above the rule's limit: `<x> % of revenue is not explained. The rule allows <limit> %.`, or
   `The unexplained share of revenue is not known.`
2. **Verdict bar.** One part per verdict that occurs, in the order involved, evidence incomplete, denied, derived, no statement, as
   wide as its count with a minimum that keeps its label readable: `4 involved`, `1 incomplete`, `3 denied`, `12 derived`, `2 no statement`. A click shows only
   these rows; a second click shows all.
3. **Where this comes from.** Four steps in a row, on a phone below each other:

   | Who | Step | Text |
   |---|---|---|
   | Published by `<company>` | the different titles of the documents the segment descriptions come from, in stored order, joined by a comma; `Source not stored` without one | `<n> document(s) searched.` (the highest `search.documents` of all activities) |
   | Taken from the reports | Revenue, descriptions, passages | `Revenue and text of <n> segments, and the passages with a search word.` |
   | Read by an AI model | What does each text say? | `The model sorts each text and must quote it. A quote that is not in the report word for word does not count.` |
   | Decided by fixed rules | Proposed verdict | `Rules version <n>. The model never decides. A person confirms or changes it.` |

4. **Search, Rules, Export, Collect again**, as today, and the date of the collection.
5. **Evidence map**, a table. Columns: Activity; one per segment block in stored order, headed by its name, its share of group revenue
   (one decimal below 10 %, else none; `–` and no bar without an amount or group revenue, or in another unit) and a bar of that height; In the report; Proposal. Rows: all activities, in the
   order of the verdict bar, within a verdict in the order of the rules. A row opens the panel, as today.

   | Fit after the rules (`fits[].answer`) | Cell | Name for screen readers and tooltip |
   |---|---|---|
   | `stated` | red, `sold` | names it as sold |
   | `possible`, or `unlikely` below the rule `min_confidence` | outlined, `?` | could contain it |
   | other `unlikely`, `denied` | pale green | no room for it |
   | a segment without text | hatched | not described |
   | `unclear` with text, or no fit | hatched | not judged |

   A legend below names the kinds of cell that occur. The company profile and amounts labelled "other" have no column; they are in the trail.

   **In the report**, the first that applies. Rejected items count only in `<n> rejected`, items of kind `fit` are left out. The page is
   that of the first such item in stored order that has one; without any, `, p. <page>` is left out:
   `Sells it, p. <page>` (a `for` item) · `Denied, p. <page>` (an `against` item) · `<n> to check` (`open` items) ·
   `<n> rejected` (items a person rejected) · `Sales only in an older report` (`sorts.sells` above 0) ·
   `<n> not read, older report` (`sorts.unsorted` above 0) ·
   `<n> read, no sale` (passages, none of the above) · `Not searched` (no search record or 0 documents) ·
   `Not fully searched` (0 passages, `search_complete` false) · `Word not found`. Only `Sells it` is red, and only `Denied` with `denial_counts` is green; all else has the text colour.

   **Proposal**: the verdict and, below it, who confirmed it and when, or `Changed since confirmed`.
6. Below: `A verdict is a proposal until a person confirms it.`

On a phone (759 px and less) the map shows Activity, the segment cells without words, with the share as their head, and the verdict as its
square with a name for screen readers; In the report is left out. The square of incomplete holds a `?`, that of no statement is dashed, and the legend
below the map names the squares that occur. With more segments than fit, the map scrolls sideways in its own frame.

**Words of the verdicts** on every screen: `Involved`; `Evidence incomplete` (was "No sign confirmed, evidence incomplete");
`Not involved, stated` (was "Not involved, stated by the company"); `Not involved, derived`; `No statement possible`. The Excel export keeps its words.

## The trail

The panel shows the verdict, one sentence on why, and the confidence when there is one. Below it, as today, the note on outdated evidence and
the line on who confirmed. A **counting** item is one nobody rejected. The sentence:

| Verdict | Sentence |
|---|---|
| involved | `<company> earns revenue from it, see the red steps below.` |
| stated | `<company> says in its report that it does not do this.` |
| derived, search complete, `sells` and `unsorted` both 0 | `<company> does not say it outright. Its revenue is explained, no description has room for it, and the search found no sale.` |
| derived, else | the same start, then `Its revenue is explained and no description has room for it.` and the first that applies of: `The search was not complete.` (also without a search record) · `A person rejected what the search found.` (cleared) · `The search found sales that do not count, see step 4.` (`sells` above 0) · `The search found older passages that were not read.` |
| derived, with `denial_reasons` | as above, but the first sentence is `<company> denies it, but that denial does not count.` |
| incomplete, with a counting `for` item | `The report shows sales, but not above the limit of <involved_above_pct> %.` |
| incomplete, else | `Nothing proves that <company> does this, but it cannot be ruled out yet.` |
| no statement | `No evidence was collected for this activity.` |

**Cleared** means: `search.uncleared` is 0. So one rejection never clears a second passage, also not after a new collection.

Then always five steps, each with a mark, a title, who made it, and its evidence. Of several titles the first that applies counts. Mark: red = sign of involvement, green tick = speaks against
involvement, empty circle = open or neutral. The mark has a name for screen readers.

1. **The company's own words**, "Published by `<company>`". Title: `The report shows sales` (a counting `for` item of any kind; red) ·
   `The company denies it` (`denial_counts`; green) · `A denial that does not count` (with `denial_reasons`; empty) · `Passages to check` (open items; empty) ·
   `No statement by the company` (empty). Below: every item of the activity except neutral ones, with quote, share, source link, note, Reject or
   Take back, as today; then Add evidence.
2. **Can it sit in a segment?**, "Read by an AI model from the descriptions". Title: `No description to judge` (no text or no fit
   at all; empty) · `<n> of <m> descriptions name it as sold` (red) · `<n> of <m> descriptions could contain it` (empty) ·
   `<n> of <m> descriptions not judged` (cells `not described` or `not judged`; empty) · `No description has room for it` (green). m counts the segments and,
   when the rule `use_profile` is on, the company profile; when it is off, the profile's row says `not used by the rules`. A row per segment and the profile with its cell and its words from the table above, and for `unlikely` its level.
   `Show the descriptions` opens each text with its source, the note, and Correct fit, as today. A dropped correction shows its note without that click;
   one whose description no longer exists stands at the top of the step, as today.
3. **Revenue**, "Calculated from the segment note". Title: `All revenue is explained` (0 %) or `Almost all revenue is explained` (within the limit),
   green; `Part of the revenue is not explained` (above it) or `The unexplained share is not known`, empty. A bar with one part per segment by share and one
   hatched part `not explained`, which takes in segments without text and amounts labelled "other"; no bar without group revenue. `<x> % of <group revenue> is not explained. The rule allows <limit> %.`
4. **Word search**, "Word search in `<n>` document(s)". Title: `Not searched yet` (no search record or 0 documents) · `<n> passages found` ·
   `Not fully searched` (0 passages, `search_complete` false) · `The words do not appear`. Text:
   the counts of `sorts` that are not 0, as `<n> show sales, <n> deny it, <n> own use, <n> only a mention, <n> not sorted`, and `Not every passage was read.` when the search is not
   complete. Mark, the first that applies: red with a counting `for` item of kind
   `passage`, or with `sorts.sells` above 0 and a counting `for` item of any kind; green when the search is complete and
   the passages are cleared; else empty. With rejected ones the text ends with `<n> rejected by a person`. `Search words and passages` opens the words and the neutral items with quote and source.
5. **The rule's result**, "Decided by fixed rules, version `<n>`": the verdict, `reasons` as a list, and `What counts as <activity>?` with the definition. Mark: none.

**No green on unsettled evidence.** With `evidence_outdated`, steps 1, 2 and 4 get the empty circle instead of a green tick, and the row has no
green: cells `no room for it` become `not judged`, `Denied` takes the text colour. With a dropped correction whose answer was `stated` or `possible`,
step 2 gets the empty circle, and the cell of that segment is `not judged`.

Confirm stays in the foot. Links to sources, the forms and all rights stay as they are.

## Non-goals

- No change to verdicts, rules, collection, prompts, export or stored data. No model call.
- No comparison of several companies.

## Acceptance

"Demo company" is Involvement Demo Motors after `arp involvement seed-demo`, standard rules; `analyst` is signed in with the right to act.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | demo company | `GET /api/companies/{id}/involvement` | `search.sorts` is `{sells: 1, denied: 0, own_use: 0, mention: 0, unsorted: 0}` for `thermal_coal`, has `denied: 1` for `nuclear_power` and `unsorted: 1` for `tobacco` | holdout |
| AC-2 | demo company | the same | for every activity the five sorts add up to `search.passages` | holdout |
| AC-19 | demo company | `GET /api/companies/{id}/involvement` | `group_revenue` is `{"value": 1000000000, "unit": "EUR"}` | holdout |
| AC-3 | demo company | open the block | headline `Involvement Demo Motors is not involved in 20 of 22 activities` | holdout |
| AC-4 | demo company | read the verdict bar | `1 involved`, `1 incomplete`, `1 denied`, `19 derived`, in this order | holdout |
| AC-5 | demo company | click `1 involved`, then click it again | 1 row, thermal coal production; then 22 rows | holdout |
| AC-6 | demo company | read the map's heads | the segment columns are Cars `70 %` and Parts `30 %` | holdout |
| AC-7 | demo company | read the column In the report | thermal coal production `Sells it, p. 1`; nuclear power `Denied, p. 1`; tobacco production `1 to check`; gambling `Word not found` | holdout |
| AC-8 | demo company, analyst, in the browser | open tobacco production, reject the open item, confirm, reload | the row says `Not involved, derived` and the analyst's name; the headline says 21 of 22 | holdout |
| AC-9 | demo company | correct the fit of Cars for gambling to `possible` with a note | without a reload the cell Cars of gambling is named `could contain it` and the row says `Evidence incomplete` | holdout |
| AC-10 | a segment without text and 1.2 % unexplained revenue, all activities `limited` | open the block | headline `<company>: no activity can be ruled out yet`; the line `1.2 % of revenue is not explained. The rule allows 1 %.`; the cells of this segment are named `not described`; step 2 of an activity with no other sign says `1 of <m> descriptions not judged` | unit |
| AC-11 | demo company | open the trail of nuclear power | five steps in the order of the spec; step 1 is `The company denies it` with the quote `We do not operate nuclear power plants and sell nothing to them.` and a link to page 1 | holdout |
| AC-12 | demo company | open the trail of gambling | step 2 is `No description has room for it`, step 3 `Almost all revenue is explained` with `0.4 %`, step 4 `The words do not appear` | holdout |
| AC-13 | demo company | read "Where this comes from" | four steps: `Published by Involvement Demo Motors`, `Taken from the reports`, `Read by an AI model`, `Decided by fixed rules` | holdout |
| AC-14 | an activity with a dropped correction | open its trail | the note with the dropped answer shows without opening the descriptions | unit |
| AC-15 | a viewer | open the trail | no Reject, Add evidence, Correct fit or Confirm | unit |
| AC-16 | demo company at 1440 and 390 px, Marine and Schneeweiß | open the block and the trail | the page does not scroll sideways, no text is cut or lies over another, the look matches the prototype and `DESIGN.md` | evaluator |
| AC-17 | demo company, keyboard only | go to a row, open it, close the panel | the trail opens with Enter and the focus is back on the row after closing | evaluator |
| AC-20 | an `unlikely` of level low, `min_confidence` medium | open block and trail | the cell is named `could contain it`; step 2 has no green tick | unit |
| AC-21 | AC-8 after the reject | read the row and step 4 | the row says `1 rejected`; step 4 says `1 rejected by a person` and has the green tick | unit |
| AC-22 | a `for` item of 0.7 % and `involved_above_pct` 5 | open the trail | `The report shows sales, but not above the limit of 5 %.` | unit |
| AC-23 | an activity added to the rules after the collection | open block and trail | cells `not judged`; five steps; step 2 `No description to judge`, step 4 `Not searched yet` | unit |
| AC-24 | outdated evidence and a confirmation that changed since | open the trail | the note `Evidence is outdated` and `Changed since confirmed` show | unit |
| AC-25 | demo company | export | tobacco production reads `No sign confirmed, evidence incomplete`, nuclear power `Not involved, stated by the company` | unit |
| AC-26 | demo company | open the trail of thermal coal production | step 4 says `1 show sales` and has the red mark | unit |
| AC-27 | one unsorted passage of an older year, nothing else | read the row | `1 not read, older report` | unit |
| AC-28 | demo company, the items of thermal coal production rejected | open its trail | the sentence ends with `The search found sales that do not count, see step 4.`; step 4 has the empty circle | unit |
| AC-29 | two passages with a sale, one of the verdict year and rejected, one of an older year | read step 4 | `2 show sales`, `1 rejected by a person`, the empty circle | unit |
| AC-30 | one unsorted passage of an older year, else derived | open the trail | the sentence ends with `The search found older passages that were not read.`; step 4 has the empty circle | unit |
| AC-31 | a denial that does not count | read the row | `Denied, p. <page>` in the text colour, not green | unit |
| AC-32 | 0 passages: once with 1 document and `search_complete` false, once with 0 documents | read row and step 4 | `Not fully searched` in both; then `Not searched` and `Not searched yet` | unit |
| AC-33 | outdated evidence of an activity with a denial that counted | read the row, open the trail | cells `not judged`, `Denied` in the text colour; steps 1, 2 and 4 have the empty circle | unit |
| AC-35 | a rejected sale of an earlier collection whose passage is gone, and one other passage with a sale in an older report | `GET` the overview, open the trail | `uncleared` is 1; step 4 has the empty circle; the sentence ends with `The search found sales that do not count, see step 4.` | unit |
| AC-36 | a dropped correction `possible` for the segment Cars | open block and trail | the cell Cars is `not judged`; step 2 has the empty circle | unit |
| AC-37 | derived, with a denial that is too old | open the trail | the sentence starts with `<company> denies it, but that denial does not count.` | unit |
| AC-34 | demo company after an activity was added in Rules, 390 px | open the block | the squares of tobacco production (`?`), gambling and the new activity (dashed) differ, and the legend names each | evaluator |
| AC-18 | a company without evidence | open the block | as today: `No evidence collected yet.` and `Collect evidence`; no map, no headline | unit |

Must not change: the verdicts, `reasons` and all other fields of the overview for the same evidence (hidden rows of `non-involvement-verdict`), the export (its
AC-68). Its AC-65 now reads `Evidence incomplete` instead of `No sign confirmed, evidence incomplete`.
