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

/** A value in the words of the page: "Yes", "12,000 MW", or its text, with the unit when the text does not name it. */
export function valueWord(value: ValueRow["value"] | undefined, unit: string | null | undefined): string {
  const shown = typeof value === "boolean" ? (value ? "Yes" : "No") : typeof value === "number" ? value.toLocaleString("en-US", { useGrouping: "min2", maximumSignificantDigits: 15 }) : value ?? "";
  return shown && unit && !shown.includes(unit) ? `${shown} ${unit}` : shown;
}

/** What ARP proposes: the text as the report prints it, else the value, and the period. A rejected row has no value any more; its decision keeps the one ARP proposed. */
export function valueProposal(r: ValueRow): string {
  const value = r.decision?.state === "rejected" ? r.decision.value : r.value;
  const shown = valueWord(typeof value === "boolean" ? value : r.text ?? value, r.unit);
  return shown && r.period ? `${shown} (${r.period})` : shown;
}

/** The value a person put in place of the one ARP proposed; null without one. */
export const correctedTo = (r: ValueRow) => (r.decision?.state === "corrected" ? valueWord(r.decision.value, r.unit) : null);

/** "Company\u001fField": the key of a picked value, which a company id never has. */
export const valueKey = (r: Pick<ValueRow, "company_id" | "field_id">) => `${r.company_id}\u001f${r.field_id}`;
export const valueOfKey = (view: ThemeValues | undefined, key: string | null): ValueRow | undefined => (key ? view?.rows.find((r) => valueKey(r) === key) : undefined);
export const fieldOf = (view: ThemeValues | undefined, row: ValueRow): ValueField | undefined => view?.fields.find((f) => f.field_id === row.field_id);

/** A value with nothing to read (not stated, or an error) cannot be approved or rejected; one a person rejected counts as not stated, but had a value. */
export const canDecideValue = (r: ValueRow) => r.decision?.state === "rejected" || (r.status !== "not_stated" && r.status !== "error");

/** The value to go to after `key` was decided: the next one that needs a person, else the first one that does. */
export function nextValue(rows: ValueRow[], key: string): string | undefined {
  const at = rows.findIndex((r) => valueKey(r) === key);
  const next = rows.find((r, i) => i > at && needsValue(r)) ?? rows.find((r, i) => i !== at && needsValue(r));
  return next && valueKey(next);
}

/** "Read with Standard on 31 Dec 2026", or "Read with 2 profiles"; empty before anything was read. */
export function readWith(view: Pick<ThemeValues, "profiles" | "read_at">): string {
  const names = view.profiles ?? [];
  if (names.length === 0) return "";
  if (names.length > 1) return `Read with ${names.length} profiles`;
  const day = view.read_at ? ` on ${new Date(view.read_at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}` : "";
  return `Read with ${names[0]}${day}`;
}

/** The question before everything is read again: it says how many companies, what the last reading cost and what is lost. */
export function againText(view: Pick<ThemeValues, "rows" | "cost_usd" | "done">): string {
  const companies = new Set(view.rows.map((r) => r.company_id)).size;
  const decisions = view.rows.filter((r) => r.decision != null).length;
  const some = !!view.done && view.done < companies; // the last reading read only what was missing then
  const cost = view.cost_usd == null ? "" : some ? ` That costs about ${((view.cost_usd / view.done!) * companies).toFixed(2)} USD, going by the last reading: ${view.done} ${view.done === 1 ? "company" : "companies"} for ${view.cost_usd.toFixed(2)} USD.` : ` That costs about as much as the last reading: ${view.cost_usd.toFixed(2)} USD.`;
  const lost = decisions > 0 ? ` ${decisions.toLocaleString("en-US")} ${decisions === 1 ? "decision" : "decisions"} on values ${decisions === 1 ? "is" : "are"} lost and ${decisions === 1 ? "has" : "have"} to be made again.` : "";
  return `The values of ${companies.toLocaleString("en-US")} ${companies === 1 ? "company is" : "companies are"} read again.${cost}${lost}`;
}

export const NUMBER_TYPES = new Set(["number", "currency_amount", "percentage"]);
export const missingText = (n: number) => `The values of ${n.toLocaleString("en-US")} ${n === 1 ? "company" : "companies"} are not read yet.`;

export const isReading = (v: ThemeValues) => v.state === "running" || v.state === "stopping";
/** No value was read and none is being read: there is nothing to say about any company yet. */
export const nothingRead = (v: ThemeValues) => v.rows.length === 0 && (v.state === "off" || v.state === "not_started");
