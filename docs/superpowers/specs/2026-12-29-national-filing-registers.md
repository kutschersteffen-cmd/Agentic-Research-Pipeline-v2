# National filing registers: annual reports from France, Brazil, Japan and Korea

Status: approved on 2026-12-29 by the project coordinator under the owner's standing delegation (at 2c2bee7)
Slug: `national-filing-registers`
Risk: slices 1 and 2 `risk:normal`; slices 3 and 4 `risk:high` (each adds a key). No table, no Alembic revision, no new dependency.
Size: `L`, four slices, one PR each, in the order 1 → 2 → 3 → 4. Each PR says `Spec: national-filing-registers` and lists its
rows in a line `Rows: AC-…`.

## Intake

Owner's decision of 2026-12-29 (decision card, "Auch Japan und Korea"): connect the official company registers of France,
Brazil, Japan and Korea, next to SEC EDGAR and ESEF. The owner applies for the two free keys (EDINET, OpenDART).

## Goal

An analyst who searches for documents gets the annual report of a French, Brazilian, Japanese or Korean company from the
official register of that country, as is the case today for US companies (SEC EDGAR). Where ARP cannot fetch the report, the
analyst reads why, and gets a link when the register lists the report.

## Basis (measured on 2026-12-29 with the companies in the data pack)

| Register | Access | What it holds | Companies matched |
|---|---|---|---|
| France, info-financiere.gouv.fr | JSON interface, no key | annual reports, mostly ESEF packages in French | 49 of 50 ordinary shares have a package |
| Brazil, CVM open data | weekly CSV files, no key; the reports are on a second server | annual statements, sustainability reports | 36 of 38 by ticker root; all 36 have annual statements, 27 a sustainability report |
| Japan, EDINET API v2 | free key; lists by day only | annual securities reports (PDF) | 59 of 60 sampled through OpenFIGI |
| Korea, OpenDART | free key | annual business reports (XML) | stock code is part of the ISIN; not tested, needs a key |

Five French packages were read with today's ESEF parser without a change. Nothing was fetched from Japan's or Korea's document
interfaces, because there is no key yet: slices 3 and 4 follow the published interface descriptions.

**Brazil's document server.** `rad.cvm.gov.br` answers 403 to our cloud environment. ARP does not work around that. It shows
the report's title, date and link instead. Whether the server answers from the owner's own environment is not known;
`arp discover registers` (below) shows it there in one step.

## Decisions taken (defaults; any can be changed before approval)

1. **Place.** The registers are a step of the document search, after SEC EDGAR and ESEF and before the web search. They run for
   "Official filings" and for "Filings + company websites".
2. **Which register.** The first two letters of the ISIN decide: `FR`, `BR`, `JP`, `KR`. Without an ISIN no register is asked.
   A company listed in France with a Dutch ISIN (Airbus) is not in this step.
3. **One report per type.** The newest annual report, for Brazil also the newest sustainability report, filed in the last 548
   days (the limit ESEF uses). Older years are not collected. An annual report keeps today's type label `10-K`.
4. **No double work.** An annual report that ESEF found and that is current is not searched again in a register; a sustainability
   report still is. An annual
   report loaded from a register replaces the web search for the annual report, as with ESEF. A report that is only listed does not.
5. **A register failure never fails the search.** It becomes a note on the company.
6. **Keys** are the settings `ARP_EDINET_API_KEY` and `ARP_OPENDART_API_KEY`. Without a key the register is not contacted. A key
   is added to a request only when it is sent and appears in no log, stored link, API answer or error text.
7. **Manners.** One request at a time per register, with a fixed pause between two requests: France 1 s, Brazil 10 s (its
   robots.txt), Japan 3 s, Korea 1 s. The full pause stands before every request to a register except the first one of a run,
   whichever host of that register it goes to, report files included. The requests carry the setting `discovery_user_agent`. On 429 or
   5xx ARP asks again after 5, 10 and 20 s (in place of the pause) and then gives up. On 403 it does not ask again: that host gets
   no further request in the same run, and the other companies get the same note. The same holds when a register's lists gave up on two
   companies in a row.
