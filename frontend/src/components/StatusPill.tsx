import type { IconName } from "../lib/icons";
import { Icon } from "./Icon";

const STATUS_ICONS: Partial<Record<string, IconName>> = {
  completed: "Done", done: "Done", accepted: "Done", ratified: "Done", running: "Running", pending: "Not started", failed: "Failed", cancelled: "Stopped", skipped: "Stopped",
  stalled: "Outdated", stale: "Outdated", partially_completed: "Alert", review: "Waiting for you",
};

/** Where a run stands: its icon in the status colour, then the word. A status without an icon keeps the square. `role="status"` where it changes on screen. */
export function StatusPill({ status, text = (status[0]?.toUpperCase() ?? "") + status.slice(1).replace(/_/g, " "), role }: { status: string; text?: string; role?: "status" }) {
  const name = STATUS_ICONS[status];
  return <span className={`status-pill status-${status}`} role={role}>{name && <Icon name={name} />}{text}</span>;
}
