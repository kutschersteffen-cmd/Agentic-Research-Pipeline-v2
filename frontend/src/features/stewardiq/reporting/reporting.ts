import type { components } from "../../../api/schema.gen";
import { needsOther } from "../../../lib/reviewKeys";

type Run = components["schemas"]["RunSummary"];

export const RANK: Record<string, number> = { viewer: 0, analyst: 1, approver: 2 };

/** E8 summary line, e.g. `clean (0 flags)` or `flagged (1 flag)`. */
export function e8Label(flags: unknown[]): string {
  const n = flags.length;
  return `${n ? "flagged" : "clean"} (${n} flag${n === 1 ? "" : "s"})`;
}

/** The signed-in user may ratify a draft: an approver who did not write it. */
export function canRatify(run: Pick<Run, "status" | "generated_by">, me: { role: string; user_id: string; approves_own?: boolean } | null): boolean {
  return !!me && run.status === "draft" && RANK[me.role] >= 2 && !needsOther(me, [run.generated_by]);
}

type LedgerCells = { derived_voice_category?: unknown; reporting_gate_status?: unknown; reportable_influence_level?: unknown };

/** The influence level of a ledger line: its number, or `Held back` when the ledger gives none. */
export const ledgerLevel = (r: LedgerCells): string => (r.reportable_influence_level == null || r.reportable_influence_level === "" ? "Held back" : String(r.reportable_influence_level));

/** Our part in a goal, in the words of the screens: `Contributory` as `Contributed`. */
export function ledgerPart(r: LedgerCells): string {
  const category = String(r.derived_voice_category ?? "");
  if (category === "Signal") return "Signal";
  if (category === "Contributory") return "Contributed";
  if (category === "Transformation") return "Transformed";
  if (category.startsWith("N/A")) return "No influence";
  return "Not assessed";
}

/** How many lines the file does not give a level, as the screen counts them: every one that does not read `Can be reported`. */
export const heldBackCount = (rows: LedgerCells[]): number => rows.filter((r) => ledgerGate(r).text !== "Can be reported").length;

/** May a ledger line be reported? The gate of the ledger in words, with the kind of mark that goes with it. */
export function ledgerGate(r: LedgerCells): { text: string; kind: "yes" | "person" | "no" } {
  switch (r.reporting_gate_status) {
    case "REPORTABLE": return { text: "Can be reported", kind: "yes" };
    case "HELD - PENDING VALIDATION": return { text: "Second person must confirm", kind: "person" };
    case "HELD - ROLE CAP EXCEEDED": return { text: "Level above what our role allows", kind: "person" };
    case "REVISION REQUESTED": return { text: "Revision requested", kind: "person" };
    case "IN PROGRESS - GOAL OPEN": return { text: "Goal is still open", kind: "no" };
    default: return { text: "No level yet", kind: "no" };
  }
}
