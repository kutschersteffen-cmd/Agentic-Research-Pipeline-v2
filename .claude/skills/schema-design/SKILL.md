---
name: schema-design
description: Write or fix extraction schema fields with rules learned from measured reading errors. Use before adding, splitting or rewording a field, or when a run reads wrong or empty values.
---

A schema fails where a report prints two numbers that both fit the field. What a field must state:
`TEMPLATE` in `backend/arp/schemas/schema_template.py`.

**Base rule (owner), above all others: keep three layers apart.**

1. **Fact:** the model reads what the document states, with quote and page. Only facts are schema fields.
2. **Calculation or derivation:** code works it out from facts by a fixed rule (share, sum, our own category).
3. **Assessment:** a judgement ("could be replaced", "credible") is a separate later step, stored and marked as such.

Test: if nobody can point to words in the document that carry the answer, it is not a schema field.

The mark after each rule says how well it is proven: **M** measured on reports with and without it,
**C** only the error was counted, **J** judged.

## 1. Find the cause before you touch a text

- Look at what the model was shown. If the right page was not in the question, fix the search words or the
  page search; the field text is not the cause. (M)
- An empty answer is often right. (M)
- Read the finished text (`field.model_instructions`), not the data file. (C)

Done when you can name, for each wrong value, the number taken instead and why the field allowed it.

## 2. Write the field

- **One fact:** one subject, unit, year, scope and state (actual, target, planned). Split a question that holds
  "and" or "or" between two facts; code rebuilds a combined answer where a rule needs it. (J)
- **Choices answer one question,** and the common printed case has a choice. Ask "names an audit", not "is proven". (J)
- **Whose and which part.** Say group, parent company, segment or project. A part read as the whole is the most
  frequent error left. (C)
- **Shares name their base.** (C)
- **Name the neighbour.** Put the number printed beside the right one under "does not count", in the report's own
  word, with no exception in the sentence: eligible beside allocated, gross beside net, location-based beside
  market-based. (C)
- **No sentence contradicts the question.** A field that asks for a target must not exclude plans. Write
  each sentence for its field, never one for all. (C)
- **Things that come several times are a list** (targets, bonds, people), with the level (total, part) as its own
  field. Single fields about one target need a rule that ties them together. (M for lists)
- **Name the distinctions in the order of the answer format.** (M)
- **Units as printed,** such as "€m" or "% of salary", go into the accepted units; code converts. (M)
- **0 counts only where 0 is printed.** (C)
- **Ask for a printed value, never for a sum or a remainder.** Ask for each printed part; code adds them up. Say in the
  text how to read a sign ("a reduction is a positive number") and a dash ("-": 0 or not stated). (C)
- **Search words as reports write them,** also in German and French (`field_words.json`), with at least one that
  no sibling field has. (M)

Done when a second reader, given the field and one report page, cannot make two numbers fit.

## 3. Check it against the other fields

- The same fact has the same id and the same text in every schema, and stands once inside a schema. (C)
- Sort fields by where they stand in the reports. (J)
- A definition that is still open goes to the owner once; the answer goes into
  `backend/scripts/template_decisions.py`. Wording cannot repair an open definition. (C)
- Add rules between fields (sum, at most, formula). They do not replace a clear definition. (C)

## 4. Ship it

1. Run `python scripts/template_fill.py` from `backend/`, then `--check`. Without it the model keeps the old text.
   It raises the version of a changed field. Schemas already stored keep the old text until installed again.
2. Tune on 3 to 5 reports and measure on others. Rules made for single reports missed almost half the facts elsewhere. (M)
3. Before you loosen a check, replay it on stored answers, which costs nothing, and compare every value it newly releases
   with the report. One wrong value released means the check stays. (M)
4. Keep the smallest version that measures the same. A paid run needs the owner's yes.

Done when the result on unseen reports is written down next to the old one.

## 5. Keep the finding

Add what went wrong, the cause, the fix and the proof (M, C or J). Replace a rule that turns out
wrong. This repository is public: no company names or report values here; the owner's project files hold them.
