# Learned ranking as a choice of the reranker

Status: Ordered by the owner on 2027-01-01 07:37 ("lass beides als optionen implementieren": the learned ranking and the reranker, each as an option)
Slug: `learned-ranking`
Risk: `risk:normal`. No table, no Alembic revision, no new dependency, no new setting.
Size: `S`, one PR.

## Summary

The Extraction Profile has a setting "Reranker": Off, Cross-encoder (bge), MiniLM (English), ColBERT. It gets one more choice, **Learned (number fields)**. Off stays the default, and with it nothing changes.

The learned ranking orders the passages the search found by 25 measurements (word match, closeness in meaning, table rows named like the field, digits, the report year, the place in the report) and one weighted sum. The weights were learned on the tagged figures of nine English annual reports. It needs no model and no graphics card.

## Decisions

1. **One more value, no new setting.** Reranker and learned ranking both order the same passages, so a profile uses one of them.
2. **Number fields only** (number, currency amount, percentage). It was learned on figures; every other field keeps the order of the search.
3. **It reorders the top passages only**, as many as "Passages the reranker sees" says (30), like every other reranker. Reordering all of them lost values that stand in running text (see "Measured").
4. **The weights and the measurements belong together.** The measurements keep the fusion weight 0.5 they were learned with, whatever weight the search uses for numbers.
5. Table rows that code found (reading "Checked numbers and sentences") keep their own order.

## Non-goals

- A default, a recommended template, a new template.
- Learning new weights, German or French words.

## Measured

Right place among the first 1 / 3 / 5 / 12 passages, the app's own search, 2027-01-01.

| Reranker | 63 judged number values, 7 PDF reports | 218 tagged figures, 9 SEC filings (HTML) | Seconds per field, no graphics card |
|---|---|---|---|
| Off (today) | 32 / 49 / 55 / 56 | 91 / 141 / 162 / 195 | - |
| MiniLM (English) | 29 / 48 / 51 / 57 | 76 / 135 / 158 / 195 | 2 |
| Cross-encoder (bge) | 32 / 47 / 53 / 58 | not run here | 31 (one core) |
| Learned ranking, top 30 | 40 / 49 / 51 / 55 | 128 / 164 / 189 / 205 | 0.3 |
| Learned ranking, all passages (not built) | 40 / 46 / 47 / 51 | 125 / 164 / 180 / 210 | 0.3 |

The weights were learned on tagged figures of nine annual reports, very likely these nine: the HTML column flatters the learned ranking. The PDF column does not.

With "Checked numbers and sentences" the model is shown the right place of the 63 PDF values 54 times with Off, 53 with the learned ranking and 54 with MiniLM: there the choice changes little. Of the 218 tagged figures it is shown 189 with Off and 195 with the learned ranking.

Not measured: a company with several documents. Each passage is measured in its own document, but the ranks and the shares of the best count across all of them, while the weights were learned on one report at a time. Measure that before recommending the choice for such companies.

## Acceptance

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | The worked example that came with the weights (a text of 13,600 characters, three passages) | the learned ranking scores it | -2.120098, -0.902091, -4.031148, each within 0.000001 | unit |
| AC-2 | A profile with "Reranker" = Learned ranking | a number field is searched | the trace says the passages were reranked, no reranker model is loaded or called | unit |
| AC-3 | The same profile | a text field is searched | the same passages in the same order as with "Reranker" = Off | unit |
| AC-4 | "Passages the reranker sees" = 3 and five passages | a number field is searched | only the first three change places | unit |
| AC-5 | The Extraction Profile with no reranker chosen | a field is searched | the same passages in the same order as before this change | unit (existing tests of the evidence service, unchanged) |
| AC-6 | The settings of an extraction | the user opens "Reranker" | the list ends with "Learned (number fields)"; choosing it and reloading keeps it | evaluator |

Must not change: the default ("Off"), the four other choices, the two shipped templates (AC-5).