8. **OpenFIGI for Japan only.** It turns an ISIN into the Japanese stock code; only the ISIN is sent. A ticker that ARP holds is
   used first when it looks like a Tokyo code: a digit and three digits or capital letters, then nothing, or a dot or space and a suffix.
9. **A switch.** `ARP_FILING_REGISTERS` lists the registers in use; empty turns the step off. Each slice adds its register to the
   default: `fr`, then `fr,br`, `fr,br,jp`, `fr,br,jp,kr`. An unknown name stops the start with a message that lists the known ones.
10. **Financial years that end by June.** Argus expects last year's report. A register report whose period ended in January to June
   of the year after the expected one also passes that check, because most of its financial year lies in the expected year. This matters for Japan, where most
   years end on 31 March, and for French companies such as Alstom. Built in slice 1. The line shows the year of the period end.

## Terms read on 2026-12-29

- France: open data of the state (Etalab 2.0), limit of 5,000 requests a day from the response headers. The site's robots.txt
  closes `/api/` for crawlers; ARP uses it because it is the interface the site documents for programs.
- Brazil: ODbL, source must be named. robots.txt closes `/api/` and asks for 10 s between requests; ARP reads only `/dados/`.
- Japan: PDL 1.0, source must be named. Loading outside the API is forbidden, and so is much traffic in a short time.
- Korea: free use of the filings; normally 20,000 requests a day, and too much traffic can be blocked.

`docs/INSTALLATION.md` gets a short section: the four registers, their hosts (for a network allow list), sources and terms, and
where to apply for the two keys and which settings hold them.

## What the four slices share (built in slice 1)

**Code.** A sub-package `arp/discovery/registers/`: one module per register and one shared client for pause, retries, 403 stop and
keys. Downloads go through `download_documents`, so stored files, captures and change events work as today.

**Note per company.** `DiscoveryCompanyResult.register_notes` is a list of `{register, state, doc_type, message, link}`. `register`
is `fr`, `br`, `jp` or `kr`. `link` is null when there is none. `doc_type` is null when the note is about the register as a whole.
`<Register>` is "French register (AMF)", "Brazilian register (CVM)", "Japanese register (EDINET)" or "Korean register
(OpenDART)"; `<report>` is "annual report" or "sustainability report".

| state | message |
|---|---|
| `loaded` | `<Register>: <report> filed <2026-03-17>.` |
| `listed` | `<Register> lists “<title>”, filed <2026-03-17>, but the download failed (403). Open it there and add the file by hand.` In the brackets: the status the server gave, “no connection”, or “no report in the file”. |
| `none` | `<Register>: no <report> filed in the last 18 months.` |
| `not_mapped` | `<Register>: no company found for ISIN <ISIN>.` |
| `needs_key` | `<Register> needs a key: set <setting name>.` |
| `key_refused` | `<Register> refused the key in <setting name>.` |
| `limit` | `<Register>: the daily limit is reached. Search again tomorrow.` |
| `unavailable` | `<Register> did not answer (<status, or “no connection”>).` For OpenFIGI: `Japanese register (EDINET): OpenFIGI did not answer (<status>), so the company code is unknown.` |

In every register a report that is listed but cannot be loaded is `listed`. `unavailable` is for lists and company codes.

**Argus, step 2.** `GET /argus/flows/{id}` has `register_notes`: for each company those of the last search
that included it, each with `company_id`. Below the
company's name stands every note except `loaded` and Brazil's `none` for the sustainability report, and the link "Open in the
register" where `link` is set. A file from a register is an "Official filing" and counts as the right company, because it was
found by its identifier; its year is the year of the period end, from the file or the register, else the year in the title.

**Check command.** `arp discover registers` sends each register in use one small request and prints one line each: `<Register>: ok`,
or the message of the state. For Brazil it also asks for one report, the first annual statements in the list, and prints
`Brazilian register (CVM), reports: ok` or `Brazilian register (CVM), reports: refused (403)`. Exit code 0 when every line is ok, else 1.
It asks no OpenFIGI and ignores kept files. The requests:

