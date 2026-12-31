import { when } from "../../../lib/runs";
import type { ChecksState, CompanyHit, Rule, ValueHit } from "./api";

// What the Data Checks pages say, worked out from the server's answer. No request and no screen here.

const WHOLE = new Intl.NumberFormat("en-US");
export const num = (n: number) => WHOLE.format(n);
const SO_MANY_RULES = 6;

/** `1 entry breaks a rule`, `2 entries break a rule`. */
export const entriesBreak = (n: number) => `${num(n)} ${n === 1 ? "entry breaks" : "entries break"} a rule`;

export function headingOf(state: ChecksState): string {
  if (state.checking) return "Checking the data";
  if (!state.last) return "Not checked yet";
  return state.errors === 0 ? "No errors" : entriesBreak(state.errors);
}

const EVERY = "ARP checks every night and after every release.";
export function checkedLine(state: ChecksState): string {
  if (state.checking) return `Rule ${Math.max(1, state.checking.rule)} of ${SO_MANY_RULES}. ${EVERY}`;
  return state.last ? `Checked on ${when(state.last.at)}, in ${state.last.took_s} seconds. ${EVERY}` : EVERY;
}

export type Result = { tone: "run" | "wait" | "kept" | "error" | "gap" | "none"; text: string };

/** The result of the rule at `index` (0 to 5): while a check runs, the rule it is at says Checking and the later ones Waiting. */
export function resultOf(rule: Rule, index: number, state: ChecksState): Result {
  const at = state.checking ? Math.max(1, state.checking.rule) : 0;
  if (at && index + 1 === at) return { tone: "run", text: "Checking" };
  if (at && index + 1 > at) return { tone: "wait", text: "Waiting" };
  if (rule.count === null) return { tone: "none", text: "Not checked yet" };
  if (rule.count === 0) return { tone: "kept", text: "Kept" };
  const n = rule.count;
  if (rule.level === "error") return { tone: "error", text: `${num(n)} ${n === 1 ? "breaks" : "break"} it` };
  return { tone: "gap", text: `${num(n)} ${n === 1 ? "misses" : "miss"} it` };
}

/** `count` against the result before the last one. */
export function sinceOf(rule: Pick<Rule, "count" | "before">): string {
  if (rule.count === null) return "";
  if (rule.before === null) return "First check";
  if (rule.count === rule.before) return "No change";
  return `${num(Math.abs(rule.count - rule.before))} ${rule.count < rule.before ? "fewer" : "more"}`;
}

export const isCompanyRule = (rule: Pick<Rule, "id">) => rule.id.startsWith("company_");
export const isValueRule = (rule: Pick<Rule, "id">) => rule.id.startsWith("fact_");

/** `264.5 in €m`-style: the value with its unit. */
export const valueText = (hit: Pick<ValueHit, "value" | "unit">) => [hit.value ?? "–", hit.unit].filter(Boolean).join(" ");

/** The one link of a value: where its run is, where it is corrected, or its company. */
export function valueLink(hit: Pick<ValueHit, "run_id" | "run_type" | "company_id">): { label: string; href: string } {
  if (hit.run_id && hit.run_type === "theme") return { label: "Open in the theme run", href: `#/theme/${encodeURIComponent(hit.run_id)}` };
  if (hit.run_id && hit.run_type === "extraction") return { label: "Correct in Review", href: `#/argus/review/${encodeURIComponent(hit.run_id)}` };
  return { label: "Open company page", href: `#/companies/${encodeURIComponent(hit.company_id)}` };
}

/** What each error rule says about its count, for the row on the Overview. */
const SAYS: Record<string, (n: number) => string> = {
  fact_has_source: (n) => `${num(n)} name no source`,
  fact_unit_plain: (n) => `${num(n)} ${n === 1 ? "has a unit" : "have a unit"} that was not read`,
  field_has_definition: (n) => `${num(n)} ${n === 1 ? "field has" : "fields have"} no definition`,
  link_ends_exist: (n) => `${num(n)} ${n === 1 ? "link leads" : "links lead"} nowhere`,
};
export const errorDetail = (state: ChecksState): string =>
  state.rules.filter((r) => r.level === "error" && r.count).map((r) => SAYS[r.id]?.(r.count ?? 0)).filter(Boolean).join(", ") + ".";

/** The choice under `Held in` for the companies that no portfolio holds. */
export const NOT_HELD = "Not held";

export const knownFrom = (c: Pick<CompanyHit, "known_from">) => (c.known_from?.kind === "document" ? c.known_from.title : c.known_from ? "Theme run" : "–");
