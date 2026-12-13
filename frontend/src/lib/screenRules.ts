/** Screen rules of Design Studio (spec design-studio-redesign, slice 5): types, API calls and the text of a condition. */
import { useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../api/typedClient";
import type { AlertRule, S, Served } from "../types";
import { comparatorSymbol } from "./monitoringLabels";

export type ScreenRule = Served<S["ScreenRule"]>;
type NewScreenRule = Pick<ScreenRule, "name" | "metric_id" | "comparator" | "threshold">;

export const SCREEN_COMPARATORS = (["gt", "gte", "lt", "lte"] as const).map((c): [ScreenRule["comparator"], string] => [c, comparatorSymbol(c)]);

const path = (rule: ScreenRule) => ({ params: { path: { rule_id: rule.rule_id } } });

export const screenRulesApi = {
  list: async () => (unwrap(await typedApi.GET("/api/design-studio/screen-rules")) as Served<S["ScreenRuleList"]>).rules,
  create: async (body: NewScreenRule) => unwrap(await typedApi.POST("/api/design-studio/screen-rules", { body })) as ScreenRule,
  ratify: async (rule: ScreenRule) => unwrap(await typedApi.POST("/api/design-studio/screen-rules/{rule_id}/ratify", path(rule))) as ScreenRule,
  remove: async (rule: ScreenRule) => { unwrap(await typedApi.DELETE("/api/design-studio/screen-rules/{rule_id}", path(rule))); },
};

/** The catalog metrics a screen rule can test, by name. */
export function useCatalogMetrics() {
  const metrics = useQuery({ queryKey: ["semantic-metrics"], queryFn: async () => unwrap(await typedApi.GET("/api/semantic/metrics")) });
  const live = (metrics.data ?? []).filter((m) => !m.retired).map((m) => ({ id: m.field_id, name: m.name }));
  return { metrics: live.sort((a, b) => a.name.localeCompare(b.name)), names: Object.fromEntries(live.map((m) => [m.id, m.name])) };
}

/** `Market value > 40000000`: a threshold reads as a plain number (no trailing `.0`). */
export const screenCondition = (rule: ScreenRule, names: Record<string, string>): string =>
  `${names[rule.metric_id] ?? rule.metric_id} ${comparatorSymbol(rule.comparator)} ${rule.threshold}`;

export const alertCondition = (rule: AlertRule): string => `${rule.field_id ?? rule.rule_type} ${comparatorSymbol(rule.comparator)} ${rule.threshold_value}`;