| Register | Request of the check |
|---|---|
| France | `https://www.info-financiere.gouv.fr/api/explore/v2.1/catalog/datasets/flux-amf-new-prod/records?limit=1` |
| Brazil | this year's `ipe_cia_aberta_<year>.zip`, on 404 last year's; then the `Link_Download` of its first row with `Tipo` "Demonstrações Financeiras Anuais Completas" |
| Japan | `https://api.edinet-fsa.go.jp/api/v2/documents.json?date=<yesterday in Tokyo>&type=2` |
| Korea | `https://opendart.fss.or.kr/api/list.json?bgn_de=<yesterday in Seoul>&end_de=<the same>&page_count=1`; `status` 013 is ok too |

**Stand-in.** With `ARP_STANDINS_DIR` set, every request of the registers (lists, code files, OpenFIGI, report files) is answered
from `registers.json` in that folder: `{"<url without key>": {"status": 200, "headers": {}, "body": <JSON or text>}}`. `"file":
"<name>"` instead of `body` gives the bytes of that file in the folder. A list of answers is given out in order; status 0 is a
broken connection; a URL that is not in the file answers 404. `calls.jsonl` gets
`{"kind": "register", "register": "fr", "url": "<url without key>", "key": <true if one was added>}` per request and
`{"kind": "register_wait", "seconds": n}` per wait, which is not slept. Query parameters stand in the order given below, percent-encoded
as `urllib.parse.urlencode` does. Kept lists, stored EDINET days and stored OpenFIGI answers count under stand-ins only while the
content of `registers.json` is unchanged; a changed file starts with nothing kept.

## Slice 1: France (`risk:normal`)

- One request per company: `https://www.info-financiere.gouv.fr/api/explore/v2.1/catalog/datasets/flux-amf-new-prod/records` with
  `where=identificationsociete_iso_cd_isi="<ISIN>" and subtype_of_information in ("Registration document","Annual financial and audit reports")`,
  `order_by=uin_dat_amf desc`, `limit=100`.
- Used fields: `uin_dat_amf` (filing day), `informationdeposee_inf_tit_inf` (title), `subtype_of_information`, `url_de_recuperation`.
- Candidates are files ending in `.zip`, `.xbri` or `.xhtml`. Not a candidate: a title with "résultats", "results", "communiqué",
  "press release", "pilier 3", "pillar 3" or "20-F" (upper or lower case). The newest "Registration document" comes first, unless an "Annual
  financial and audit reports" candidate was filed more than 180 days after it. Without a "Registration document" the newest other candidate.
- `.xbri` is a ZIP package and is stored as `.zip`. When a file cannot be loaded or has no readable report inside, it is dropped and
  the next candidate (newest first) is tried, at most three in all.
- If there was no candidate, or none of them worked: the newest PDF whose title has none of the words above nor "mise à disposition", "availability" or
  "modalités". Otherwise the state is `listed` for the first file tried, package or PDF; if there was none to try, `none`.
- The company fields that Argus passes to the search now include the ISIN and ticker ARP holds, not only LEI and CIK.
  With several ISINs, one that begins with `FR`, `BR`, `JP` or `KR` is taken before others, the latest entry first.

## Slice 2: Brazil (`risk:normal`)

- Lists: `https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_<year>.zip` (filings) and
  `.../DOC/FCA/DADOS/fca_cia_aberta_<year>.zip` (stock codes), CSV in Latin-1 with `;`. This year and last year; kept for 7 days,
  so one search of many companies loads each file once. A year's file that answers 404 (early January) counts as empty and is not kept.
- Company: characters 3 to 6 of the ISIN are the root of the ticker. The company is the one `CNPJ_Companhia` in
  `fca_cia_aberta_valor_mobiliario_<year>.csv` whose `Codigo_Negociacao` is that root plus one or two digits. No or more than one
  company: `not_mapped`.
