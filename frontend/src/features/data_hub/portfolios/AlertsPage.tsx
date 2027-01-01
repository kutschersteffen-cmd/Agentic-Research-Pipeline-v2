import { RowsLoading } from "../../../components/ui/RowsLoading";
import "../../../styles/portfolios.css";
import { useContext, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { paletteStyle } from "../../../components/charts/palettes";
import { EditWidgetPanel, type WidgetSettings } from "../../../components/charts/widget/EditWidgetPanel";
import { showsSplit } from "../../../components/charts/widget/figure";
import { Widget } from "../../../components/charts/widget/Widget";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { detailOf } from "../../../lib/board";
import { PanelHideContext } from "../../../lib/contextPanel";
import { useMe } from "../../../lib/reviewer";
import type { AlertRule, AlertStatus } from "../../../types";
import { AlertPanel } from "./AlertPanel";
import { ALERT_GROUPS, STATUSES, alertFigure, isPerCompany, liveAlerts, scopeOf, type AlertGroup } from "./alerts";
import { ABOUT, ALERT_COLUMNS, AlertTable } from "./AlertTable";
import { useChartStyle } from "./chartStyle";
import { DeleteRulePanel } from "./DeleteRulePanel";
import { ExportPanel } from "./ExportPanel";
import { inFile } from "./FigureTable";
import { alertReads, checkRules, saveRule } from "./queries";
import { RulePanel } from "./RulePanel";
import { StylePanel } from "./StylePanel";
import { useAlerts } from "./useAlerts";
import { Icon } from "../../../components/Icon";
import { LoadError } from "../../../components/LoadError";
import { failedLine } from "../../../lib/storing";

/** What the right panel shows. */
type Panel = { kind: "style" | "edit" | "export" | "new" } | { kind: "alert" | "rule" | "delete"; id: string };

const TABLE_FIRST: WidgetSettings = { title: "Alerts", show: "table", chart: "ranking", measure: "alerts", splitBy: null, group: "portfolio" };

/** `#/portfolios/alerts` (spec portfolios-workspace): the alerts and what a person decided about them, and the rules that raise them. */
export function AlertsPage() {
  const all = useAlerts();
  const { rules, alerts, portfolios, rows } = all;
  const holdingsAccess = useMe()?.roles?.includes("holdings_reader") ?? true; // the server decides; until it answers nothing is locked
  const [status, setStatus] = useState<AlertStatus | "all">("open");
  const [settings, setSettings] = useState(TABLE_FIRST);
  const [style, setStyle] = useChartStyle();
  const [panel, setPanel] = useState<Panel | null>(null);
  const hidePanel = useContext(PanelHideContext);
  const close = () => { setPanel(null); hidePanel(); };
  const rulesHeading = useRef<HTMLHeadingElement>(null);
  const queryClient = useQueryClient();
  const reload = () => queryClient.invalidateQueries(alertReads);
  const check = useMutation({ mutationFn: checkRules, onSuccess: reload });
  const turn = useMutation({ mutationFn: (rule: AlertRule) => saveRule({ ...rule, enabled: !rule.enabled }), onSuccess: reload });

  const shown = rows.filter((row) => status === "all" || row.alert.status === status);
  const group = settings.group as AlertGroup;
  const splits = ALERT_GROUPS.filter((g) => g.id !== group);
  const split = showsSplit(settings.chart) ? splits.find((s) => s.id === settings.splitBy) ?? splits[0] : null;
  const figure = alertFigure(shown, group, split?.id ?? null);
  const subtitle = settings.show === "table" ? "Which rule was broken, and by what" : figure.title;
  const inExport = () => [{ title: settings.title, subtitle, ...inFile(ABOUT, shown, ALERT_COLUMNS), chart: settings.chart, figure }];
  const open = panel && "id" in panel ? panel : null;
  const openAlert = open?.kind === "alert" ? rows.find((row) => row.key === open.id) : undefined;
  const openRule = open ? rules.find((rule) => rule.rule_id === open.id) : undefined;
  return (
    <div className="page wb-page pf-page" style={paletteStyle(style.palette)}>
      <header><div className="page-bar"><h1>Alerts &amp; Rules</h1></div></header>
      <div className="pf-filters">
        <span className="pf-message">
          {check.isPending && <span className="loading" role="status">Checking the rules…</span>}
          {check.isSuccess && <span role="status">{`All rules checked against the latest holdings. ${check.data === 1 ? "1 new alert" : `${check.data} new alerts`}.`}</span>}
          {check.isError && <span className="error-text" role="alert">{`The rules were not checked. ${detailOf(check.error)}`}</span>}
        </span>
        <span className="pf-end wg-actions">
          <button type="button" className="wg-button" onClick={() => setPanel({ kind: "style" })}>Style</button>
          <button type="button" className="wg-button" disabled={check.isPending} aria-busy={check.isPending} onClick={() => check.mutate()}>Check now</button>
          <button type="button" className="btn-primary" onClick={() => setPanel({ kind: "new" })}><Icon name="Add" />New rule</button>
        </span>
      </div>
      {all.loading && <RowsLoading rows={8} what="Loading the alerts…" compact />}
      {all.failed && <LoadError what="The alerts" error={all.error} />}
      {!all.loading && !all.failed && (
        <>
          <div className="chips" role="group" aria-label="Which alerts">
            {[...STATUSES, { id: "all" as const, label: "All" }].map(({ id, label }) => (
              <button key={id} type="button" className="wg-button" aria-pressed={id === status} onClick={() => setStatus(id)}>
                {`${label} ${id === "all" ? rows.length : rows.filter((row) => row.alert.status === id).length}`}
              </button>
            ))}
          </div>
          <Widget
            title={settings.title.trim() || TABLE_FIRST.title}
            subtitle={subtitle}
            show={settings.show}
            onShow={(show) => setSettings({ ...settings, show })}
            chart={settings.chart}
            figure={figure}
            values={style.values}
            table={<AlertTable rows={shown} onOpen={(id) => setPanel({ kind: "alert", id })} />}
            editing={panel?.kind === "edit"}
            onEdit={() => (panel?.kind === "edit" ? close() : setPanel({ kind: "edit" }))}
            onExport={() => setPanel({ kind: "export" })}
          />
          <section className="wg pf-below" aria-label="Rules">
            <header className="wg-head"><div><h2 ref={rulesHeading} tabIndex={-1}>Rules</h2></div></header>
            {rules.length === 0
              ? <p className="muted">No rules yet. A rule raises an alert when a figure crosses its threshold.</p>
              : (
                <div className="table-wrap pf-scroll">
                  <table className="data-table pf-table pf-figures">
                    <thead><tr><th>Name</th><th>Condition</th><th>Scope</th><th>Active</th><th className="r">Live alerts</th><th>Change</th></tr></thead>
                    <tbody>
                      {rules.map((rule) => {
                        const locked = !holdingsAccess && !isPerCompany(rule.rule_type);
                        const action = (label: string, onClick: () => void) => (
                          <button type="button" className="link-button" disabled={locked} title={locked ? "Needs holdings access" : undefined} onClick={onClick}>{label}</button>
                        );
                        return (
                          <tr key={rule.rule_id}>
                            <td>{rule.name}</td>
                            <td className="pf-wrap">{all.conditionOf(rule.rule_id)}</td>
                            <td className="pf-wrap">{scopeOf(rule, portfolios)}</td>
                            <td>{rule.enabled ? "Yes" : "No"}</td>
                            <td className="r">{liveAlerts(alerts, rule.rule_id)}</td>
                            <td className="pf-actions">
                              {action("Edit", () => setPanel({ kind: "rule", id: rule.rule_id }))}
                              {action(rule.enabled ? "Turn off" : "Turn on", () => turn.mutate(rule))}
                              {action("Delete", () => setPanel({ kind: "delete", id: rule.rule_id }))}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            {turn.isError && <p className="error-text" role="alert">{failedLine(turn.error, (e) => `The rule was not changed. ${detailOf(e)}`)}</p>}
          </section>
        </>
      )}
      {panel?.kind === "style" && <StylePanel style={style} onChange={setStyle} onClose={close} />}
      {panel?.kind === "edit" && (
        <SidePanel title="Edit widget" tab="Widget" onClose={close}>
          <EditWidgetPanel
            settings={settings}
            onChange={(change) => setSettings({ ...settings, ...change })}
            offer={{ compared: 1, additive: true, splits: true }}
            groups={[...ALERT_GROUPS]}
            measures={[]}
            splits={splits}
            onDone={close}
          />
        </SidePanel>
      )}
      {panel?.kind === "export" && <ExportPanel choices={[{ label: "The alerts shown now", title: settings.title, widgets: inExport }]} palette={style.palette} onClose={close} />}
      {panel?.kind === "new" && <RulePanel portfolios={portfolios} holdingsAccess={holdingsAccess} onClose={close} />}
      {openAlert && <AlertPanel key={openAlert.key} row={openAlert} condition={all.conditionOf(openAlert.alert.rule_id)} onClose={close} />}
      {open?.kind === "rule" && openRule && (
        <RulePanel key={openRule.rule_id} rule={openRule} condition={all.conditionOf(openRule.rule_id)} portfolios={portfolios} holdingsAccess={holdingsAccess} onClose={close} />
      )}
      {open?.kind === "delete" && openRule && <DeleteRulePanel key={openRule.rule_id} rule={openRule} live={liveAlerts(alerts, openRule.rule_id)} onDeleted={() => { close(); rulesHeading.current?.focus(); }} onClose={close} />}
    </div>
  );
}
