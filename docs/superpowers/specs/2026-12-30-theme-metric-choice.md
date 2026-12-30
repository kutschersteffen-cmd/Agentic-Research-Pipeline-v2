# Theme Lab: choose the metrics, find who gains and who loses

Status: Draft for discussion, not approved. Nobody builds from it yet: the `spec-critic` skill has not run, and "Decisions for the owner" is open.
Slug: `theme-metric-choice`
Risk: to be set per slice. Slice 2 changes the stored theme definition; no slice plans a new table.
Size: `L`, four slices, one PR each.
Prototype: [`assets/2026-12-30-theme-metric-choice-prototype.html`](assets/2026-12-30-theme-metric-choice-prototype.html), also at
https://claude.ai/artifact/QVipS5UJmKBsHCZySp1DV9 (private to the owner). It is in German; its companies, reports and figures are made up. This spec counts where the two differ.

## Summary

For analysts who build a list of companies for a theme. Today a run says who takes part in a theme. After this change the analyst chooses the
metrics, ARP builds the schema from that choice, the run reads exactly the released schema, and Results says who gains, who loses and why, with a quote
for every value that was read. The theme also describes the businesses it puts under pressure, so companies outside the theme that lose are found too.

## Basis

The owner's words of 2026-12-30: identify all companies that take part in, gain from or may lose from emerging themes, with indicators such as capex and
order backlog; describe the taxonomy and its implications more clearly; choose every relevant metric, build the schema from the choice and search with the schema.

What `main` does (read in the code at `99444a8`, not tried in the running app):

- `build_taxonomy_schema` always writes the same 16 fields per activity: four percentages and 12 evidence fields, among them `backlog`, `capex_amount` and `capacity`.
- A run started in Theme Lab reads none of them from the reports. `_run_request` in `api/routers/theme_builder.py` sets no `field_request_budget`, and `resolver_extract` is
  true only for `arp theme run`. The four percentages are read there or with a budget; the 12 evidence fields in neither case.
- `SchemaStep.tsx` says "A run looks for these values in every filing." That is not so today.
- `company_reading` gives the share of revenue, risks and opportunities, but no verdict on gain or loss.
- The role `negatively_exposed` exists only in the radar and in theme tracking, from single claims.
- A run looks for companies that do the theme's business. A company the theme displaces usually does not, so the run drops it.
- The theme graph gives the first activities: on approval `_approved_activities` (`theme_builder/approval.py`) turns every approved `BusinessActivity` box into an activity of the theme.
- The graph can already say who is displaced: `DISPLACED_BY` links two activities or two products, `SUBSTITUTES_FOR` two products. No run uses either. A displaced activity that is an approved
  box therefore becomes an activity of the theme today, on the same side as the winners.
- `THREATENED_BY`, `REDUCES_NEED_FOR` and `DEPENDS_ON` are defined but not open in the graph's first version (`2026-12-02-theme-knowledge-graph.md`).
- Drivers (`drivers_impact.py`) already carry a direction along the flow edges.

## Where the businesses come from

The approved theme graph is the start (the owner, 2026-12-30: the theme graph supplies the initial activities). The analyst checks and completes it on Activities, as today.

| Business | From the graph | Otherwise |
|---|---|---|
| `activity` | an approved `BusinessActivity` box without a `DISPLACED_BY` link to another activity of the theme | added by the analyst as a box |
| `affected`, `displacement` | an approved `BusinessActivity` box with such a link; the link names the cause | added as a box with that link |
| `affected`, `input_cost` | a hint only: an approved `InputMaterial` box feeds the theme; the graph does not hold its other users | added by the analyst |
| `affected`, `new_competition` | none until `THREATENED_BY` is open | added by the analyst |

A `SUBSTITUTES_FOR` or `DISPLACED_BY` link between two products is a hint to ask for the activity that makes the replaced product. The side is a proposal until the theme is approved.

## The taxonomy and what follows from it

A theme has two sides:

| Side | Means | Example in "Energy infrastructure and electrification" |
|---|---|---|
| `activity` | a business of the theme; who does it takes part | grid equipment, grid operation, storage, low-carbon power, electric heat and drives |
| `affected` | a business outside the theme that the theme puts under pressure | coal and gas power, gas grids and boilers, copper-intensive manufacturers, power retail without a grid |

An affected business names its mechanism (`displacement`, `input_cost` or `new_competition`) and the activity that causes it. Three rules follow:

1. **Taking part is not gaining.** Participation comes from the share of revenue: High from 50 %, Medium from 20 %, else Low, as today. The impact is a second, separate verdict.
2. **A metric can mean the opposite on the other side.** Much capex in grid equipment is expansion; much capex in a gas grid is capital at risk.
3. **A verdict needs hard evidence**: orders, investment, volume, margin or write-downs. Partnerships and announcements alone give "Unclear".

## Proposed decisions (defaults)

1. **The choice belongs to the theme version.** Each metric can be switched on for single businesses. The default is the recommended set of the prototype.
2. **The run reads the released schema and nothing else.** A changed choice has no effect until a new schema version is released; Schema and Companies say so.
3. **The model reads, code computes.** Order cover, book-to-bill and capex lead are computed from read fields. Choosing one adds its inputs to the schema.
4. **Match first, read second.** Only the fields of the businesses a company was matched to are read. The recommended set is 74 fields if a company were read for all nine businesses.
5. **Gain and loss are not netted.** Evidence for both gives "Mixed".
6. **Affected businesses never count as taking part**: not in the rating, the share of revenue or the exported list.
7. **Schemas already released and finished runs stay as they are.**

