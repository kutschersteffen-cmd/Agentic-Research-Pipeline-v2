---
name: cash-flow-effects
description: Turn a shock, a rule or an ESG fact into a change on one cash flow line, and that into a change of company value.
routes: read, code, documents
capabilities: resolve_entities, search_metrics, query_facts, search_sections, ontology_context, traverse_relations, valuation_figures, value_company
triggers: effect on cash flow, effect on cash flows, impact on company value, pass-through, cost pass-through, Auswirkung auf den Cashflow, Wirkung auf den Cashflow, Kostenweitergabe
---
Put every effect on one line first. Only then calculate, with `value_company` and its `effects`. Take the `figures` from `valuation_figures` and name what it lists as `missing`.
Filings do not state material_cost or energy_cost. For an effect on one of them ask the person for that cost, or take it from the annual report with its page, and take it off other_cost.

| What happens | Line | Check next |
|---|---|---|
| Raw material price | material_cost | pass_through_pct, hedges, price clauses, volume |
| Energy or carbon price | energy_cost, or other_cost as amount | free allowances, pass_through_pct |
| Demand, subsidy, tariff on customers | volume | spare capacity, capex |
| Competition, new technology | price | length of the advantage |
| New rule, plant conversion | capex | is it needed anyway, does it lower costs |
| Water, safety, control failure | other_cost as amount: chance per year x loss | how often, how large |
| Tax change | tax_rate | since when |
| Financing, green bond | wacc | same issuer's normal bond |

For each effect write down: line, size with change_range, start_year, end_year, basis.

Rules:
1. Price and volume differ. A price change moves revenue alone, a volume change moves revenue and variable cost.
2. A risk goes into the cash flows or into the wacc, never both. Use the same `cause` text for the same risk so ARP can refuse it.
3. A temporary effect has an end_year and stays out of the terminal value. Only a lasting one leaves end_year out.
4. basis is `evidence` only with a study or filing in `source` that measured this effect. Theory, a rating or your own judgement is `assumption`.
5. A study from another country, industry or period is an assumption for this company. Say what differs.
6. An ESG score is never an input. Use the reported fact behind it. Without a link to a line, show the fact and give no amount.
7. Report revenue, operating income and free cash flow per year before the value, then value_change with its range. A fall in revenue is not a fall in value of the same size.
8. joint_change shows what the effects do only together. Do not add up single effects without it.

Then test the weakest assumption: run it at both ends of its range and say whether the conclusion turns.
