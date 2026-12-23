// What the monitoring tables show instead of stored ids, comparators and fractions. Stored values are not changed.

interface RuleLike {
  rule_id: string;
  name: string;
  rule_type: string;
  field_id?: string | null;
  comparator: string;
  threshold_value: number;
}

interface FieldLike { field_id: string; name: string; unit?: string | null }

const COMPARATOR_SYMBOLS: Record<string, string> = { gt: ">", gte: "≥", lt: "<", lte: "≤" };
export const comparatorSymbol = (comparator: string): string => COMPARATOR_SYMBOLS[comparator] ?? comparator;

/** A stored fraction as a percent: at most 2 decimals, trailing zeros dropped (0.05 -> "5%", 0.0712 -> "7.12%"). */
export const percentText = (fraction: number): string => `${Number((fraction * 100).toFixed(2))}%`;

// The rule form shows a concentration threshold in percent and stores a fraction; toPrecision drops float noise (0.07 * 100).
export const fractionToPercent = (fraction: number): number => Number((fraction * 100).toPrecision(12));
export const percentToFraction = (percent: number): number => Number((percent / 100).toPrecision(12));

export function ruleCondition(rule: RuleLike, fields: FieldLike[]): string {
  const comparator = comparatorSymbol(rule.comparator);
  if (rule.rule_type === "concentration_threshold") return `Weight of one company ${comparator} ${percentText(rule.threshold_value)}`;
  const field = fields.find((f) => f.field_id === rule.field_id);
  return [field?.name ?? rule.field_id ?? "", comparator, rule.threshold_value, field?.unit ?? ""].filter((part) => part !== "").join(" ");
}

export function alertRuleName(alert: { rule_id?: string | null }, rules: RuleLike[]): string {
  if (!alert.rule_id) return "—";
  return rules.find((r) => r.rule_id === alert.rule_id)?.name ?? "Deleted rule";
}

export function breachTypeLabel(type: string, category: string): string {
  if (type === "unknown") return category === "news_controversy" ? "—" : "No earlier breach to compare";
  return { holdings_caused: "Holdings-caused", data_caused: "Data-caused", mixed: "Mixed" }[type] ?? type;
}
