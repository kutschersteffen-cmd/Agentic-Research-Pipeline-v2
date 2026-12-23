// Alert rules and the alerts they raise (spec portfolios-workspace, "Alerts & Rules"): plain functions over the stored documents.
import type { Alert, AlertRule, AlertStatus } from "../../../types";
import { alertRuleName, comparatorSymbol, fractionToPercent, percentToFraction, ruleCondition } from "../../../lib/monitoringLabels";
import { splitSeries, type Figure } from "../../../components/charts/widget/figure";
import { ALL } from "./AnalyticsHead";
import type { Position } from "./figures";
import { formatCount, formatIntensity, formatScore, formatShare } from "./format";

export type NamedPortfolio = { portfolio_id: string; name: string };
type Shape = Pick<AlertRule, "rule_type" | "comparator"> & { field_id: string | null };
type RuleKind = {
  id: string;
  /** Ends the sentence `Raise an alert when …`. */
  when: string;
  /** The same in the table of rules, before the threshold. */
  figure: string;
  unit?: string;
  shape: Shape;
  format: (value: number) => string;
};

/** The rules the form offers. Rules of any other shape stay valid; only their threshold, name and scope can be changed. */
export const RULE_KINDS: RuleKind[] = [
  { id: "weight", when: "the weight of one company over the chosen portfolios is above (%)", figure: "Weight of one company", unit: "%", shape: { rule_type: "concentration_threshold", field_id: null, comparator: "gt" }, format: formatShare },
  { id: "emissions", when: "financed emissions of the portfolio are above (tCO2e)", figure: "Financed emissions of the portfolio", unit: "tCO2e", shape: { rule_type: "portfolio_aggregate_threshold", field_id: "financed_emissions_tco2e", comparator: "gt" }, format: formatCount },
  { id: "waci", when: "WACI of the portfolio is above (tCO2e/EUR m)", figure: "WACI of the portfolio", unit: "tCO2e/EUR m", shape: { rule_type: "portfolio_aggregate_threshold", field_id: "climate_carbon_intensity", comparator: "gt" }, format: formatIntensity },
  { id: "controversy", when: "the controversy level of a company is at least", figure: "Controversy level of a company", shape: { rule_type: "field_threshold", field_id: "controversy_level", comparator: "gte" }, format: formatCount },
  { id: "esg", when: "the ESG score of a company is below", figure: "ESG score of a company", shape: { rule_type: "field_threshold", field_id: "esg_score", comparator: "lt" }, format: formatScore },
];
const sameFigure = (rule: Pick<AlertRule, "rule_type" | "field_id">, { shape }: RuleKind) =>
  rule.rule_type === shape.rule_type && (shape.field_id === null || rule.field_id === shape.field_id);
export const kindOf = (rule: AlertRule) => RULE_KINDS.find((kind) => sameFigure(rule, kind) && kind.shape.comparator === rule.comparator);

/** A weight is typed in percent and stored as a share. */
const inPercent = (ruleType: string) => ruleType === "concentration_threshold";
export const typedThreshold = (rule: AlertRule) => (inPercent(rule.rule_type) ? fractionToPercent(rule.threshold_value) : rule.threshold_value);
export const storedThreshold = (ruleType: string, typed: number) => (inPercent(ruleType) ? percentToFraction(typed) : typed);
/** The rule looks at each company, whichever portfolio holds it. */
export const isPerCompany = (ruleType: string) => ruleType === "field_threshold";

const plain = (value: number) => value.toLocaleString("en-US", { maximumFractionDigits: Math.abs(value) < 100_000 ? 4 : 0 });

export function conditionOf(rule: AlertRule, fields: { field_id: string; name: string; unit?: string | null }[]): string {
  const kind = RULE_KINDS.find((k) => sameFigure(rule, k));
  if (!kind) return ruleCondition(rule, fields);
  const unit = kind.unit === "%" ? "%" : kind.unit ? ` ${kind.unit}` : "";
  return `${kind.figure} ${comparatorSymbol(rule.comparator)} ${plain(typedThreshold(rule))}${unit}`;
}

export const EVERY_PORTFOLIO = "All portfolios";
const namesOf = (ids: string[], portfolios: NamedPortfolio[]) => ids.map((id) => portfolios.find((p) => p.portfolio_id === id)?.name ?? id).join(", ");
export const portfoliosOf = (rule: AlertRule | undefined, portfolios: NamedPortfolio[]) => (rule?.portfolio_ids.length ? namesOf(rule.portfolio_ids, portfolios) : EVERY_PORTFOLIO);
/** What a rule checks. A rule made elsewhere can be limited to companies. */
export const scopeOf = (rule: AlertRule, portfolios: NamedPortfolio[]) =>
  [...(rule.portfolio_ids.length || !rule.company_ids.length ? [portfoliosOf(rule, portfolios)] : []), ...rule.company_ids].join(", ");

