# Controversial activities: evidence map and source trail

Status: draft. Steffen approved the design on 2026-12-30 (decision card "Ja, so bauen", on the prototype below).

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
to `passages`. Nothing else changes; no stored data changes.

## The block

From top to bottom. The notes above the block (outdated, dropped, newer year, failed collection) and the state without evidence stay.

1. **Headline.** `<company> is not involved in <n> of <m> activities`; n counts both `not_involved_*` verdicts, m all activities that
   have a verdict other than `no_statement`. With n = 0: `<company>: no activity can be ruled out yet`. Below it, only when
   `unexplained_pct` is null or above the rule's limit: `<x> % of revenue is not explained. The rule allows <limit> %.`, or
   `The unexplained share of revenue is not known.`
2. **Verdict bar.** One part per verdict that occurs, in the order involved, evidence incomplete, denied, derived, no statement, as
   wide as its count with a minimum that keeps its label readable: `4 involved`, `1 incomplete`, `3 denied`, `12 derived`, `2 no statement`. A click shows only
   these rows; a second click shows all.
3. **Where this comes from.** Four steps in a row, on a phone below each other:

   | Who | Step | Text |
   |---|---|---|
   | Published by `<company>` | title of the document the segment descriptions come from | `<n> document(s) searched.` (the highest `search.documents` of all activities) |
   | Taken from the reports | Revenue, descriptions, passages | `Revenue and text of <n> segments, and the passages with a search word.` |
   | Read by an AI model | What does each text say? | `The model sorts each text and must quote it. A quote that is not in the report word for word does not count.` |
   | Decided by fixed rules | Proposed verdict | `Rules version <n>. The model never decides. A person confirms or changes it.` |

4. **Search, Rules, Export, Collect again**, as today, and the date of the collection.
5. **Evidence map**, a table. Columns: Activity; one per segment block in stored order, headed by its name, its share of group revenue
   (one decimal below 10 %, else none; `–` without an amount) and a bar of that height; In the report; Proposal. Rows: all activities, in the
   order of the verdict bar, within a verdict in the order of the rules. A row opens the panel, as today.

   | Fit after the rules (`fits[].answer`) | Cell | Name for screen readers and tooltip |
   |---|---|---|
   | `stated` | red, `sold` | names it as sold |
   | `possible` | outlined, `?` | could contain it |
   | `unlikely`, `denied` | pale green | no room for it |
   | `unclear`, or a segment without text | hatched | not described |

   A legend below names the kinds of cell that occur. The company profile and amounts labelled "other" have no column; they are in the trail.

   **In the report**, the first that applies; rejected items do not count, items of kind `fit` are left out here, and `, p. <page>`
   is left out without a page:
   `Sells it, p. <page>` (a `for` item) · `Denied, p. <page>` (an `against` item) · `<n> to check` (`open` items) ·
   `<n> read, no sale` (passages, none of the above) · `Word not found` (0 passages) · `Not searched` (no search record).

   **Proposal**: the verdict and, below it, who confirmed it and when, or `Changed since confirmed`.
6. Below: `A verdict is a proposal until a person confirms it.`

On a phone (759 px and less) the map shows Activity, the segment cells without words, with the share as their head, and the verdict as its
square with a name for screen readers; In the report is left out. With more segments than fit, the map scrolls sideways in its own frame.

**Words of the verdicts** on every screen: `Involved`; `Evidence incomplete` (was "No sign confirmed, evidence incomplete");
`Not involved, stated` (was "Not involved, stated by the company"); `Not involved, derived`; `No statement possible`. The Excel export keeps its words.

## The trail

The panel shows the verdict, one sentence on why, and the confidence when there is one. The sentence:

| Verdict | Sentence |
|---|---|
| involved | `<company> earns revenue from it, see the red steps below.` |
| stated | `<company> says in its report that it does not do this.` |
| derived | `<company> does not say it outright. Its revenue is explained, no description has room for it, and the search found no sale.` |
| incomplete | `Nothing proves that <company> does this, but it cannot be ruled out yet.` |
| no statement | `No evidence was collected for this activity.` |

Then five steps, each with a mark, a title, who made it, and its evidence. Mark: red = sign of involvement, green tick = speaks against
involvement, empty circle = open or neutral. The mark has a name for screen readers.

1. **The company's own words**, "Published by `<company>`". Title: `The report shows sales` (a counting `for` item of any kind; red) ·
   `The company denies it` (`denial_counts`; green) · `A denial that does not count` (with `denial_reasons`; empty) · `Passages to check` (open items; empty) ·
   `No statement by the company` (empty). Below: every item of the activity except neutral ones, with quote, share, source link, note, Reject or
   Take back, as today; then Add evidence.
