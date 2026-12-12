import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { ScreenHead } from "../../../components/ScreenHead";
import { alertCondition, screenCondition, screenRulesApi, useCatalogMetrics, type ScreenRule } from "../../../lib/screenRules";
import { useMe } from "../../../lib/reviewer";
import type { AlertRule } from "../../../types";
import { NewScreenRule } from "./NewScreenRule";
import { RulePanel, type Row } from "./RulePanel";
import "../../../styles/rules.css";

type Kind = "all" | "alert" | "screen";
const KINDS: [Kind, string][] = [["all", "All"], ["alert", "Alerts"], ["screen", "Screens"]];

/** `#/transition/rules`: the monthly alert rules and the screen rules that filter companies in Portfolio analytics. */
export function Rules() {
  const me = useMe();
  const qc = useQueryClient();
  const { names } = useCatalogMetrics();
  const [kind, setKind] = useState<Kind>("all");
  const [openId, setOpenId] = useState<string | null>(null);
  const alerts = useQuery({ queryKey: ["monitoring-rules"], queryFn: api.listMonitoringRules });
  const screens = useQuery({ queryKey: ["screen-rules"], queryFn: screenRulesApi.list });
  const refresh = () => qc.invalidateQueries({ queryKey: ["screen-rules"] });

  const rows: Row[] = [
    ...(alerts.data ?? []).map((rule: AlertRule) => ({ id: rule.rule_id, kind: "alert" as const, rule, name: rule.name, condition: alertCondition(rule), state: rule.enabled ? "Enabled" : "Off" })),
    ...(screens.data ?? []).map((rule: ScreenRule) => ({ id: rule.rule_id, kind: "screen" as const, rule, name: rule.name, condition: screenCondition(rule, names), state: rule.status === "draft" ? "Draft" : "Ratified" })),
  ];
  const count = (k: Kind) => (k === "all" ? rows.length : rows.filter((r) => r.kind === k).length);
  const shown = kind === "all" ? rows : rows.filter((r) => r.kind === kind);
  const open = rows.find((r) => r.id === openId) ?? null;
  const canWrite = me?.role === "analyst" || me?.role === "approver";

  return (
    <div className="page ti-page scr-page rules-page">
      <ScreenHead
        crumbs={[["Rules"]]}
        title="Rules"
        lead="Alert rules watch the portfolio every month; screen rules filter companies in Portfolio analytics. A screen rule counts once a second person ratifies it."
      />
      {canWrite && <NewScreenRule onSaved={refresh} />}
      <div className="sub-nav" role="group" aria-label="Kind of rule">
        {KINDS.map(([id, label]) => (
          <button key={id} type="button" aria-pressed={kind === id} onClick={() => setKind(id)}>{label} {count(id)}</button>
        ))}
      </div>
      {(alerts.isPending || screens.isPending) && <p className="muted" role="status">Loading the rules…</p>}
      {alerts.isError && <p className="error-text" role="alert">The alert rules could not be loaded: {(alerts.error as Error).message}</p>}
      {screens.isError && <p className="error-text" role="alert">The screen rules could not be loaded: {(screens.error as Error).message}</p>}
      <div className="rules-layout" data-open={open ? "" : undefined}>
        <div className="table-wrap">
          <table className="data-table stack-on-phone">
            <thead><tr><th>Rule</th><th>Kind</th><th>Condition</th><th>State</th></tr></thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.id} aria-selected={r.id === openId}>
                  <td data-label="Rule"><button type="button" className="link-button" onClick={() => setOpenId(r.id === openId ? null : r.id)}>{r.name}</button></td>
                  <td data-label="Kind">{r.kind === "alert" ? "Alert" : "Screen"}</td>
                  <td data-label="Condition">{r.condition}</td>
                  <td data-label="State" className="rules-state" data-state={r.state}>{r.state}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {shown.length === 0 && !alerts.isPending && !screens.isPending && <p className="muted">No rules of this kind yet.</p>}
        </div>
        {open && <RulePanel row={open} me={me} canWrite={canWrite} onClose={() => setOpenId(null)} onChanged={refresh} />}
      </div>
    </div>
  );
}
