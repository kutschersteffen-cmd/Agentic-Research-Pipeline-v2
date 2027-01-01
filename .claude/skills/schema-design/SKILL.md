---
name: schema-design
description: Write or fix extraction schema fields with rules learned from measured reading errors. Use before adding, splitting or rewording a field, or when a run reads wrong or empty values.
---

A schema fails where a report prints two numbers that both fit the field. The 15 things a field must state are in `backend/arp/schemas/schema_template.py`
(`TEMPLATE`); this file says what goes wrong and in which order to work.

The mark after each rule says how well it is proven: **M** measured on reports with and without it,
**C** the error was counted but the effect of the fix was not measured alone, **J** judged only.

## 1. Find the cause before you touch a text

- Look at what the model was shown. If the right page was not in the question, fix the search words or the
  page search; the field text is not the cause. (M)
- An empty answer is often right: the report does not print it. (M)
- Read the finished text (`field.model_instructions`), not the data file. (C)

Done when you can name, for each wrong value, the number taken instead and why the field allowed it.

## 2. Write the field

- **One fact:** one subject, unit, year, scope and state (actual, target, planned). Split a question that holds
  "and" or "or" between two facts; code rebuilds a combined answer where a rule needs it. (J)
- **Choices answer one question.** Time (planned, done) and proof (claimed, verified) are two fields. The common
  printed case must have a choice. (J)
- **Whose and which part.** Say group, parent company, segment or project. A part read as the whole is the most
  frequent error left. (C)
- **Shares name their base.** An amount and its share follow the same definition. (C)
- **Name the neighbour.** Put the number printed beside the right one under "does not count", in the report's own
  word, with no exception in the sentence: eligible beside allocated, gross beside net, location-based beside
  market-based. (C)
- **No sentence contradicts the question.** A field that asks for a target must not exclude plans. Write each
  sentence for its field; sentences generated for all fields caused most contradictions. (C)
- **Things that come several times are a list** (targets, bonds, people), with the level (total, part) as its own
  field. Single fields about one target need a rule that ties them together. (M for lists)
- **Name the distinctions in the order of the answer format.** One question to one model read lists better than
  longer flows. (M)
- **Units as printed,** such as "€m" or "% of salary", go into the accepted units; code converts. (M)
- **Code calculates.** Ask only for printed figures. 0 counts only where 0 is printed. (C)
- **Search words as reports write them,** also in German and French (`field_words.json`), with at least one that
  no sibling field has. (M)

Done when a second reader, given the field and one report page, cannot make two numbers fit.

## 3. Check it against the other fields

- The same fact has the same id and the same text in every schema, and stands once inside a schema. (C)
- Sort fields by where they stand in the reports. (J)
- A definition that is still open goes to the owner once; the answer goes into
  `backend/scripts/template_decisions.py`. Wording cannot repair an open definition. (C)
- Add rules between fields (sum, at most, formula). They send a value to a person; they do not replace a clear
  definition. (C)

## 4. Ship it

1. Run `python scripts/template_fill.py` from `backend/`, then `--check`. Without it the model keeps the old text.
   It raises the version of a changed field. Schemas already stored keep the old text until installed again.
2. Tune on 3 to 5 reports and measure on others. Rules made for single reports missed almost half the facts elsewhere. (M)
3. Keep the smallest version that measures the same. A paid run needs the owner's yes.

Done when the result on unseen reports is written down next to the old one.

## 5. Keep the finding

Add what went wrong, the cause, the fix and the proof (M, C or J). Replace a rule that turns
out wrong. This repository is public: no company names, report values or checked answers
here. Findings with real examples are kept in the owner's project files.