export const STATUSES: { id: AlertStatus; label: string }[] = [
  { id: "open", label: "Open" },
  { id: "acknowledged", label: "Acknowledged" },
  { id: "escalated", label: "Escalated" },
  { id: "resolved", label: "Resolved" },
  { id: "false_positive", label: "False positive" },
];
const LIVE: AlertStatus[] = ["open", "acknowledged", "escalated"];
export const liveAlerts = (alerts: Alert[], ruleId: string) => alerts.filter((a) => a.rule_id === ruleId && LIVE.includes(a.status)).length;

/** An alert as the tables, the charts and the panel show it; `label` is the company or the portfolio it is about. */
export type AlertRow = { key: string; label: string; portfolio: string; rule: string; status: string; observed: string; threshold: string; note: string | null; alert: Alert };

/** The newest alert first. */
export function alertRows(alerts: Alert[], rules: AlertRule[], portfolios: NamedPortfolio[]): AlertRow[] {
  return [...alerts].sort((a, b) => b.triggered_at.localeCompare(a.triggered_at)).map((alert) => {
    const rule = rules.find((r) => r.rule_id === alert.rule_id);
    const portfolio = alert.portfolio_id ? namesOf([alert.portfolio_id], portfolios) : portfoliosOf(rule, portfolios);
    return {
      key: alert.alert_id,
      label: alert.portfolio_id ? portfolio : alert.company_name ?? alert.company_id ?? alert.scope_id,
      portfolio,
      rule: alert.rule_id ? alertRuleName(alert, rules) : "News controversy",
      status: STATUSES.find((s) => s.id === alert.status)!.label,
      ...figuresOf(alert, rule),
      note: noteOf(alert),
      alert,
    };
  });
}

function figuresOf(alert: Alert, rule: AlertRule | undefined): Pick<AlertRow, "observed" | "threshold"> {
  // of a deleted rule only the alert is left: a company's weight is the one figure that its holdings cause
  const isWeight = rule ? inPercent(rule.rule_type) : !!alert.company_id && alert.breach_type === "holdings_caused";
  const format = isWeight ? formatShare : (rule && RULE_KINDS.find((kind) => sameFigure(rule, kind))?.format) ?? plain;
  return {
    observed: alert.observed_value == null ? "–" : format(alert.observed_value),
    threshold: alert.threshold_value == null ? "–" : isWeight ? `${plain(fractionToPercent(alert.threshold_value))}%` : plain(alert.threshold_value),
  };
}

/** What the server says about an alert and the other fields do not: a news event, a simulated value, a figure that is withheld. */
function noteOf({ rule_id, observed_value, rationale }: Alert): string | null {
  if (!rule_id || observed_value == null) return rationale || null;
  const simulated = rationale.indexOf("Simulated: ");
  return simulated < 0 ? null : rationale.slice(simulated);
}

/** The alerts that concern a portfolio: they name it, or it holds the company and is in the scope of the rule. */
export function alertsOfPortfolio(rows: AlertRow[], rules: AlertRule[], portfolioId: string, positions: Position[]): AlertRow[] {
  const held = new Set(positions.flatMap((p) => p.universe_keys ?? []));
  const covers = (scope: string[]) => !scope.length || portfolioId === ALL || scope.includes(portfolioId);
  return rows.filter(({ alert }) => (alert.portfolio_id
    ? covers([alert.portfolio_id])
    : held.has(alert.company_id ?? "") && covers(rules.find((r) => r.rule_id === alert.rule_id)?.portfolio_ids ?? [])));
}

export const ALERT_GROUPS = [{ id: "portfolio", label: "Portfolio" }, { id: "rule", label: "Rule" }, { id: "status", label: "Status" }] as const;
export type AlertGroup = (typeof ALERT_GROUPS)[number]["id"];

const countBy = (rows: AlertRow[], group: AlertGroup) => {
  const counts: Record<string, number> = {};
  for (const row of rows) counts[row[group]] = (counts[row[group]] ?? 0) + 1;
  return counts;
};

/** The number of alerts by one grouping, the largest first; `split` divides it by a second one. */
export function alertFigure(rows: AlertRow[], group: AlertGroup, split: AlertGroup | null): Figure {
  const counts = Object.entries(countBy(rows, group)).sort((a, b) => b[1] - a[1]);
  const parts = split && splitSeries(counts.map(([label]) => countBy(rows.filter((row) => row[group] === label), split)));
  return {
    title: `Alerts by ${group}${split ? ` and ${split}` : ""}`,
    rows: counts.map(([label, count], i) => ({ key: label, label, values: parts ? parts.values[i] : [count] })),
    series: parts ? parts.names.map((name, i) => ({ name, color: i })) : [{ name: "Alerts", color: 0 }],
    format: formatCount,
    additive: true,
  };
}
