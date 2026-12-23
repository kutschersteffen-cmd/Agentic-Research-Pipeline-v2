// The answer to a question about a portfolio: one sentence and one table, built from the figures the server computed.
import { dimensionLabel } from "../../../lib/askPortfolio";
import type { DataPointSchema, S, Served } from "../../../types";
import { ALL } from "./AnalyticsHead";
import type { NamedPortfolio } from "./alerts";
import type { Column } from "./FigureTable";
import { formatCount, formatShare, formatSmallShare, formatVolume } from "./format";
import { lower } from "./widgets";

type Spec = Pick<Served<S["AnalyticSpec"]>, "portfolio_filter" | "security_filter" | "data_point_field_id">;
type Result = S["AggregationResult"];
type Row = S["AggregationRow"] & { key: string; label: string };

/** Small amounts to the euro, large ones in millions. */
const amount = (eur: number) => (eur < 1_000_000 ? `EUR ${formatCount(eur)}` : formatVolume(eur));

export function answerOf(spec: Spec, result: Result, asked: S["PortfolioPositions"], portfolios: NamedPortfolio[], fields: DataPointSchema["fields"]) {
  const ids = spec.portfolio_filter;
  const every = ids.length === 0;
  const portfolioOf = (id: string) => portfolios.find((p) => p.portfolio_id === id)?.name ?? id;
  const who = every ? "All portfolios" : ids.map(portfolioOf).join(" and ");
  const [hold, have] = every || ids.length > 1 ? ["hold", "have"] : ["holds", "has"];
  const companyOf = (id: string) => asked.positions.find((p) => p.company_id === id)?.name ?? id;
  const labelOf = result.group_by === "portfolio_id" ? portfolioOf : result.group_by === "company_id" ? companyOf : (value: string) => value;
  const filters = Object.entries(spec.security_filter).map(([kind, value]) => (kind === "company_id" ? companyOf(value) : value));
  const where = filters.length ? ` in ${filters.join(", ")}` : "";
  const name = dimensionLabel(result.group_by);
  const size = (row: Row) => row.weighted_avg_value ?? row.market_value_eur ?? row.holding_count ?? 0;
  const rows = result.rows.map((row): Row => ({ ...row, key: row.group_value, label: labelOf(row.group_value) })).sort((a, b) => size(b) - size(a));
  const lines: Column<Row> = { label: "Positions", figure: true, text: (r) => formatCount(r.holding_count) };

  if (result.metric === "count") {
    const count = rows.reduce((sum, row) => sum + (row.holding_count ?? 0), 0);
    return { sentence: `${who} ${have} ${formatCount(count)} positions${where}. One company can have several.`, name, rows, columns: [lines] };
  }
  if (result.metric === "weighted_avg_datapoint") {
    const field = fields.find((f) => f.field_id === spec.data_point_field_id);
    const left = result.unresolved_market_value_eur ?? 0;
    return {
      sentence: `Average ${field?.name ?? dimensionLabel(spec.data_point_field_id ?? "")} by ${lower(name)}, weighted by market value: ${[who, ...filters].join(", ")}.${left ? ` Holdings of ${amount(left)} have no value and are left out.` : ""}`,
      name,
      rows,
      columns: [
        { label: field?.unit ? `Average (${field.unit})` : "Average", figure: true, text: (r) => r.weighted_avg_value?.toLocaleString("en-US", { maximumFractionDigits: r.weighted_avg_value < 1000 ? 2 : 0 }) ?? "–" },
        { label: "With a value", figure: true, text: (r) => formatShare(r.coverage_pct) },
      ] satisfies Column<Row>[],
    };
  }
  // The weight is known for the portfolio that is open, not for another one that the question names.
  const isAsked = asked.portfolio_id === ALL ? every : ids.length === 1 && ids[0] === asked.portfolio_id;
  const whole = isAsked ? asked.positions.reduce((sum, p) => sum + p.market_value_eur, 0) : 0;
  const total = result.total_market_value_eur;
  const share = whole && where ? `, ${formatShare(total / whole)} of ${every ? "their volume" : "the portfolio"}` : "";
  const companies = name === "Company" && rows.length > 1 ? `, in ${formatCount(rows.length)} companies` : "";
  const weight: Column<Row> = { label: "Weight", figure: true, text: (r) => formatSmallShare((r.market_value_eur ?? 0) / whole) };
  return {
    sentence: total ? `${who} ${hold} ${amount(total)}${where}${share}${companies}.` : `${who} ${hold} nothing${where}.`,
    name,
    rows,
    columns: [{ label: "Market value (EUR)", figure: true, text: (r: Row) => formatCount(r.market_value_eur) }, ...(whole ? [weight] : [])],
  };
}