### Metrics

The 16 fields of today stay available with their ids and texts. New fields that are read:

| Key | Type | Side | Hard evidence when (proposal) |
|---|---|---|---|
| `order_intake` | amount | activity | – |
| `capacity_change` | percentage | activity | gain from +10 % |
| `margin_change` | number, percentage points | both | gain from +1, loss from −1 |
| `volume_change` | percentage | both | gain from +5 %, loss from −5 % |
| `impairment` | amount | affected | loss if above 0 |
| `closures` | text | affected | loss if stated |
| `input_cost` | percentage | affected, `input_cost` only | loss from 15 % |
| `pass_through` | text | affected, `input_cost` only | – (softens the risk, shown beside it) |

Of today's fields, `revenue_pct` and `capex_pct` of an affected business count as loss from 20 %. Computed by code:

| Key | Rule | Hard evidence when (proposal) |
|---|---|---|
| `backlog_cover` | `backlog` / `revenue_amount`, in years | gain from 1.0 |
| `book_to_bill` | `order_intake` / `revenue_amount` | gain from 1.1, loss below 0.9 |
| `capex_lead` | `capex_pct` − `revenue_pct` of the same activity | gain from 10 points |

A computed value needs both inputs, in the same currency and for the same year; else it is "not stated". Only 50 % and 20 % for participation come from ARP. Every other limit here is a
proposal that no test supports yet. An analyst can also add a metric of their own (name, definition, type, search words); it is shown as information and does not count for the verdict.

### Impact

| Verdict | When |
|---|---|
| Gains | hard evidence for gain, none for loss |
| Loses | hard evidence for loss, none for gain |
| Mixed | hard evidence for both |
| Unclear | values were found, none is hard evidence; a person decides |
| No link | none of the chosen fields was found |

## Slices

1. **Choice and schema.** The theme stores the chosen metrics per business; `build_taxonomy_schema` writes only these; the new fields and a step to choose them.
2. **Affected businesses.** Side, mechanism and cause on a business of the theme, proposed from the graph; both sides on Activities; the match finds companies on either side.
3. **Reading.** The run reads the released fields of the matched businesses, checks every quote and stores the values with the company's result.
4. **Impact and Results.** Computed values, the verdict, the filter by verdict, the evidence per company, and the companies found only through an affected business.

Points the builder must solve: the revenue and R&D resolvers and the funnel look up the four percentage fields by id, so a schema without one of them must not break a run. `company_reading` and `link_types`
are refused together with a field budget today, so slice 3 needs its own way to read.

## Non-goals

- A price target, a probability or a weight for a portfolio.
- Reading finished runs again.
- Loading more supply relations. The wide-search spec counts 19 in MSCI World, so losses through input cost rest on what a report states.

## Decisions for the owner

1. Do affected businesses belong to the theme and get approved with it? Proposed: yes, else every run finds other losers.
2. Are the limits above right? Proposed: test them on companies whose outcome is known, with reports up to 2022 against figures up to 2025. A model may know the outcome, so only verdicts with a quote from the old reports count.
3. Which theme is the pilot? Proposed: "Energy infrastructure and electrification", because 48 annual reports were already tested for it.

## Acceptance

First rows, to be completed per slice after the owner's decisions.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | An approved theme with one activity; only `backlog` and `revenue_amount` chosen | the schema is built | it has exactly these two fields | holdout |
| AC-2 | As AC-1, but only `backlog_cover` chosen | the schema is built | it has exactly the fields `backlog` and `revenue_amount` | holdout |
| AC-3 | A released schema; the choice is changed and not released | a run starts | it uses the released version | holdout |
| AC-4 | A theme approved before this change | its schema is read | it is unchanged | holdout |
| AC-5 | Backlog 5,850 and revenue 2,340, same currency and year | the values are computed | `backlog_cover` is 2.5 | unit |
| AC-6 | A backlog without a stated revenue | the values are computed | `backlog_cover` is not stated | unit |
| AC-7 | A company with a revenue share of 88 % in an activity and a margin change of −1.8 points | Results is read | participation High, impact Loses | holdout |
| AC-8 | A company with only a partnership | Results is read | impact Unclear | holdout |
| AC-9 | A company matched only to an affected business | Results is read | it does not take part, and it is not in the exported list of the theme | holdout |
| AC-11 | A graph with the approved activity boxes "Heat pumps" and "Gas boilers", and an approved link "Gas boilers" `DISPLACED_BY` "Heat pumps" | the theme is approved | "Heat pumps" is an `activity`; "Gas boilers" is `affected`, `displacement`, caused by "Heat pumps" | holdout |
| AC-12 | A graph without a `DISPLACED_BY` link | the theme is approved | all approved activity boxes are activities, as today | holdout |
| AC-10 | A value whose quote is not in the report | Results is read | the value is not shown and does not count | holdout |

Must not change: the 16 fields of today and their ids (AC-4), participation by share of revenue, the list a second person approves.
