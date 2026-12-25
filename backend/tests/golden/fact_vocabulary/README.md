# Golden facts of the two fact vocabularies

Hand-checked facts for `arp golden-set facts` (spec `page-reading-fact-vocabulary`, AC-51 to AC-53). Each value was
read on the page of the filing before any model run. A case without a year is a term of a plan, not a yearly figure.

`cement.json`: ten group figures of 2025. The reports are public but not in the repo; put them into
`<documents-dir>/<company_id>/`:

| Folder | Report | sha256 | Pages |
|---|---|---|---|
| `heidelberg_materials/annual_report/` | [Annual and Sustainability Report 2025](https://www.heidelbergmaterials.com/system/files/2026-03/HM_ASR25_en.pdf) | `3dc68306b21b70f10d30a18b844de724cbdf97fce9f36a6ef497b1f1d67ac624` | 117, 119, 120 |
| `holcim/sustainability_report/` | [2025 Sustainability Statement](https://www.holcim.com/sites/holcim/files/docs/27022026-holcim-sustainability-statement-2025.pdf) | `55b975cd13fc361638ed13bf32856a2629e46e88bdfc6ad9208bd8807992a599` | 87, 88 |

`pay.json`: ten facts each from the 2026 proxy statements in `../proxy_governance_facts/documents` (text without pages).

```
arp golden-set facts --schema sch_facts_cement --cases tests/golden/fact_vocabulary/cement.json \
  --documents-dir <documents-dir> --out cement-report.json --min-found 0.9 --min-grounded 0.95 --min-confirmed 0.7
arp golden-set facts --schema sch_facts_pay --cases tests/golden/fact_vocabulary/pay.json \
  --documents-dir tests/golden/proxy_governance_facts/documents --out pay-report.json --min-found 0.9
```

Both call real models and cost money.

The green bond vocabulary (`sch_facts_green_bonds`) has no case file here: its checked values come from reports that
must not sit in a public repo. A project keeps its checked values in the database instead
(`PUT /api/argus/projects/{id}/checked-values`), and its Calibration page measures every run against them.