2. **Can it sit in a segment?**, "Read by an AI model from the descriptions". Title: `<n> of <m> descriptions name it as sold` (red) ·
   `<n> of <m> descriptions could contain it` (empty) · `No description has room for it` (green) · `No description to judge` (empty); m counts the
   segments and the company profile. A row per segment and the profile with its cell and its words from the table above, and for `unlikely` its level.
   `Show the descriptions` opens each text with its source, the note, and Correct fit, as today. A dropped correction shows its note without that click.
3. **Revenue**, "Calculated from the segment note". Title: `All revenue is explained` (0 %) or `Almost all revenue is explained` (within the limit),
   green; `Part of the revenue is not explained` (above it) or `The unexplained share is not known`, empty. A bar of the segments by share, segments without text
   hatched; `<x> % of <group revenue> is not explained. The rule allows <limit> %.`
4. **Word search**, "Word search in `<n>` document(s)". Title: `<n> passages found`, or `The words do not appear`, or `Not searched yet`. Text:
   the counts of `sorts` that are not 0, as `<n> show sales, <n> deny it, <n> own use, <n> only a mention, <n> to check`, and `Not every passage was read.` when the search is not
   complete. Mark: red with `sells`; green when complete, without `sells` and `unsorted`; else empty. `Search words and passages` opens the words and the neutral items with quote and source.
5. **The rule's result**, "Decided by fixed rules, version `<n>`": the verdict, `reasons` as a list, and `What counts as <activity>?` with the definition. Mark: none.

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
| AC-3 | demo company | open the block | headline `Involvement Demo Motors is not involved in 20 of 22 activities` | holdout |
| AC-4 | demo company | read the verdict bar | `1 involved`, `1 incomplete`, `1 denied`, `19 derived`, in this order | holdout |
| AC-5 | demo company | click `1 involved`, then click it again | 1 row, thermal coal production; then 22 rows | holdout |
| AC-6 | demo company | read the map's heads | the segment columns are Cars `70 %` and Parts `30 %` | holdout |
| AC-7 | demo company | read the column In the report | thermal coal production `Sells it, p. 1`; nuclear power `Denied, p. 1`; tobacco production `1 to check`; gambling `Word not found` | holdout |
| AC-8 | demo company, analyst, in the browser | open tobacco production, reject the open item, confirm, reload | the row says `Not involved, derived` and the analyst's name; the headline says 21 of 22 | holdout |
| AC-9 | demo company | correct the fit of Cars for gambling to `possible` with a note | without a reload the cell Cars of gambling is named `could contain it` and the row says `Evidence incomplete` | holdout |
| AC-10 | a segment without text and 1.2 % unexplained revenue, all activities `limited` | open the block | headline `<company>: no activity can be ruled out yet`; the line `1.2 % of revenue is not explained. The rule allows 1 %.`; the cells of this segment are named `not described` | unit |
| AC-11 | demo company | open the trail of nuclear power | five steps in the order of the spec; step 1 is `The company denies it` with the quote `We do not operate nuclear power plants and sell nothing to them.` and a link to page 1 | holdout |
| AC-12 | demo company | open the trail of gambling | step 2 is `No description has room for it`, step 3 `Almost all revenue is explained` with `0.4 %`, step 4 `The words do not appear` | holdout |
| AC-13 | demo company | read "Where this comes from" | four steps: `Published by Involvement Demo Motors`, `Taken from the reports`, `Read by an AI model`, `Decided by fixed rules` | holdout |
| AC-14 | an activity with a dropped correction | open its trail | the note with the dropped answer shows without opening the descriptions | unit |
| AC-15 | a viewer | open the trail | no Reject, Add evidence, Correct fit or Confirm | unit |
| AC-16 | demo company at 1440 and 390 px, Marine and Schneeweiß | open the block and the trail | the page does not scroll sideways, no text is cut or lies over another, the look matches the prototype and `DESIGN.md` | evaluator |
| AC-17 | demo company, keyboard only | go to a row, open it, close the panel | the trail opens with Enter and the focus is back on the row after closing | evaluator |
| AC-18 | a company without evidence | open the block | as today: `No evidence collected yet.` and `Collect evidence`; no map, no headline | unit |

Must not change: the verdicts, `reasons` and all other fields of the overview for the same evidence (hidden rows of `non-involvement-verdict`), the export (its
AC-68). Its AC-65 now reads `Evidence incomplete` instead of `No sign confirmed, evidence incomplete`.
