import type { Alert } from "../../../types";
import type { AlertRow } from "./alerts";
import { FigureTable, type FileColumn } from "./FigureTable";

/** The first column of a table of alerts. */
export const ABOUT = "Company or portfolio";
export const ALERT_COLUMNS: FileColumn<AlertRow>[] = [
  { label: "Portfolio", fileLabel: "Portfolio", clip: true, text: (r) => r.portfolio, value: (r) => r.portfolio },
  { label: "Rule", fileLabel: "Rule", text: (r) => r.rule, value: (r) => r.rule },
  { label: "Observed", fileLabel: "Observed", figure: true, text: (r) => r.observed, value: (r) => r.observed },
  { label: "Threshold", fileLabel: "Threshold", figure: true, text: (r) => r.threshold, value: (r) => r.threshold },
  { label: "Status", fileLabel: "Status", text: (r) => r.status, value: (r) => r.status, cell: (r) => <AlertStatusMark status={r.alert.status} label={r.status} /> },
];

export const AlertStatusMark = ({ status, label }: { status: Alert["status"]; label: string }) => <span className="pf-status" data-status={status}>{label}</span>;

export function AlertTable({ rows, onOpen }: { rows: AlertRow[]; onOpen: (alert: string) => void }) {
  if (!rows.length) return <p className="muted">No alerts.</p>;
  return <FigureTable name={ABOUT} rows={rows} columns={ALERT_COLUMNS} onOpen={(row) => onOpen(row.key)} />;
}
