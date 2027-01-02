---
name: doc-coauthoring-report
description: Co-author grounded client reports, proposals, and RFP answers in 3 stages: context & data audit, section-by-section drafting, and cold-reader critic check.
routes: read, code, documents, plan
capabilities: resolve_entities, aggregate_holdings, query_facts, query_stewardship, query_votes, query_voice_ledger, query_stewardship_policy, search_sections
triggers: co-author, kundenreport, client report, proposal, rfp answer, kundenbericht, bericht schreiben
---
Follow the 3-stage co-authoring workflow adapted for ARP v2 grounded reporting (DE & EN):

Stage 1 — Context & Data Coverage:
- Confirm document type, audience (`internal` vs `external`), reporting period, and scope (issuers/portfolio).
- Pull verified ARP data first (`resolve_entities`, `aggregate_holdings`, `query_facts`, `query_votes`, `query_stewardship`, `search_sections`).
- Flag data gaps explicitly (e.g. missing N-PX rationales, uncovered holdings) before drafting.

Stage 2 — Outline & Section-by-Section Drafting:
- For multi-page reports, present a concise section outline (with planned ARP charts and datasets) first so the user can approve or adjust before full prose.
- Draft every section following the universal 3-part Executive Summary principle:
  1. Kernaussage / Bottom line (1-2 sentence headline conclusion with key figure)
  2. Erklärungen & Hausposition / Drivers & house stance
  3. Details, Evidenz & Zahlen / Granular per-company breakdown table or list
- Keep prose crisp: active verbs, digits, zero AI filler (no robust/landscape/leverage/maßgeblich/ganzheitlich), canonical GLOSSARY spelling.
- When `audience=external` (RFP / Client Report): use formal German *Sie* or formal English, enforce Disclosure Guard (no acting-in-concert, MNPI, or sole-causality wording), and mask unvalidated L3+ items.

Stage 3 — Cold-Reader Blind-Test & Red-Team Check:
- Review the finished draft as a cold reader with zero chat context: are all requested companies covered, is every figure sourced, are period/scope and caveats stated, and are zero prohibited disclosure phrases present?
- Surface any remaining open questions or 4-eyes review items explicitly before export to DOCX/PDF/XLSX.
