# Research Desk sources show their passage, and section search finds spelling variants

Status: Approved (self-approved 2026-12-20 after two spec-critic rounds, under the owner's standing overnight rule)
Slug: `desk-retrieval-quality`
Risk: `risk:normal` (retrieval, no schema change; label `run-recall`).
Size: `S`, one PR. Builds on v2 PR #744 (`evidence-reindex`). #744 also edits `retrieval/evidence.py` and
`retrieval/section_search.py`, so this PR starts once #744 has merged.
Source: agent check of v2 main d9f902a7 on 2026-12-20 (`/mnt/project-files/agent-check-2026-12-20/BERICHT.md`,
findings F5 and F11).

## Summary

The Research Desk answered "What does E.ON say about its capex plans for grid investment?" with "the sources do not
say". Six of its 8 document sources showed the model only a bare heading such as `## Actions`, although the matched
chunks were real paragraphs about grids. The cause: in the demo pack, the chunk
`…_2_431834_432307` (characters 431834–432307) points to the section `…_397` "Actions" (characters 433754–433766). That
section is a section of another chunker version that took over the section id. `context_window` clamps the window to
the section, so the model got the 12 characters of the section instead of the chunk. PR #744 fixes the cause (section
ids per chunker version, re-index). This spec makes the window always hold its chunk. The second finding: the
`search_sections` read (`POST /api/semantic/query/search-sections`, the agent's full-text read) found nothing for
"electrolyser capacity targets", because every word must appear and the reports write "electrolyzer". This spec lets
it match spelling variants and stems. When no chunk holds every word, it returns the chunks that hold the rarest of them.

## What changes

1. **A passage's window holds its chunk.** `context_window(start, end, section_start, section_end, width)`
   (`arp/retrieval/evidence.py`) treats a chunk that does not lie inside the section bounds
   (`start < section_start` or `end > section_end`) as having no section: the window is
   `(max(0, start - extra // 2), end + extra - extra // 2)` with `extra = max(0, width - (end - start))`. A chunk
   inside its section is windowed as today. Every caller (Desk sources, field graph, StewardIQ research agent) gets
   this through `find_evidence`'s `context_char_start`/`context_char_end`.
2. **`search_sections` matches variants and stems.** A query without web-search syntax (no `"`, no standalone word
   `or` in any case, no word starting with `-`) is split into its content words, the words `find_evidence` keeps (`_content_words`: no stopwords,
   longer than 1 character). Each word becomes one clause: the OR of its UK/US spellings (`uk_us_variants`) and
   `<stem>:*` for each stem (`_stems`) of each of those spellings, so `electrolysers` also finds `electrolyzer`. The
   query is the AND of the clauses. When that matches no chunk the
   read may return, the query becomes the OR of the clauses. Such a chunk has the newest chunker version, the
   document's current parser version (#744), no chat-only company, and meets the request's company and document-type
   filters. OR hits are ordered by the sum, over the clauses a chunk matches, of
   `ln(N / n_clause)`: N counts the chunks the read may return, `n_clause` those of them matching the clause. Ties go
   by `ts_rank_cd`, then `chunk_id`. AND hits are ordered as today (`ts_rank_cd`, then `chunk_id`). A query with
   web-search syntax, or with no content word, runs as today (`websearch_to_tsquery`). The response gains
   `match`: `"all"` (every word), `"any"` (the OR fallback) or `"syntax"` (as today).
3. **`-yser` and `-yze` spellings.** `uk_us_variants` (`arp/retrieval/financial_tokens.py`) also pairs these word
   endings, both ways, for words of 7 or more letters: `yser`↔`yzer`, `ysers`↔`yzers`, `yse`↔`yze`, `yses`↔`yzes`,
   `ysed`↔`yzed`, `ysing`↔`yzing` (`electrolyser` ↔ `electrolyzer`, `catalysed` ↔ `catalyzed`). Its word list keeps
   its pairs. Only `uk_us_variants` (and through it `expand_tsquery_word`) changes; `normalize_token`,
   `financial_tokenize` and `UK_TO_US` stay as they are.

## Non-goals

- Section ids, re-indexing and stale chunks: PR #744.
- Dropping heading-only chunks. The duplicated `## Actions` sources came from the window bug, not from such chunks.
- Vector or rerank changes; Desk answer wording.

## Defaults chosen (no owner question)

- A chunk outside its section is windowed on its own instead of failing the turn: the passage is still the right text.
- The OR fallback ranks by the rarity of the matched words, because `ts_rank_cd` over an OR put tables that repeat
  "targets" first in the demo pack.
- `match` tells the agent and the person when the hits cover only some of the words.

## Acceptance

Holdout rows insert their own rows through `ARP_POSTGRES_DSN`: `document_sections` rows with `chunker_version` =
`CHUNKER_VERSION` (the column #744 adds) and `document_chunks` rows with `chunker_version` = `CHUNKER_VERSION`, and no
`document_index_state` row (a document without one is read in every parser version). C is a row the test inserts into
`companies` (`arp.db.models.Company`); its chunks carry `company_id = str(C.id)`, and each chunk's `section_id` names a
section row the test inserts, whose bounds contain the chunk. The test writer starts once #744 is on `main`, as the
builder does. The app is started by `backend/scripts/e2e_stack.sh up`. "Search Q" =
`POST /api/semantic/query/search-sections` `{query: Q, company_ids: [str(C.id)]}` as `approver1`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | — | `context_window(431834, 432307, 433754, 433766, 1500)` | `(431321, 432821)` (the chunk lies outside the section, so the window is the chunk with 513 characters before and 514 after) | unit |
| AC-1a | — | `context_window(100, 300, 200, 1000, 400)` | `(0, 400)` (the chunk crosses the section start, so it counts as outside) | unit |
| AC-2 | — | `context_window(1000, 1100, 900, 5000, 500)` | `(900, 1400)` (regression: inside the section, as today) | unit |
| AC-3 | — | `context_window(10, 60, 2000, 3000, 200)` | `(0, 135)` | unit |
| AC-4 | A document D of C whose full text has the paragraph `We invest EUR 8bn in our distribution networks.` at characters 100–147; its chunk K (100–147) points to a section S with bounds 400–412 | `find_evidence(EvidenceRequest(company_id=C, query="distribution networks invest", profile="fulltext"), settings)` | the passage for K has `context_char_start` ≤ 100 and `context_char_end` ≥ 147 | unit |
| AC-5 | C has chunks `We plan 2 GW of electrolyzer capacity by 2030.` and `Our sector targets are set.` | Search `electrolyser capacity targets` | `match` = `any`; first hit text = `We plan 2 GW of electrolyzer capacity by 2030.` | holdout |
| AC-6 | C has chunks `Electrolyzer capacity targets were raised.` and `We plan 2 GW of electrolyzer capacity by 2030.` | Search `electrolyser capacity targets` | `match` = `all`; exactly 1 hit, text `Electrolyzer capacity targets were raised.` | holdout |
| AC-7 | C has the chunk `Emissions fell in 2025.` | Search `emission` | `match` = `all`; 1 hit | holdout |
| AC-8 | as AC-5 | Search `"electrolyzer capacity"` | `match` = `syntax`; 1 hit, the first chunk (regression: web-search syntax as today) | holdout |
| AC-9 | as AC-5 | Search `targets -sector` | `match` = `syntax`; 0 hits | holdout |
| AC-10 | C has the chunk `The plan and the cost of it.` | Search `the and of` | `match` = `syntax`; 1 hit | holdout |
| AC-10a | C has the chunks `Solar output rose.` and `Wind output fell.` | Search `solar or wind` | `match` = `syntax`; 2 hits | holdout |
| AC-10b | C has the chunk `We plan 2 GW of electrolyzer capacity.` | Search `electrolysers` | `match` = `all`; 1 hit | holdout |
| AC-11 | C has chunks A `Targets and capacity targets.` and B `Electrolyzer capacity.`, and 20 chunks `Capacity and targets row <n>.` (n = 1…20) | Search `electrolyzer capacity targets` | `match` = `any`; first hit is B | holdout |
| AC-12 | as AC-5; another company D has the chunk `Electrolyzer capacity targets were raised.` | Search `electrolyser capacity targets` with `company_ids: [C]` | `match` = `any`; no hit has `company_id` D | holdout |
| AC-13 | — | `uk_us_variants("electrolyser")`; `uk_us_variants("electrolyzers")`; `uk_us_variants("catalysed")` | contain `electrolyzer`; `electrolysers`; `catalyzed` | unit |
| AC-14 | — | `uk_us_variants("use")`; `uk_us_variants("analyse")`; `normalize_token("electrolyser")` | `{"use"}`; contains `analyze`; `electrolyser` (regressions) | unit |
| AC-15 | — | the API contract | `frontend/src/api/openapi.json` and `frontend/src/api/schema.gen.ts` are regenerated; `SearchSectionsResponse` has `match: "all" \| "any" \| "syntax"` | unit |
| AC-16 | Demo pack imported after #744 (re-indexed), stack with stand-ins | Desk start page, scope E.ON, ask `What does E.ON say about its capex plans for grid investment?` | every document source `text` is at least 200 characters long, and none, once stripped, consists only of lines that start with `#`; at least one source text contains `network` or `grid` (case-insensitive) and `invest` | evaluator |
| AC-17 | Demo pack | `search_sections` `electrolyser capacity targets`, no company filter | `match` is `all` or `any`; at least 1 hit; each of the first min(3, number of hits) hits contains `electroly` (case-insensitive) | evaluator |
| AC-18 | `run-recall` on the PR | Retrieval recall job | passes | evaluator |

Must not change: windows inside a section (AC-2); web-search syntax queries (AC-8, AC-9); the UK/US word list and token
normalization (AC-14).