- Each ZIP holds the CSV of the same name (`ipe_cia_aberta_<year>.csv`), the header in the first line, dates as `2026-01-29`. Columns of the
  first: `CNPJ_Companhia;Nome_Companhia;Codigo_CVM;Data_Referencia;Categoria;Tipo;Especie;Assunto;Data_Entrega;Tipo_Apresentacao;Protocolo_Entrega;Versao;Link_Download`.
- Annual report: `Tipo` "Demonstrações Financeiras Anuais Completas", or `Tipo` "Relatório Anual" when its `Data_Referencia` is not
  older. Sustainability report:
  `Categoria` "Relatório de Sustentabilidade", "Relato Integrado" or "Relatório de Informações Financeiras Relacionadas à
  Sustentabilidade - Padrão ISSB". Latest `Data_Referencia` first, then highest `Versao`, then latest `Data_Entrega`; filed in the last
  548 days. The title in a note is `Assunto`, or `Tipo`, or `Categoria`, the first that is not empty.
- The report is loaded from `Link_Download`. Any answer but a PDF gives the state `listed` with that link; a 200 with
  something else than a PDF is “no report in the file”. After a 403 ARP asks the report server nothing more in this run and gives the other companies `listed` too.

## Slice 3: Japan (`risk:high`, needs the EDINET key)

- Company: the ticker ARP holds, else `POST https://api.openfigi.com/v3/mapping` with the ISIN and `exchCode` `JP`. The first four
  characters plus `0` are the securities code in `https://disclosure2dl.edinet-fsa.go.jp/searchdocument/codelist/Edinetcode.zip`
  (CSV in cp932, kept for 30 days), which gives the EDINET code and the end of the financial year. The answers of OpenFIGI are stored, failures are not.
- The ZIP holds `EdinetcodeDlInfo.csv`. Its first line gives the date and the count, the second the column names. Used: column 1 `ＥＤＩＮＥＴコード`
  ("E00004"), 6 `決算日` ("5月31日"), 12 `証券コード` ("13760").
- EDINET lists filings by day only. An annual report is due three months after the year end. ARP reads the weekdays from 105 days
  after the latest year end (or today, if earlier) back to 30 days after it, and stops at the company's report; if there is none,
  the same for the year before. Request: `https://api.edinet-fsa.go.jp/api/v2/documents.json?date=<day>&type=2`.
- The annual reports of a day (from `results`: `docTypeCode` "120", then `docID`, `edinetCode`, `periodEnd`, `docDescription`, `submitDateTime`) are stored in `app_documents` and
  serve all companies. A day more than two days old is read once; younger days are read again.
  A day without filings is a 200 with empty `results`. Any other answer gives `unavailable`, ends the search for the company, and the day is
  not stored.
- File: `https://api.edinet-fsa.go.jp/api/v2/documents/<docID>?type=2` (PDF). The key goes into `Subscription-Key`.
- EDINET reports errors inside a 200 answer: `{"StatusCode": 401}` is `key_refused`, any other `StatusCode` or a
  `metadata.status` other than "200" is `unavailable` with that number (429 after the three waits). A withdrawn report counts as not there.

## Slice 4: Korea (`risk:high`, needs the OpenDART key)

- Company: characters 4 to 9 of the ISIN are the stock code; if `https://opendart.fss.or.kr/api/corpCode.xml` (kept for 7 days) does not
  have it, the same code with `0` as last character (preferred shares). That address
  gives a ZIP with `CORPCODE.xml`: `<result><list><corp_code>00126380</corp_code><corp_name>…</corp_name><stock_code>005930</stock_code>…</list>…</result>`.
- `https://opendart.fss.or.kr/api/list.json?corp_code=<code>&bgn_de=<today − 548 days>&end_de=<today>&last_reprt_at=Y&pblntf_detail_ty=A001&page_count=100`
  (days as `20261229`, in Seoul): from `list` the entry with the newest `rcept_dt`; also used `report_nm` and `rcept_no`. The period end is in
  its name, "사업보고서 (2025.12)".
