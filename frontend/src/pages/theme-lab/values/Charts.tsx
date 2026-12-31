import { paletteStyle } from "../../../components/charts/palettes";
import type { Figure } from "../../../components/charts/widget/figure";
import { WidgetChart } from "../../../components/charts/widget/WidgetChart";
import { COLUMNS, numberText } from "./kinds";
import type { ClassifiedCompany } from "./valuesApi";

const pct = (v: number) => `${numberText(v)} %`;

/** Two bars per company: the share of its revenue and the share of its CapEx that belong to the theme; the twelve highest of either. */
export function RevenueAgainstInvestment({ companies }: { companies: ClassifiedCompany[] }) {
  const stated = companies.filter((c) => c.revenue_share !== null || c.capex_share !== null)
    .sort((a, b) => Math.max(b.revenue_share ?? 0, b.capex_share ?? 0) - Math.max(a.revenue_share ?? 0, a.capex_share ?? 0)).slice(0, 12);
  if (stated.length === 0) return <p className="muted">No company of this list states a share of revenue or CapEx for this business.</p>;
  const figure: Figure = {
    title: "Share of revenue and of CapEx that belong to the theme", format: pct, ordered: true, compared: true, limit: 12,
    series: [{ name: "Revenue share", color: 0 }, { name: "CapEx share", color: 3 }],
    rows: stated.map((c) => ({ key: c.company_id, label: c.name, values: [c.revenue_share ?? null, c.capex_share ?? null] })),
  };
  return <div style={paletteStyle("App")}><WidgetChart type="bar" figure={figure} /></div>;
}

/** One bar for each value: for how many companies of the list the report states it. */
export function StatedBars({ stated, total }: { stated: Record<string, number>; total: number }) {
  const figure: Figure = {
    title: "How many companies state each value", format: (v) => `${v} of ${total}`, ordered: true, max: Math.max(total, 1),
    series: [{ name: "Companies", color: 0 }],
    rows: COLUMNS.map((c) => ({ key: c.id, label: c.name, values: [stated[c.id] ?? 0] })),
  };
  return <div style={paletteStyle("App")}><WidgetChart type="bar" figure={figure} /></div>;
}
