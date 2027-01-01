# Critical review of a report's values, as an option

Status: Ordered by the owner on 2027-01-01 12:56 (Berlin), card "Kleinste Fassung bauen"
Slug: `critical-review`
Risk: `risk:normal`. No table, no Alembic revision, no new dependency.
Size: `S`, one PR.

## Summary

Code checks every value Argus reads, but one value at a time. It cannot see that twelve values of one table are all the eligible amount where the schema asks for the allocated one. With the new setting **Critical review** on, the verifier model sees all values of one company together, with the schema and the full text of its reports, and writes down what is wrong. It changes nothing. A value it shows to be wrong waits for a person instead of being released. Where the schema itself allows two readings, the value is not held back; the finding goes on a list for the schema. The setting is off by default, and off nothing changes.

## Decisions

1. **When.** Once per company and run: after the code checks, before the release decision. Every run asks again, also for values taken over from an earlier run. No call for a company without a shown value.
2. **One call, by the verifier model** of the run (`gemini-helium` in mode normal, the only model measured), also when "Second model checks" is off; the field "Verifier model" stays visible while the critical review is on. No second check of the findings by the same model: measured, it confirmed 27 of 29 and refuted none.
3. **What it is shown.** The definitions of the fields, the text of all documents the run read, with page marks, and every value with its id, field, object, unit, period, basis (which holds the distinctions, the segment or the action), page and quote. Never who read the value or how sure it was. Rows without a value and computed rows are not shown.
4. **What a finding needs.** At least one id of a shown value and a quote that stands in a document, by the quote check every value goes through (`arp/grounding.py`, the run's quote match). Anything else is dropped; an unknown id beside a known one is ignored. The page is the one where code finds the quote, never the one the model names. A proposed value is only shown. The detail reads `Critical review: <what is wrong> <document title>, page <n>: "<quote>" Proposed: <value>.`; what is missing is left out.
5. **Two kinds.** `value_wrong` becomes the check `critical_review` with outcome `fail`, severity `warn` on each named value, and so a reason for review. `schema_open` becomes `critical_review.schema` with outcome `fail`, severity `info` (a note, as in `checks/rules.py`), which is no reason for review; that value also carries the passed check `critical_review`. At most one entry of each id per value: several findings are joined in its detail. A value with the failed check also gets the review reason `check_failed`, as with any failed code check, because other parts of the app read only the reasons. `verifier_notes` stays as it is.
6. **No silent gap.** When the model does not answer, or the texts together are longer than 1,000,000 characters (about the longest input measured), the values carry the note `critical_review.not_run`, "The critical review did not run.", and the run goes on. That holds no value back.
7. **The list for the schema** is part of the project's findings book (Calibration page), counted from the newest run like the special cases there (no checked value, no book, as today). One row per field and exact text of the note; nothing similar is merged.
8. **No new learning path.** What a person corrects or rejects is learned by the calibration agent as today.
9. **The setting is not part of a field's input hash**: turning it on does not make a run read its values again. A value the critical review held back is read again by the next run, as after any failed check.
10. **A finding is seen without a click** (owner, 2027-01-01). On the Review page a doubted value has its own chip "Critical review", first after "Needs you"; its row says what was found, and the open value repeats it in full above Approve, Change and Reject. This reason stands before any other reason of the value.
11. **The original page is the evidence** (owner, 2027-01-01). The Source tab of every review item opens on the original page with the quote marked. A finding keeps the place of its quote, and that place opens first. The text ARP read stays a press away under "Passage" and says that it is not the original.

## Non-goals

- On by default, or in a recommended template.
- In Theme Lab: notes, and a finding on a value that was read again with the same answer. A failed check is shown there with its text.
- Showing the PDF pages as images; findings about missing values; a second opinion; a screen of its own.
- Changing a schema or a value by itself.

## Measured

`gemini-helium` on nine reports nothing was tuned on, 564 values, one run, 2.00 USD (about 0.22 USD and 45 to 60 s per report), findings judged by independent Claude readers, no person.

| Kind | Findings | Result |
|---|---|---|
| `value_wrong` | 11 | 9 confirmed, 1 open, 1 refuted: 30 wrong values, 23 of them would have been released; 3 of 301 right values doubted |
| `schema_open` | 17 | 11 really open, 6 refuted, so these never hold a value back |

Not measured: this build. In the test the model also got the PDF for seven of the nine reports; here it gets the text only, as for the other two. The existing quote check finds 24 of the 28 quotes; the other four join several places, which the brief now forbids.

## Acceptance

All rows use a stand-in model. "Value" is a row of the run's results.

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | Setting left alone | a run | no critical review call; the results are those of today, without any check whose id begins with `critical_review` | unit |
| AC-2 | Setting on, a value that would be released, a `value_wrong` finding on it with a quote from page 2 and a proposed value | a run | its route is `review`, `route_reasons` exactly `["check_failed", "check:critical_review"]`; the detail is that of decision 4 with page 2; value, unit and period are unchanged | unit |
| AC-3 | Setting on, a `schema_open` finding on a value that would be released | a run | its route is `auto_accept`; it carries `critical_review.schema` with the finding in its detail, and the passed check `critical_review` | unit |
| AC-4 | Setting on, a finding whose quote stands in no document | a run | no value carries a failed check or note from it | unit |
| AC-5 | Setting on, a finding that names an unknown id and a known one | a run | the known value carries it; the run finishes | unit |
| AC-6 | Setting on, no finding | a run | every shown value carries the passed check `critical_review`; routes are those of AC-1 | unit |
| AC-7 | Setting on, the model fails | a run | the run finishes, routes are those of AC-1, every value that would have been shown carries `critical_review.not_run` | unit |
| AC-8 | Setting on, document texts of 1,000,001 characters together | a run | no critical review call; the rest as AC-7 | unit |
| AC-9 | Setting on, two companies with a value each and one without | a run | exactly two calls | unit |
| AC-10 | Setting on | a run | the prompt holds the definition, the report text with page marks and the value with its quote, and no confidence and no model's name | unit |
| AC-11 | Setting on, two findings of one kind on one value | a run | one entry of that id, its detail holds both texts | unit |
| AC-12 | A finished run with the setting off, of plain fields, none with a failed check or rejected | the same run with it on | 0 extractor calls, 1 critical review call | unit |
| AC-13 | Extraction Profile, section "Verification", nothing chosen | the user turns "Critical review" on and reloads | first "Off (default)", afterwards "On" | unit, evaluator |
| AC-14 | A profile with it on | a run starts | the run's stored settings hold `critical_review: true`; a profile stored before this change gives none | unit |
| AC-15 | A value held back as in AC-2 | the reviewer opens it on the Review page | "Failed checks" shows the detail of AC-2 | evaluator |
| AC-16 | A project with a checked value, whose newest run holds one `schema_open` finding on three values of one field | calibration ran, the user opens the Calibration page | the findings book lists "Open in the schema": one row with the field, the note's text and 3 values; without such a note the list is absent | unit |
| AC-17 | A value held back as in AC-2 and others without a finding | the user opens the Review page | the third chip is "Critical review 1"; the row reads "Critical review:" and the finding; the opened value shows the finding with page and quote above the buttons | unit, evaluator |
| AC-18 | A value held back as in AC-2, read from a stored PDF | the user opens it on the Review page | the Source tab shows the image of page 2 of the PDF with the finding's quote marked; "Passage" shows the text with "This is the text ARP read, not the original page." | unit, evaluator |

Must not change: results, calls and cost with the setting off (AC-1); stored profiles from before (AC-14).
