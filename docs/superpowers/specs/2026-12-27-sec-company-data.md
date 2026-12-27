# SEC company data: reliable, flexible EDGAR queries

Spec: `sec-company-data` · Date: 2026-12-27 · Status: approved on 2026-12-27 under the owner's standing rule for recommended decisions; the load of real data (slice 3) needs its own yes

## Goal

ARP reads SEC EDGAR without wrong or silently missing answers, and one query layer serves two users: the company page
(figures from filings) and Proxy Desk (older filings, last year's vote results).

## What is wrong today

- The company page shows figures from an imported dataset, not from ARP's own SEC reader. Checked against SEC company
  facts for the companies with an SEC number (CIK), revenue differs by more than 2 % for 74 companies. 64 of them are too
  low, because the dataset took contract revenue for total revenue (MetLife 2025: 2.4 instead of 77.1 bn USD).
- ARP reads only the newest page of a company's filing list. For large banks that page goes back about one year, so last
  year's proxy statement or vote result looks as if it did not exist.
- Each caller waits a fixed 0.15 s of its own. Parallel callers together can exceed SEC's limit of 10 requests a second,
  and a 429 or 503 fails the call. A refused contact address looks like a missing filing.
- Foreign filers (20-F, 40-F) have no annual figures.
- Vote results (8-K, item 5.07) are never read, so "support for pay last year" stays empty unless the proxy statement
  states it.

## Decisions

1. No new dependency. edgartools was assessed on 2026-12-27 and stays out of the runtime.
2. An answer is right or empty with a reason. ARP never picks between contradicting tags by guess.
3. Foreign currency figures are returned in the reported currency and not converted. They are not loaded to the company
   page, which compares companies in USD.
4. Net debt and segments on the company page stay with the imported dataset: filers tag debt too differently for a safe
   rule, and segments are not part of the SEC company facts.
5. Votes cast = for + against. Abstentions and broker non-votes do not count.

## Slices (one PR each)

### Slice 1: one SEC client and the full filing list (`risk:normal`)

- `arp/platform/sec_client.py`: `SecClient(user_agent)` with `await get(url) -> httpx.Response`. One limiter per process, at
  most 1 request start in any second: the API runs 4 processes by default, with the worker and the command line that is 6, and
  SEC allows 10. The stand-in for tests is handed to it by `arp/runtime/container.py`. Up to 4
  attempts on 429, 500, 502, 503, 504 and transport errors, waiting `Retry-After` seconds (at most 60) or 1, 2, 4 s. The final
  failure raises `SecUnavailable`, a 403 raises `SecRefused` at once; both are subclasses of `httpx.HTTPError`. A 404 is
  returned as a normal response.
- `EdgarDocumentSource` and `XbrlFactSource` make every request through it. The news readers in `arp/emerging_themes` keep
  their own limiter (out of scope).
- `EdgarDocumentSource.search_filings(cik, forms=(), *, filed_from=None, filed_to=None, items=(), limit=None)` returns a
  `FilingSearch` with `filings`, newest first, and `truncated` (the list is cut off). `list_filings(cik, forms)` keeps its
  signature, its list and its callers. The search reads the newest page, then the older
  pages of `filings.files`, newest first, only when `filed_from` or `limit` is given. It stops when `limit` matching filings
  are found, when the next page ends before `filed_from`, or, without `filed_from`, after 10 older pages; only
  the last case sets `truncated`.
  Older pages are cached like the newest one (`submissions_ttl_hours`).
- `fetch(..., filed_by=...)` looks in the older pages back to 460 days before `filed_by` when the newest page has no
  matching filing. Without `filed_by` it reads the newest page only, as today. Without `strict`, a filing whose download
  fails is left out and the others are returned, as today. When SEC refuses or cannot be reached, `fetch` returns the stored
  filings, as today; `SecRefused` or `SecUnavailable` is raised only when none is stored.
- A form matches exactly. `10-K` does not include `10-K/A`; amendments are asked for by name.
- `GET /api/companies/{ref}/sec/filings` with `form` (repeatable), `filed_from`, `filed_to`, `item` (repeatable), `limit`
  (default 50, 1 to 200). Answer: `{"cik", "truncated", "filings": [{"accession", "form", "filed_at", "report_date", "items",
  "url"}]}`, newest first.
- Proxy Desk's search for missing facts shows the refusal message below instead of "EDGAR could not be reached" when SEC
  refuses.

### Slice 2: figures from the filings (`risk:normal`)

- `arp/domains/data_hub/sec_figures.py`: `figures(facts_json, metrics, *, years=None, period="annual")`.
- Metrics and their tags:

| Metric | us-gaap, first with a value wins | ifrs-full |
|---|---|---|
| `revenue` | `total_tag()` of `arp/ingestion/xbrl_revenue.py` | `Revenue`, else `RevenueFromContractsWithCustomers` where it is the whole (below) |
| `operating_income` | `OperatingIncomeLoss` | `ProfitLossFromOperatingActivities` |
| `net_income` | `NetIncomeLoss`, `ProfitLoss` | `ProfitLossAttributableToOwnersOfParent`, `ProfitLoss` |
| `rnd` | the two tags of `RND_TAGS` | `ResearchAndDevelopmentExpense` |
| `capex` | the four tags of `CAPEX_TAGS` | `PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities` |
| `operating_cash_flow` | `NetCashProvidedByUsedInOperatingActivities`, `NetCashProvidedByUsedInOperatingActivitiesContinuingOperations` | `CashFlowsFromUsedInOperatingActivities` |
| `free_cash_flow` | operating cash flow − capex of the same period | same |
| `total_assets` | `Assets` | `Assets` |
| `equity` | `StockholdersEquity`, `StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest` | `EquityAttributableToOwnersOfParent`, `Equity` |

- **Parts of a figure:** for `rnd` a tag with less than half of the other tag's value is passed over (Johnson &
  Johnson reports 0.1 bn under the first R&D tag and 14.7 bn under the second). IFRS contract revenue is `contradictory` where
  `RevenueFromSaleOfGoods` or `InterestRevenueCalculatedUsingEffectiveInterestMethod` is larger (argenx, Barclays).