- File: `https://opendart.fss.or.kr/api/document.xml?rcept_no=<number>`, a ZIP; its largest `.xml` is the report and is stored as
  `<number>.xml`. A new reader turns it into text and tables like an HTML report. It accepts UTF-8 and EUC-KR and files that are not well-formed XML.
- The key goes into `crtfc_key`. `status` in the answer: `000` ok, `010`, `011`, `012` and `901` `key_refused`, `013` `none`, `020` `limit`,
  everything else `unavailable`.

## Order of the keys

Slices 3 and 4 are built and tested with stand-ins. Before either is merged, `arp discover registers` and one real report per
register are run with the owner's key; without a key the PR stays open.

## Not included

Older years, half-year and quarterly reports, corrections of Japanese reports (`docTypeCode` 130), Brazil's structured figures (DFP, FRE),
English translations, other countries, a screen for entering keys, and any way around a refused download.

## Glossary and decisions

"Filing register" is the official place where listed companies must file reports. It is not the app's identity register, which
holds company identifiers. `GLOSSARY.md` gets the term in slice 1. No ADR.

No prototype: the screen gets one line of text and a link in an existing table.

After slice 1 `openwiki/` needs an update for the document search.

## Acceptance

"Flow" is an Argus project with source "Official filings", `ARP_ESEF_ENABLED=false` and the stand-ins; "search" is
`POST /argus/flows/{id}/documents/find` until the run has ended; "note" is `register_notes` in `GET /argus/flows/{id}`. Dates such as
"40 days ago" count from the day of the test. Rows per PR: slice 1 AC-1 to AC-27, AC-90 and AC-91; slice 2 AC-30 to AC-43; slice 3 AC-50 to
AC-67; slice 4 AC-70 to AC-77.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | FR company; the register lists a "Registration document" `.zip` package filed 40 days ago | search | one file, type `10-K`, source `filings`; note `loaded` with the filing day | holdout |
| AC-2 | as AC-1, the file ends in `.xbri`, content type `application/octet-stream` | search | the stored file ends in `.zip` | holdout |
| AC-3 | "Registration document" 200 days ago, "Annual financial and audit reports" package 10 days ago | search | the second one is loaded | holdout |
| AC-4 | "Registration document" 60 days ago, "Annual financial and audit reports" package 10 days ago | search | the first one is loaded | holdout |
| AC-5 | packages titled "Full-year 2025 results" (5 days ago) and "Rapport financier annuel 2025" (30 days ago), both "Annual financial and audit reports" | search | the second one is loaded; the first is not requested | holdout |
| AC-6 | only a PDF titled "Mise à disposition du document d'enregistrement universel" | search | no file; note `none`: "French register (AMF): no annual report filed in the last 18 months." | holdout |
| AC-7 | only a package filed 600 days ago | search | as AC-6 | holdout |
| AC-8 | the newest package holds no report, the next one does | search | the second one is the only file | holdout |
| AC-9 | the register answers 503 four times | search | the run is `completed`; note `unavailable` "French register (AMF) did not answer (503)."; waits of 5, 10 and 20 s in `calls.jsonl` | holdout |
| AC-10 | two FR companies, the register answers 403 | search | one request to the register; both companies have `unavailable` with (403) | holdout |
| AC-11 | a company of the identity register with an FR ISIN, given in the list by its LEI only | search | the register is asked with that ISIN | holdout |
| AC-12 | a company with a US ISIN, one with an NL ISIN, one without an ISIN | search | no `register` line in `calls.jsonl`, no notes | holdout |
| AC-13 | `ARP_FILING_REGISTERS` empty, FR company | search | as AC-12 | holdout |
| AC-14 | source "Filings + company websites", AC-1 | search | no web search for the annual report of this company | unit |
| AC-15 | three FR companies as in AC-6 | search | three requests to the register and two waits of 1 s | holdout |
| AC-16 | AC-1's package states a period end in the expected year | step 2 | the file's check is `✓ <company>, <year>` | holdout |
| AC-17 | an ESEF filing of a FR company whose period ended 200 days ago | search | the register is not asked | unit |
| AC-18 | the stand-ins of AC-1 for one company and AC-6 for another | in the browser: a new project, both companies, "Official filings", search | the first shows its file as "Official filing"; under the second stands the message of AC-6; both are there after a reload | holdout |
| AC-19 | companies with `loaded`, `none` and `unavailable` notes | step 2 at 1440 px and 390 px, both themes | the notes read well, nothing overlaps, no sideways scroll | evaluator |
| AC-20 | the register answers | `arp discover registers` with `ARP_FILING_REGISTERS=fr` | one line "French register (AMF): ok", exit code 0 | holdout |
| AC-21 | the register answers 503 | the same | "French register (AMF) did not answer (503).", exit code 1 | holdout |
| AC-22 | the only package answers 404 | search | no file; note `listed` with the title, "(404)" and the file's address as `link` | holdout |
| AC-23 | the packages listed hold no report, a PDF titled "Rapport financier annuel 2025" is listed too | search | the PDF is loaded | holdout |
| AC-24 | two FR companies as in AC-6 | search both, then search one of them again (`company_id`) | both still have their note | holdout |
| AC-25 | only a PDF titled "Rapport financier annuel 2025", which answers 404 | search | `listed` with "(404)" and the PDF's address as `link` | holdout |
| AC-26 | four FR companies; the register answers 503 to every request | search | eight requests to the register; all four have `unavailable` with (503) | unit |
| AC-27 | a French report whose period ended on 31 March of the year after the expected one | step 2 | `✓ <company>, <year of the period end>`, the file passes the check | unit |
| AC-30 | BR company, the lists hold its annual statements and a sustainability report, both links give a PDF | search for both types | two files, types `10-K` and `sustainability_report`, source `filings` | holdout |
| AC-31 | as AC-30, the report server answers 403 | search | no file; two notes `listed`, each with title, filing day, "(403)" and `Link_Download` as `link`; one request to the report server | holdout |
| AC-32 | two BR companies, the report server answers 403 | search | both have a `listed` note; one request to the report server | holdout |
| AC-33 | two versions with the same `Data_Referencia` | search | version 2 is loaded | holdout |
| AC-34 | a `Tipo` "Relatório Anual" and annual statements with the same `Data_Referencia` | search | the "Relatório Anual" is loaded | holdout |
| AC-35 | a ticker root that belongs to two companies, and one that is in no list | search | both `not_mapped`: "Brazilian register (CVM): no company found for ISIN <ISIN>." | holdout |
| AC-36 | three BR companies without a report in the lists; `registers.json` unchanged between the searches | search twice | each of the four list files is requested once; three waits of 10 s | holdout |
| AC-37 | this year's files answer 404, last year's hold the company | search | the report of last year's list is found | holdout |
| AC-38 | the report link answers 200 with an HTML page | search | `listed` with "(no report in the file)" | holdout |
| AC-39 | AC-31 | in the browser: step 2 | under the company the message and a link "Open in the register" to `Link_Download`; "+ Add a document" adds a PDF by hand | holdout |
| AC-40 | the lists answer, the report server answers 403 | `arp discover registers` with `ARP_FILING_REGISTERS=br` | "Brazilian register (CVM): ok" and "Brazilian register (CVM), reports: refused (403)", exit code 1 | holdout |
| AC-41 | the real register, from an environment the report server accepts | `arp discover registers` | both lines ok; if refused everywhere, the PR says so and the slice is merged as it is | evaluator |
| AC-42 | a `Tipo` "Relatório Anual" one year older than the annual statements | search | the annual statements are loaded | holdout |
| AC-43 | a company with a `listed` note | step 2 at 1440 px and 390 px, both themes | the note and its link read well, nothing overlaps, no sideways scroll | evaluator |
| AC-50 | no EDINET key, JP company | search | no request to EDINET or OpenFIGI; note "Japanese register (EDINET) needs a key: set ARP_EDINET_API_KEY." | holdout |
| AC-51 | key set; the company's year end is the last month end at least 110 days ago; the report listed on the first weekday from day 86 after it | search | one PDF, type `10-K`; note `loaded` | holdout |
| AC-52 | two JP companies with reports on the same day | search | each day is requested once | holdout |
| AC-53 | AC-51, then a second search with another company of the same year end and the same filing day, `registers.json` unchanged | search | no `documents.json` request in the second search | holdout |
| AC-54 | a JP company without a ticker; OpenFIGI gives `7203` | search | the report of securities code `72030` is loaded; a second search with `registers.json` unchanged does not ask OpenFIGI | holdout |
| AC-55 | OpenFIGI has no match | search | `not_mapped` | holdout |
| AC-56 | EDINET answers 200 with `{"StatusCode": 401}` | search | note "Japanese register (EDINET) refused the key in ARP_EDINET_API_KEY."; no further request to EDINET in the run | holdout |
| AC-57 | the key is `kx-test-0123456789` | search, `arp discover registers`, a failed download | that text is in no log line, `calls.jsonl`, stored link, capture, API answer or command output | holdout |
| AC-58 | the report is withdrawn (`withdrawalStatus` "2", other fields null) | search | not loaded, note `none` | holdout |
| AC-59 | a Saturday and a Sunday in the period | search | no request for these days | holdout |
| AC-60 | the owner's key, one real company | `arp discover registers`, search | "Japanese register (EDINET): ok"; the newest annual report is loaded and read | evaluator |
| AC-61 | year end 31 March, the latest one at least 110 days ago; report as in AC-51, days of a newer period have empty `results`; the project's year is the year before that 31 March | step 2 | `✓ <company>, <year of that 31 March>`, the file passes the check | holdout |
| AC-62 | as AC-61 for a year end on 30 September | step 2 | "Year <n + 1>, expected <n>" | unit |
| AC-63 | a JP company with the ticker `TM`; OpenFIGI gives `7203` | search | the report of `72030` is loaded | holdout |
| AC-64 | OpenFIGI answers 503 four times | search | note "Japanese register (EDINET): OpenFIGI did not answer (503), so the company code is unknown." | holdout |
| AC-65 | one day in the period answers 503 four times, then the file is changed so that it answers | search twice | first `unavailable` with (503), then `loaded` | holdout |
| AC-66 | the PDF answers 404 | search | `listed` with "(404)" | holdout |
| AC-67 | a company with a `needs_key` note | step 2 at 1440 px and 390 px, both themes | the note reads well, no sideways scroll | evaluator |
| AC-70 | no OpenDART key, KR company | search | no request; note "Korean register (OpenDART) needs a key: set ARP_OPENDART_API_KEY." | holdout |
| AC-71 | key set, "사업보고서 (2025.12)" listed | search | one `.xml` file, type `10-K`, year 2025; note `loaded` | holdout |
| AC-72 | the ISIN of a preferred share, whose code is not in the company list | search | the report of the ordinary share's company is loaded | holdout |
| AC-73 | `status` 013; 020; 010; 800 | search | `none`; `limit`; `key_refused`; `unavailable` with (800) | holdout |
| AC-74 | a report in EUC-KR with an unclosed tag, a heading and a table of 2 rows and 3 columns | the document is read | text and all six cells are in the stored text, in Korean letters | unit |
| AC-75 | as AC-57 with `ARP_OPENDART_API_KEY` | the same | the same | holdout |
| AC-76 | the owner's key, one real company | `arp discover registers`, search | "Korean register (OpenDART): ok"; the newest annual report is loaded and read | evaluator |
| AC-77 | the report ZIP holds no `.xml` | search | `listed` with "(no report in the file)" | holdout |
| AC-90 | a US company with a CIK | search | the same files as before this change | unit |
| AC-91 | source "Upload" | step 2 | no notes, no register is asked | holdout |

Must not change: SEC EDGAR and ESEF filings (AC-17, AC-90), uploads (AC-91), and the web search for companies outside the four
countries (AC-12).
