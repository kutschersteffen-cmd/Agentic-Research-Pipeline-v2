import { useQuery } from "@tanstack/react-query";
import { alertRows, conditionOf } from "./alerts";
import { alertsQuery, portfoliosQuery, ruleFieldsQuery, rulesQuery } from "./queries";

/** Every rule and alert with the names they are shown under. */
export function useAlerts(enabled = true) {
  const alerts = useQuery({ ...alertsQuery, enabled });
  const rules = useQuery({ ...rulesQuery, enabled });
  const portfolios = useQuery(portfoliosQuery).data ?? [];
  const fields = useQuery({ ...ruleFieldsQuery, enabled }).data ?? [];
  return {
    rules: rules.data ?? [],
    alerts: alerts.data ?? [],
    portfolios,
    rows: alertRows(alerts.data ?? [], rules.data ?? [], portfolios),
    /** What a rule checks, in words. */
    conditionOf: (ruleId: string | null | undefined) => {
      const rule = rules.data?.find((r) => r.rule_id === ruleId);
      return rule && conditionOf(rule, fields);
    },
    loading: alerts.isPending || rules.isPending,
    failed: alerts.isError || rules.isError,
    retry: () => { void alerts.refetch(); void rules.refetch(); },
  };
}
