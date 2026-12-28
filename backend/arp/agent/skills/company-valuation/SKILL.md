---
name: company-valuation
description: Value a company from its cash flows with a stated cost of capital.
routes: read, code, documents
capabilities: resolve_entities, search_metrics, query_facts, search_sections, valuation_figures, value_company
triggers: company valuation, discounted cash flow, DCF, enterprise value, WACC, cost of capital, Unternehmensbewertung, Unternehmenswert, Kapitalkosten
---
Value the company with `value_company`. Never compute a cash flow, wacc or value with your own formula.

Order of work:
1. Figures. Take them from `valuation_figures` for one fiscal year. `value_company` needs revenue, other_cost, depreciation, capex, working_capital and tax_rate_pct. Name each entry of `missing` with its reason and stop when one of these is among them; do not fill it with a typical value. The person may give an assumption. Repeat every entry of `notes`.
2. Clean them. Take one-off gains and losses out of operating income. Leases count once: under US GAAP the rent of operating leases is an operating cost, so only finance leases go into net_debt.
3. other_cost = revenue - operating income - depreciation - material_cost - energy_cost. Check that operating income comes out as reported.
4. Growth. State where the rate comes from: past years, market size, investment. Growth above the industry for ever is not a forecast.
5. Cost of capital. Use `capital_cost`. ARP holds no share prices or market values: take beta and debt share from the person, or name them as assumptions. A levered beta already holds the debt. Rates and cash flows are both nominal, in the same currency.
6. After the forecast. terminal_growth_pct stays at or below the risk-free rate. Leave terminal_return_on_new_capital_pct out unless there is evidence for a lasting advantage: growth then costs what it earns.

Judge the result:
- Growth creates value only when the return on new capital is above the wacc. Higher earnings per share after a buyback or a merger is not higher value.
- Report terminal_share_pct. Above 75 the result rests on years nobody has forecast.
- Repeat every entry in `warnings`.

Do not value banks or insurers this way: for them debt is raw material, not financing. Say so and stop.

The answer names: value, wacc, growth, terminal share, the assumptions with their source, and what would change the result most. It is a calculation under assumptions, never a price target or a recommendation. Do not compare it with a share price or market value; if asked, say that ARP does not do that.
