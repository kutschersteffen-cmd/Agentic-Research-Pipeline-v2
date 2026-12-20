# Document sources prototype (registers without API + issuer-website crawler)

Prototype for the plan "Wie Argus an die Dokumente kommt" (https://claude.ai/artifact/6NB15LbsqRBoSXwkXUuWBL).
Legal confirmed on 2026-12-20 that automated retrieval from these registers is allowed.
Feature branch only; not wired into runs, no DB, no scheduler.

Code: `backend/arp/domains/argus/sources/`. Tests: `backend/tests/test_argus_sources.py` (offline).

## Try one source

```bash
cd backend
python -m arp.domains.argus.sources.probe hkex 00005 2024 "HSBC Holdings"
python -m arp.domains.argus.sources.probe crawler - 2024 "Issuer" https://www.example.com
```

`find_documents(issuer, year)` in `registry.py` asks the register for the issuer's country first, then the
crawler for kinds the register did not return (green bond frameworks, SPOs, allocation/impact reports).

## Adapters

| Country | Source | `Issuer.code` | How | Status |
|---|---|---|---|---|
| CA | `sedar` SEDAR+ | issuer name | Playwright browser, reads result table | selectors guessed, not live-checked |
| GB | `nsm` FCA NSM | LEI | POST search API (Elastic query) | not live-checked; API 403 from cloud container |
| HK | `hkex` HKEXnews | stock code (5 digits) | prefix.do -> stockId, titleSearchServlet per category | not live-checked; site reachable |
| CN | `cninfo` CNINFO | 6-digit code | topSearch -> orgId, hisAnnouncement per category | not live-checked; site reachable |
| AU | `asx` ASX | ticker | markitdigital announcements feed | not live-checked; feed reachable |
| IN | `bse_nse` BSE + NSE | `scrip\|symbol` | BSE AnnualReport_New, NSE annual-reports (cookie first) | not live-checked; both 403 from cloud container |
| TW | `mops` MOPS / TWSE | company id | doc.twse.com.tw t57sb01, ROC year | not live-checked; F04 = English assumed |
| SG | `sgx` SGXNet | issuer name | api.sgx.com announcements, cat ANNC13 | not live-checked; API 403 from cloud container |
| all | `crawler` issuer website | website URL | robots.txt, seed paths, same-site, 1 s delay, max 40 pages, PDF links classified by title | tested offline only |

"Not live-checked" means the request shapes and response formats come from public documentation and
observed site behaviour, not from a recorded live response. Sample payloads in the tests are assumptions.
The first live run per register should record a real response as a test fixture and fix the parser.

## Known limits

- 403s from the cloud container are likely IP/bot rules; from the corporate environment results may differ.
- The crawler only classifies by link text and file name; it does not open PDFs.
- No rate limiting across issuers yet beyond the crawler's per-request delay.
