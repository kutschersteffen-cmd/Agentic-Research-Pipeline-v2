import { valueLabel } from "../../../lib/fieldValue";
import type { FieldDefinition, S } from "../../../types";
import { docTypesOf, docTypesText } from "./fieldForm";
import { countOf } from "./tables";

// What the screens of a test say about its companies, answers and rules (spec schema-workbench-a, "Test").

export type Answers = S["TrialAnswers"];
export type Answer = S["TrialAnswer"];
export type Outcome = S["RuleOutcome"];
type Tone = "done" | "working" | "ready" | "failed" | undefined;

export function companyState(c: S["TrialCompany"]): [text: string, tone: Tone] {
  if (c.state === "waiting") return ["Waiting", undefined];
  if (c.state === "failed") return ["Failed", "failed"];
  return c.state === "done" ? [`Done, ${c.fields_done} of ${c.fields_total}`, "done"] : [`Reading, ${c.fields_done} of ${c.fields_total}`, "working"];
}

/** A cell that is not read yet: it still comes while the test runs. */
const pending = (state: Answers["state"]): [string, Tone] => [state === "running" ? "Pending" : "Not read", undefined];

export function answerState(a: Answer, state: Answers["state"]): [text: string, tone: Tone] {
  if (a.state === "pending") return pending(state);
  return a.state === "found" ? ["Found", "done"] : ["Not found", "ready"];
}

/** Only a formula rule has a reason. */
const uncheckedText = (reason: Outcome["reason"]) => (!reason ? "No answer" : reason === "does_not_apply" ? "Does not apply" : "Not checked");

export function outcomeState(o: Outcome, state: Answers["state"]): [text: string, tone: Tone] {
  if (o.outcome === "pending") return pending(state);
  if (o.outcome === "no_answer") return [uncheckedText(o.reason), undefined];
  if (o.outcome === "broken") return ["Broken", "failed"];
  return [o.read_twice ? "Kept, read twice" : "Kept", "done"];
}

/** What a broken rule does to the value when it only leaves a note. */
export const NOTE_ONLY = "The value is kept with a note. It does not go to Review.";

/** `4.2 bn` for 4,200,000,000. Only a number that this does not round: two values a rule compares must not read the same. */
function shortNumber(n: number): string {
  const [size, name] = Math.abs(n) >= 1e9 ? [1e9, " bn"] : Math.abs(n) >= 1e6 ? [1e6, " m"] : [1, ""];
  const exact = Number.isInteger((n / size) * 1000);
  return (exact ? n / size : n).toLocaleString("en-US", { maximumFractionDigits: 20 }) + (exact ? name : "");
}

/** `4.2 bn EUR, page 88`; a reading that found nothing says so. */
export function readingText({ value, unit, page }: { value?: S["TrialAnswer"]["value"]; unit?: string | null; page?: number | null }): string {
  if (value === null || value === undefined) return "Nothing found";
  const text = unit && typeof value === "number" ? `${shortNumber(value)} ${unit}` : valueLabel({ value, unit: unit ?? null, value_state: "found" });
  return page ? `${text}, page ${page}` : text;
}

/** Where ARP looked for a field: its document types and section headings. */
export function searchedText(field: FieldDefinition): string {
  const sections = field.document_routing?.sections ?? [];
  const types = docTypesText(docTypesOf(field));
  return sections.length ? `${types}, sections with ${sections.map((s) => `“${s}”`).join(", ")}` : types;
}

type Reason = NonNullable<Answer["reason"]>;
const MORE_WORDS = "Add a keyword or a section heading, then run the test again.";
const ADVICE: Record<Reason, string> = {
  "No passage in the reports matches this field.": MORE_WORDS,
  "No answer found.": MORE_WORDS,
  "The passages found do not give an answer.": "Make the extraction instructions clearer, then run the test again.",
  "Every passage found holds an excluded keyword.": "Check the excluded keywords, then run the test again.",
  "The passages without an excluded keyword do not give an answer.": "Check the excluded keywords, then run the test again.",
  "The reports are held back, because they may belong to another company.": "Check in Data Hub which company the reports belong to.",
  "The fields it is made from were not found.": "Look at those fields first.",
  "Reading failed.": "Run the test again.",
  "Not asked for this company.": "Nothing. The field does not apply to this company.",
};
/** What a person can do about a missing answer. */
export const adviceFor = (reason: Answer["reason"]) => ADVICE[reason ?? "No answer found."];

/** The rule and company pairs with a broken rule. */
export const brokenCount = (answers: Answers) => answers.rules.reduce((n, r) => n + r.outcomes.filter((o) => o.outcome === "broken").length, 0);
export const brokenText = (n: number) => (n ? `${countOf(n, "rule")} broken.` : "No rule broken.");
