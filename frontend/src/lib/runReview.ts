import type { RunReviewSuggestions } from "../types";

export const KIND_LABEL: Record<string, string> = { fields: "Fields", settings: "Settings", definition: "Definition", documents: "Documents" };

export const dollars = (usd: number | undefined) => `$${(usd ?? 0).toFixed(2)}`;

/** Each stage's share of the total cost, in percent (all 0 when nothing cost anything). */
export function costShares(rows: RunReviewSuggestions["cost_by_stage"]): number[] {
  const total = rows.reduce((sum, r) => sum + r.cost_usd, 0);
  return rows.map((r) => (total > 0 ? (100 * r.cost_usd) / total : 0));
}

/** The text before the first colon is the status; the registry's 409 says another version exists. */
export const isConflict = (message: string) => message.startsWith("409:");

export const droppedText = (n: number) => `${n} ${n === 1 ? "suggestion" : "suggestions"} did not pass the checks.`;
