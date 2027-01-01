import { useMutation, useQueryClient } from "@tanstack/react-query";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { detailOf } from "../../../lib/board";
import { breachTypeLabel } from "../../../lib/monitoringLabels";
import type { AlertStatus } from "../../../types";
import { AlertStatusMark } from "./AlertTable";
import type { AlertRow } from "./alerts";
import { alertReads, setAlertStatus } from "./queries";
import { failedLine } from "../../../lib/storing";

const DECISIONS: { status: AlertStatus; label: string }[] = [
  { status: "acknowledged", label: "Acknowledge" },
  { status: "escalated", label: "Escalate" },
  { status: "resolved", label: "Resolve" },
  { status: "false_positive", label: "False positive" },
];

/** One alert and what a person can decide about it. */
export function AlertPanel({ row, condition, onClose }: { row: AlertRow; condition: string | undefined; onClose: () => void }) {
  const { alert } = row;
  const queryClient = useQueryClient();
  const decide = useMutation({
    mutationFn: (status: AlertStatus) => setAlertStatus(alert, status),
    onSuccess: () => queryClient.invalidateQueries(alertReads),
  });
  const facts = [
    ["Rule", row.rule],
    ["Condition", condition],
    ["Portfolio", row.portfolio],
    ["Observed", row.observed],
    ["Threshold", row.threshold],
    ["Cause", alert.category === "news_controversy" ? undefined : breachTypeLabel(alert.breach_type, alert.category)],
    ["Holdings as of", alert.snapshot_date],
    ["Raised on", alert.triggered_at.slice(0, 10)],
  ];
  return (
    <SidePanel title={row.label} tab="Alert" onClose={onClose}>
      <div className="wg-edit">
        <p role="status"><AlertStatusMark status={alert.status} label={row.status} /></p>
        <dl className="pf-facts">
          {facts.map(([label, value]) => value && <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
        </dl>
        {row.note && <p className="muted">{row.note}</p>}
        <div className="wg-actions">
          {DECISIONS.map(({ status, label }) => (
            <button key={status} type="button" className="wg-button" disabled={decide.isPending || alert.status === status} aria-busy={decide.isPending} onClick={() => decide.mutate(status)}>{label}</button>
          ))}
        </div>
        {decide.isError && <p className="error-text" role="alert">{failedLine(decide.error, (e) => `The status was not saved. ${detailOf(e)}`)}</p>}
      </div>
    </SidePanel>
  );
}
