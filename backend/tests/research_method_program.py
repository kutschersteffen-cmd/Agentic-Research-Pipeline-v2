"""What a careful checker writes from `drafts.METHOD`: it shares no code with `arp.core.valuation`. Expects CASES, sets RESULT."""

PROGRAM = '''
def at(values, i):
    return values[min(i, len(values) - 1)]

def value(v, effects):
    f, n = v["figures"], v["years"]
    wacc0 = v["wacc_pct"]
    if wacc0 is None:
        c = v["capital_cost"]
        e = c["risk_free_rate_pct"] + c["beta"] * c["equity_risk_premium_pct"]
        d = (c["risk_free_rate_pct"] + c["credit_spread_pct"]) * (1 - f["tax_rate_pct"] / 100)
        wacc0 = e + c["debt_share_pct"] / 100 * (d - e)
    g, wc_before, factor, total = 1.0, f["working_capital"], 1.0, 0.0
    for t in range(1, n + 2):
        g *= 1 + (v["terminal_growth_pct"] if t > n else at(v["revenue_growth_pct"], t - 1)) / 100
        on = [e for e in effects if e["start_year"] <= t and (e["end_year"] is None or t <= e["end_year"])]
        def factor_of(line):
            x = 1.0
            for e in on:
                if e["line"] == line:
                    x *= 1 + e["change"] / 100
            return x
        def extra(e, planned):
            return e["change"] if e["unit"] == "amount" else planned * e["change"] / 100
        volume, costs, passed = factor_of("volume"), 0.0, 0.0
        for line in ("material_cost", "energy_cost", "other_cost"):
            m = f["other_cost_variable_pct"] / 100 if line == "other_cost" else 1
            planned = (f[line] or 0) * (1 + m * (volume - 1)) * g
            costs += planned
            for e in on:
                if e["line"] == line:
                    x = extra(e, planned)
                    costs += x
                    passed += x * at(e["pass_through_pct"], t - e["start_year"]) / 100
        revenue = f["revenue"] * g * volume * factor_of("price") + passed
        capex_extra = sum(extra(e, f["capex"] * g) for e in on if e["line"] == "capex")
        wc = f["working_capital"] / f["revenue"] * revenue * factor_of("working_capital")
        depreciation = f["depreciation"] * g
        income = revenue - costs - depreciation
        tax = max(income, 0) * (f["tax_rate_pct"] + sum(e["change"] for e in on if e["line"] == "tax_rate")) / 100
        wacc = wacc0 + sum(e["change"] for e in on if e["line"] == "wacc")
        if t <= n:
            factor /= 1 + wacc / 100
            total += (income - tax + depreciation - f["capex"] * g - capex_extra - (wc - wc_before)) * factor
            wc_before = wc
        else:
            after_tax = income - tax
            back = max(after_tax, 0) * v["terminal_growth_pct"] / (v["terminal_return_on_new_capital_pct"] or wacc) + capex_extra
            total += (after_tax - back) / ((wacc - v["terminal_growth_pct"]) / 100) * factor
    return total

RESULT = []
for case in CASES:
    before = value(case["valuation"], [])
    RESULT.append({"company": case["company"], "enterprise_value": before, "value_change": value(case["valuation"], case["valuation"]["effects"]) - before})
'''
