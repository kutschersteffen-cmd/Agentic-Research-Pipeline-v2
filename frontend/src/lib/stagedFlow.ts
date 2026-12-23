import type { ReviewDecision } from "../types";

export interface ReviewTileCounts { pending: number; approved: number; edited: number; rejected: number; flagged: number }


const TILE_DECISION = { approved: ["approve"], edited: ["edit", "correct"], rejected: ["reject"] } as const;

/** Whether an item belongs under a status tile: pending = flagged and undecided, flagged = every flagged item. */
export function matchesTile(filter: keyof ReviewTileCounts | null | undefined, flagged: boolean, d?: ReviewDecision): boolean {
  if (!filter) return true;
  if (filter === "flagged") return flagged;
  if (filter === "pending") return flagged && !d;
  return !!d && (TILE_DECISION[filter] as readonly string[]).includes(d.decision);
}

/** The reviewer's replacement value as text, or undefined when the decision is not an edit. */
export const editedText = (d?: ReviewDecision): string | undefined =>
  (d?.decision === "edit" || d?.decision === "correct") && (d.corrected_value?.value ?? d.edited_value?.value) != null
    ? String(d.corrected_value?.value ?? d.edited_value?.value)
    : undefined;

export const valueOrigin = (d?: ReviewDecision): "system" | "edited" => (d?.decision === "edit" || d?.decision === "correct" ? "edited" : "system");
