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

## Adapters (live test 2026-12-20, from the cloud container)

`year` is the fiscal year a report covers (India 2024-25 = 2025). Most registers publish year N in N+1.

| Country | Source | `Issuer.code` | How | Live result |
|---|---|---|---|---|
| HK | `hkex` HKEXnews | stock code | prefix.do -> stockId, title search per category (40100 annual, 40400 ESG) | works: HSBC FY2024 AR (ESG inside, filed under both), CKH AR + sustainability report |
| CN | `cninfo` CNINFO | 6-digit code | annual category + title search ESG / 社会责任 / 可持续发展 | works: Moutai FY2024 AR + ESG report, Chinese and English each. No ESG category exists |
| AU | `asx` ASX | ticker | yearly HTML list on asx.com.au; `resolve_pdf` follows the terms page to the PDF | works: BHP FY2025 AR + 20-F. The JSON feed only returns the last 5 items |
| GB | `nsm` FCA NSM | LEI | POST api.data.fca.org.uk/search?index=nsm-search, LEI as plain string | works: Unilever FY2024 AR (PDF) + ESEF zip + 20-F. Sustainability reports are not filed there: crawler |
| IN | `bse_nse` BSE + NSE | `scrip\|symbol` | BSE AnnualReport_New; NSE annual-reports after a home-page cookie | works: Reliance FY2025 on both |
| TW | `mops` MOPS / TWSE | company id | doc.twse.com.tw t57sb01 | blocked: "for security reasons" page for the cloud IP; retest from the corporate environment |
| SG | `sgx` SGXNet | issuer name | api.sgx.com announcements | blocked: 403 for the cloud IP; retest from the corporate environment |
| CA | `sedar` SEDAR+ | issuer name | Playwright browser | blocked: Radware captcha. We don't solve captchas; needs agreed access with the CSA, else crawler |
| all | `crawler` issuer website | website URL | robots.txt, seed paths, same-site, 1 s delay, max 40 pages | works: Unilever (AR, 20-F, CTAP), Enel (integrated report, ESG docs), Vestas (sustainability statement). Ørsted answers 403 |

Recorded live responses: `backend/tests/fixtures/argus_sources/`. MOPS, SGX and SEDAR+ tests still use assumed payloads.

## Known limits

- Blocked sites (MOPS, SGX, SEDAR+, some issuer sites such as Ørsted) may behave differently from the corporate
  environment's IP. No workaround for bot protection is built in, on purpose.
- The crawler classifies by link text and file name only; it does not open PDFs.
- No rate limiting across issuers yet beyond the crawler's per-request delay.
