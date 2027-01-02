---
name: presentation-making
description: Craft executive storylines and client presentations using Pyramid Principle, action headlines (verb + number), and ARP's 10 typed house Visuals.
routes: read, code, plan
capabilities: resolve_entities, aggregate_holdings, query_facts, query_stewardship, query_votes, query_themes, report_render
triggers: presentation, präsentation, slide deck, foliensatz, kundenpräsentation, storyline, pitch deck
---
Build crisp, board-ready presentations anchored in verified ARP data and house design tokens (`reporting/style/tokens.json`):

1. Storyline First (Pyramid Principle / SCQA):
- Start with the executive answer (Situation → Complication → Answer) in Slide 1-2 before supporting evidence.
- Present the slide-by-slide outline (title + planned visual + data source) for user review before rendering via `report_render` or Present mode.

2. One Takeaway per Slide (Action Headlines):
- Every slide title MUST be a conclusion with a verb and a concrete number (e.g. "Meta and Alphabet drove 92% of governance votes against management"), never a topic label ("Voting Overview").
- Keep each slide under 85 words. Cut generic transitions, filler adjectives, and repeated prose beside charts.

3. Map Every Slide to ARP's 10 Typed Visuals & Themes:
- Assign each slide one concrete house visual (`kpi_row`, `chart`, `comparison_table`, `two_column`, `points`, `flow`, `next_steps`, `timeline`, `callout`, `quote`) and compatible ARP dashboard chart (`ranking`, `bar`, `line`, `diverging`, `donut`, `treemap`, `waterfall`).
- Respect target profile & theme (`executive` ≤ 8 slides, `client_pitch` ≤ 8-10 slides external-safe, `committee` ≤ 10 slides; themes: ARP House, Committee Print, or Client Pitch).
- Every figure must trace to an ARP read; mark missing data explicitly as `Not in ARP data`.