- **Same period:** period ends up to 7 days apart are one period (Domino's 2022-12-31 and 2023-01-01).
- **Annual:** periods of 350 to 380 days from 10-K, 20-F, 40-F and their amendments. Per tag and period the value filed last
  wins, so a restated year shows the restated value. The fiscal year is `fiscal_year_of(period_end)`. Default: the five
  newest fiscal years.
- **Quarter:** periods of 80 to 120 days (Kroger's first quarter has 16 weeks) from 10-Q and 10-Q/A; balance sheet metrics take the quarter's end date.
  `fiscal_year` is the year the quarter ends in (`fiscal_year_of`). Default: the eight newest; `year` filters by
  that year. The fourth quarter is in no 10-Q and is not listed. Cash flow is usually filed for the year to date only and is
  then `not_reported`.
- **Which periods are listed:** the ends of such periods in which any of the nine metrics has a value, whichever metrics are
  requested. Balance sheet metrics are taken at those dates only, so last year's closing balance in a 10-Q adds no quarter.
- **Taxonomy and currency:** those in which `Assets` is reported in the newest annual report. With two currencies there, the
  one that is not USD (USD is then a convenience figure). With both taxonomies there, us-gaap. Without `Assets` in an
  annual report the same rule applies to all tags of the table.
- Status: `found`, `not_reported` (no tag holds a value; free cash flow: an input is missing) or `contradictory` (revenue
  tags hold values but none is the total). Only `found` has a value. Every requested metric has one line per listed
  period.
- `fact_for_tags`, `annual_revenue` and `quarter_revenue` stay as they are. Proxy Desk and extraction keep the value of the
  year's own 10-K, because they quote that filing; the figures here show the restated value.
- `GET /api/companies/{ref}/sec/figures` with `metric` (repeatable, default all), `year` (repeatable), `period` (`annual` or
  `quarter`, default `annual`). Answer: `{"cik", "figures": [{"metric", "fiscal_year", "period_start", "period_end", "value",
  "unit", "status", "tag", "form", "filed_at", "url", "inputs"}]}`, ordered by metric as in the table, then newest period
  first. `value` is in single currency units, `unit` is the currency code, `tag` is like `us-gaap:Revenues`, `url` is
  `https://www.sec.gov/Archives/edgar/data/<cik>/<accession without dashes>/<accession>-index.htm`. `inputs` is
  `["operating_cash_flow", "capex"]` for `free_cash_flow` and `[]` otherwise.

Both endpoints answer 404 for an unknown company, 422 `No SEC number (CIK) for <name>`, 502 `SEC refused the request. Set
ARP_EDGAR_USER_AGENT to a name and a contact address.` and 503 `SEC could not be reached. Try again later.` When SEC has
nothing for the number (404), they answer 200 with an empty list.

### Slice 3: fill the company page (`risk:high`: changes stored data)

- Source `sec_company_facts`, shown as "SEC company facts"; fields `prov:sec_company_facts:<metric>` for `revenue`,
  `operating_income`, `capex`, `rnd`, `free_cash_flow` in "USD million", for the five newest fiscal years.
- `arp db companies load-sec [--company REF ...] [--dry-run FILE]` covers every company with a CIK whose figures are in USD.
  Only figures that differ from the stored SEC figure are written, as one source load per company: its payload is the CIK and
  these figures as JSON, its `as_of` the newest filing date in them. A company without such a figure gets no load. The figures
  are ingested even when `record_load` answers `unchanged`: a figure that was closed can come back with the same payload.
- Where two periods end in one fiscal year (a changed year end), the load takes the later one.
- For each company, metric and fiscal year, in one transaction per company:
  1. `found`: the figure becomes a current fact, and imported totals (`prov:strata_*`, empty basis) of that metric and year
     are closed (`valid_to`);
  2. `contradictory`: the imported totals and an earlier SEC company facts figure are closed, so the page shows none;
  3. `not_reported`: an earlier SEC company facts figure is closed, imported totals stay (R&D from the EU scoreboard). An
     imported total closed by an earlier load is not opened again; the page then shows none.

  4. **Wrong year**, decided before 1 to 3 on the imported totals open at the start, for every fiscal year that has one: the
     import dates some years one off (Home Depot's year to 2026-02-01 is stored as 2025; about 35 companies). Two figures are
     equal when they differ by at most 0.05 USD million, as the import rounds to one decimal. When more imported totals of a
     year equal SEC's figures of a neighbouring year than of the year itself, all imported totals of that year are closed, net
     debt included, also where rule 3 would keep them. A tie closes nothing. A closed total without an SEC figure has the
     status `wrong_year` in the dry run. The import starts in 2021, so SEC's five newest years hold every neighbour needed.

  Closing keeps the history; nothing is deleted. It also runs when no figure is written, so `load-sec` after a new
  `import-strata` restores the state. Until then the readers below prefer the SEC figure when both are open for a year.
- A saved rating names its fields. The command, also as a dry run, prints every saved rating that uses a closed imported field:
  `Rating <name> uses <metric> from the imported dataset; switch it to SEC company facts`. It changes no rating.
- The readers that look for `prov:strata_*` (`company_list.py`, `company_ledger.py`, `report_inputs.py`, `company_gaps.py`)
  accept the new source too.
- Net debt stays imported and is closed only for a wrong year; revenue breakdowns stay imported and are never closed.
- Figures on the page, in the list and in reports are placed by `fiscal_year_of(period_end)`. Shares (capex, R&D, segments)
  match on that year instead of the exact date. The largest segment is of the newest year that has segments and a revenue
  total.
- The fiscal year is the year the period ends in, so Home Depot's year to 2026-02-01 is 2026 here, while the company and the
  newest filing on the page call it 2025. That is the rule of PR 1245, not an error.
- `--dry-run` writes a CSV with `company, cik, metric, fiscal_year, shown_today, new_value, change_pct, status`, one line for
  every figure that would change, appear or disappear, and stores nothing. `change_pct` has one decimal and is empty when
  either value is empty or `shown_today` is 0. A company that fails is printed with its reason and does not stop the others;
  exit code 1 when any failed. A company with another currency is printed as `skipped: reports in <currency>`.
- The load into the real database happens only after the owner has seen the dry run and said yes. The demo data pack is
  rebuilt after that.

### Slice 4: last year's vote on pay for Proxy Desk (`risk:normal`)

- `arp/domains/stewardiq/vote_results.py`: `say_on_pay_result(html) -> {"for", "against", "abstain", "support_pct", "quote"} |
  None`. It reads the item 5.07 table of the advisory vote on executive pay. None when there is no such table, when two
  candidates have different numbers, or when the numbers are not whole vote counts. The vote on how often to vote on pay is
  not a candidate.
- The search for missing facts (`vote_gaps.py`) asks `search_filings` for 8-K and 8-K/A with item 5.07 filed 270 to 460 days
  before the meeting and takes the newest one with a result. That filing is stored as a vote document (form `8-K`), the fact
  `prior_say_on_pay_support_pct` (one decimal) is grounded in the quoted row, and the key is not sent to the model.
- Without a result, the proxy statement is read for the key by the model, as today. The key then ends `found`, `not_found`
  (every 8-K in the window loaded, none has a result, and the proxy statement gave none; also when the window has no 8-K) or
  `error` (SEC failed on the 8-Ks and the proxy statement gave none).
- A figure that is already stored is not overwritten. Whether the search as a whole fails still depends on the proxy statement
  and the 10-K, as today.
- `test_vote_gaps.py::test_a_key_that_lists_the_8k_never_ends_not_found` pins the old behaviour and is replaced.
- A meeting without a date has no window: the key then ends `error` unless the proxy statement states the figure.
- The fixtures come from www.sec.gov, which refuses callers without a contact address. They need the owner's answer on the
  contact; the parser is built and tested on written examples before that, and slice 4 merges only with the 40 excerpts.
- Fixtures: `backend/tests/fixtures/say_on_pay/`, 40 item 5.07 excerpts of 8-Ks from the Proxy USA list and `expected.json`,
  read by hand before the parser is written.

## Not included

Full-text search in EDGAR, insider forms, 13F, a scheduled refresh of the figures, currency conversion, segment figures from
SEC, a link to the filing on the company page (the figures endpoint has it).

## Stand-ins for tests

With `ARP_STANDINS_DIR` set, `SecClient` answers from `<dir>/sec.json`: `{"<url>": {"status": 200, "headers": {}, "body":
<JSON or text>}}`; a list of such answers is given out in order, then the last one repeats; `"status": 0` is a transport error;
a URL that is not in the file answers 404. Each request is logged to `calls.jsonl` as `{"kind": "sec", "url"}` and each wait
between attempts as `{"kind": "sec_wait", "seconds"}` without waiting. Files cached from earlier answers are not used while
stand-ins are active. This holds for the API, the worker and the command line.

## Acceptance

In rows about figures and `load-sec`, the SEC data also holds a 10-K with `Assets` in USD unless the row says otherwise.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | SEC answers the filing list with 503, 503, 200 | `GET /api/companies/{ref}/sec/filings` | 200 with the filings; `calls.jsonl` has 3 requests and the waits 1 and 2 | holdout |
| AC-2 | 429 with `Retry-After: 7`, then 200 | the same | 200; one wait of 7 | holdout |
| AC-3 | 429 with `Retry-After: 600`, then 200 | the same | 200; one wait of 60 | holdout |
| AC-4 | a transport error, then 200 | the same | 200; one wait of 1 | holdout |
| AC-5 | 503 every time | the same | 503 `SEC could not be reached. Try again later.` after 4 requests | holdout |
| AC-6 | 403 | the same | 502 `SEC refused the request. Set ARP_EDGAR_USER_AGENT to a name and a contact address.` after 1 request | holdout |
| AC-7 | 4 requests started together through two `SecClient` objects, real clock | they finish | no window of one second holds more than 1 request start | unit |
| AC-8 | the newest page starts at 2026-01-10; an older page (2025-01-02 to 2026-01-09) holds a DEF 14A filed 2025-04-07; the next page ends 2024-12-31 | `form=DEF 14A&filed_from=2025-01-01` | that filing with its archive URL, `truncated` false; the page that ends 2024-12-31 is not requested | holdout |
| AC-9 | 12 older pages without a DEF 14A | `form=DEF 14A` | `filings` empty, `truncated` true, 10 older pages requested | holdout |
| AC-10 | a 10-K and a 10-K/A | `form=10-K` | only the 10-K | holdout |
| AC-11 | the same | `form=10-K&form=10-K/A` | both, newest first | holdout |
| AC-12 | 8-Ks with items `5.07` and `2.02,9.01` | `form=8-K&item=5.07` | only the first | holdout |
| AC-13 | the newest page holds no DEF 14A filed by 2025-06-30, an older page does | `EdgarDocumentSource.fetch(company, [PROXY_DEF14A], filed_by="2025-06-30")` | the DEF 14A of the older page | unit |
| AC-14 | the DEF 14A loads, the 10-K answers 503 every time | `fetch` of both without `strict` | the DEF 14A alone | unit |
| AC-15 | a company without CIK | either endpoint | 422 `No SEC number (CIK) for <name>` | holdout |
| AC-16 | an unknown company | either endpoint | 404 | holdout |
| AC-17 | SEC answers 404 for the number | either endpoint | 200 with an empty list | holdout |
| AC-18 | `limit=0` or `limit=201` | filings | 422 | holdout |
| AC-19 | `Revenues` 16,937 m and contract revenue 15,202 m USD for 2025 | `metric=revenue&year=2025` | one figure: 16937000000, `USD`, `found`, `us-gaap:Revenues`, the filing's `-index.htm` URL | holdout |
| AC-20 | contract revenue 1,657 m, net interest income 6,948 m, no total | the same | `contradictory`, value null | holdout |
| AC-21 | no R&D tag | `metric=rnd&year=2025` | `not_reported`, value null | holdout |
| AC-22 | a 20-F with ifrs-full `Revenue` of 100 m EUR and 108 m USD for 2025, `Assets` in both | `metric=revenue&year=2025` | 100000000, `EUR`, form `20-F` | holdout |
| AC-23 | operating cash flow 500 and capex 120 for 2025, only cash flow for 2024 | `metric=free_cash_flow&year=2025&year=2024` | 2025: 380 with `inputs` `["operating_cash_flow", "capex"]`; 2024: `not_reported` | holdout |
| AC-24 | 2024 revenue was 90 in the 10-K for 2024 and 88 in the 10-K for 2025 | `metric=revenue&year=2024` | 88 with `form`, `filed_at` and `url` of the later filing | holdout |
| AC-25 | years ending 2023-01-01 and 2023-12-31 | `metric=revenue` | both, as fiscal years 2022 and 2023 | holdout |
| AC-26 | 10-Q revenue for the quarter (90 days) and the half year (181 days) to 2026-06-30, no R&D | `period=quarter&metric=revenue&metric=rnd` | two lines for 2026-06-30: revenue with the 90-day value, R&D `not_reported` | holdout |
| AC-27 | an unknown metric `ebitda` | figures | 422 | holdout |
| AC-28 | SEC answers 403 / 503 every time | figures | 502 / 503 with the messages of AC-6 / AC-5 | holdout |
| AC-29 | imported revenue 2025 of 2,436, SEC says 77,084 (USD million) | `load-sec --dry-run out.csv` | the CSV has `2436, 77084, 3064.4, found`; the company page still shows 2,436 | holdout |
| AC-30 | imported revenue 2023 of 1,484, SEC `contradictory` | the same | the CSV has `1484`, two empty cells, `contradictory` | holdout |
| AC-31 | as AC-29 | `load-sec`, then `GET /api/companies/{ref}/ledger` | revenue 2025 is 77,084 with source "SEC company facts" | holdout |
| AC-32 | as AC-29 | `load-sec`, then the company list and the company report | both show 77,084; the list is ordered by it | holdout |
| AC-33 | as AC-30 | `load-sec`, then the ledger | revenue 2023 is empty | holdout |
| AC-34 | revenue 2023 was loaded as 1,500; SEC now gives `contradictory` | `load-sec` again | revenue 2023 is empty | holdout |
| AC-35 | two companies with the same newest filing date, both loaded, SEC data unchanged | `load-sec` a second time | the number of stored observations and current facts is the same | unit |
| AC-36 | imported R&D 2025 of 50, SEC `not_reported` | `load-sec` | R&D 2025 stays 50 | holdout |
| AC-37 | a loaded company with imported net debt and segments | the ledger before and after | net debt values, segment names and segment values are the same | holdout |
| AC-38 | a company without CIK with imported figures | `load-sec` | its figures are unchanged | holdout |
| AC-39 | a company that reports in EUR | `load-sec` | its figures are unchanged; the output has `skipped: reports in EUR` | holdout |
| AC-40 | SEC fails for one of three companies | `load-sec` | the other two are loaded, the failed one is printed with its reason, exit code 1 | holdout |
| AC-41 | segments with period end 2025-12-31 (largest 60), SEC revenue 100 for the year ending 2025-12-28 and 110 for 2026 | the company list after the load | the largest segment has a share of 60.0 % | holdout |
| AC-42 | the demo pack with a loaded company | the company page is opened from the list at 1440 and 390 px and reloaded | the finance block shows the SEC figures with "SEC company facts"; no text overlaps | evaluator |
| AC-43 | an item 5.07 table on executive pay: 900 for, 100 against, 50 abstain, 30 broker non-votes | `say_on_pay_result` | support 90.0 and the quoted row | unit |
| AC-44 | the same and a vote on its frequency (700 one year, 10 two years, 290 three years) | the same | support 90.0 | unit |
| AC-45 | no vote on pay; or two pay tables with different numbers | the same | None | unit |
| AC-46 | a meeting on 2026-04-28 without the fact; an 8-K item 5.07 filed 2025-05-01 with 900/100 | the search for missing facts | the fact is 90.0 with the filing's URL; no model prompt in `calls.jsonl` asks for `prior_say_on_pay_support_pct` | holdout |
| AC-47 | the same with a stored value 88.0 | the same | 88.0 stays | holdout |
| AC-48 | the only 8-Ks with item 5.07 were filed 2024-05-02 and 2026-04-30; the proxy statement does not state the figure | the same | the key ends `not_found` | holdout |
| AC-49 | SEC answers 503 for the 8-K of 2025-05-01; the proxy statement does not state the figure | the same | the key ends `error` | holdout |
| AC-50 | an 8-K of 2025-05-01 with 900/100 and an 8-K/A of 2025-05-20 with 800/200 | the same | 80.0 | holdout |
| AC-51 | the 40 excerpts in `backend/tests/fixtures/say_on_pay/` | the parser runs on them in CI | at least 36 equal `expected.json`, none has a different number, the rest are None | unit |
| AC-52 | SEC cannot be reached, or answers 403; an earlier fetch stored the 10-K | `EdgarDocumentSource.fetch` | the stored 10-K, as today | unit |
| AC-54 | a loaded company; then the dataset is imported again with revenue 2025 of 2,500 | the ledger, before `load-sec` runs again | revenue 2025 is 77,084 | holdout |
| AC-55 | a saved rating that uses the imported revenue | `load-sec --dry-run out.csv` | the output has `Rating <name> uses revenue from the imported dataset; switch it to SEC company facts` | unit |
| AC-56 | a 10-Q for 2026-03-31 that also states the balance of 2025-12-31 | `period=quarter&metric=total_assets` | one line, for 2026-03-31 | holdout |
| AC-57 | R&D 109 under the first tag and 14,665 under the second for 2025 | `metric=rnd&year=2025` | 14,665 | unit |
| AC-58 | a 20-F with contract revenue 11,110 and interest income 36,189, no `Revenue` | `metric=revenue&year=2025` | `contradictory`, value null | unit |
| AC-59 | the years to 2026-02-01 (revenue 164,683.4, capex 3,679, net debt 48,008) and 2025-02-02 are imported as 2025 and 2024; SEC has both (revenue 164,683,430,000 for the first) | `load-sec` | 2026 and 2025 show SEC's figures of the years that end in them, 2024 and net debt are empty; the dry run lists net debt 2025 as `wrong_year` | unit |
| AC-60 | revenue 2025 of 100 was loaded, then closed as `contradictory`; SEC gives 100 again from the same filing | `load-sec` | revenue 2025 is 100 | unit |
| AC-53 | a year restated in the next 10-K (90, then 88) | Proxy Desk's figures of the first year | 90, as today | unit |

Must not change: the stored-filing fallback (AC-52), Proxy Desk's own figures (AC-53), figures of companies without CIK (AC-38),
net debt (but for a wrong year, AC-59) and segments on the company page (AC-37), ARP never votes.
