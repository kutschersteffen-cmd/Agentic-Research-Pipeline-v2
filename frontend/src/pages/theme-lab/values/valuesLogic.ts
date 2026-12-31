import type { ValueField, ValueRow, ThemeValues } from "./valuesApi";

/** A value ARP is not sure of and nobody decided: a person has to. */
export const needsValue = (r: ValueRow) => r.status === "doubtful" && r.decision == null;

/** The values a person has touched or has to touch: the doubtful ones, and every one that was corrected or rejected. The clear ones are approved as a group. */
export const touchedValue = (r: ValueRow) => r.status === "doubtful" || r.decision?.state === "corrected" || r.decision?.state === "rejected";

/** What a person decided on a value, in the words of the table of Review. */
export function valueDecisionWord(r: ValueRow): string | null {
  if (r.decision?.state === "rejected") return "Rejected";
  if (r.decision?.state === "corrected") return "Overridden";
  if (r.decision?.state === "approved") return "Approved";
  return r.status === "doubtful" ? "Awaiting review" : null;
}

/** What ARP proposes: the text as the report prints it, with the unit when the text does not name it, and the period. */
export function valueProposal(r: ValueRow): string {
  const shown = r.text ?? (r.value == null ? "" : String(r.value));
  const unit = r.unit && !shown.includes(r.unit) ? ` ${r.unit}` : "";
  return `${shown}${unit}${r.period ? ` (${r.period})` : ""}`.trim();
}

/** "Company\u001fField": the key of a picked value, which a company id never has. */
export const valueKey = (r: Pick<ValueRow, "company_id" | "field_id">) => `${r.company_id}\u001f${r.field_id}`;
export const valueOfKey = (view: ThemeValues | undefined, key: string | null): ValueRow | undefined => (key ? view?.rows.find((r) => valueKey(r) === key) : undefined);
export const fieldOf = (view: ThemeValues | undefined, row: ValueRow): ValueField | undefined => view?.fields.find((f) => f.field_id === row.field_id);

/** A value with nothing to read (not stated, or an error) cannot be approved or rejected. */
export const canDecideValue = (r: ValueRow) => r.status !== "not_stated" && r.status !== "error";

/** The value to go to after `key` was decided: the next one that needs a person, else the first one that does. */
export function nextValue(rows: ValueRow[], key: string): string | undefined {
  const at = rows.findIndex((r) => valueKey(r) === key);
  const next = rows.find((r, i) => i > at && needsValue(r)) ?? rows.find((r, i) => i !== at && needsValue(r));
  return next && valueKey(next);
}

export const NUMBER_TYPES = new Set(["number", "currency_amount", "percentage"]);
export const missingText = (n: number) => `The values of ${n.toLocaleString("en-US")} ${n === 1 ? "company" : "companies"} are not read yet.`;
