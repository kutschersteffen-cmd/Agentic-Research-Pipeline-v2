import type { ExtractedField, ExtractionRecord, ObjectFields } from "../types";

/** The facts of one object, such as one climate target, in the order of the run's schema, latest period first. */
interface ObjectFacts {
  key: string;
  type: string;
  name: string;
  facts: ExtractedField[];
}

const REVIEWED: Record<string, string> = { approve: "Approved", correct: "Corrected", edit: "Corrected", reject: "Rejected" };
const NEEDS_REVIEW = "Needs review";

export const factStatus = (f: ExtractedField): string =>
  REVIEWED[f.review_status ?? ""] ?? (f.route === "auto_accept" ? "Accepted" : NEEDS_REVIEW);

export const needsReview = (f: ExtractedField): boolean => factStatus(f) === NEEDS_REVIEW;

const DISTINCTION: Record<string, string> = { co2: "CO2", co2e: "CO2e", location: "location-based", market: "market-based" };

/** What tells a fact from the feature's other facts, in words: `object:emissions:group:net=net:per=t_cement` -> "net, per t cement". */
export function distinctionText(basis: string | null | undefined): string {
  return (basis ?? "").split(":").slice(3).map((part) => {
    const [key, answer] = part.split("=");
    return (key === "per" ? "per " : "") + (DISTINCTION[answer] ?? answer.replaceAll("_", " "));
  }).join(", ");
}

/** A company's facts by object. `objectFields` is in the order of the schema. */
export function factsByObject(record: ExtractionRecord, objectFields: ObjectFields): ObjectFacts[] {
  const order = Object.keys(objectFields);
  const objects = new Map<string, ObjectFacts>();
  for (const f of record.fields.filter((f) => f.object_type)) {
    const key = (f.basis ?? "").split(":").slice(1, 3).join(":");
    const object = objects.get(key) ?? { key, type: objectFields[f.field_id]?.type ?? f.object_type ?? "", name: f.object_name ?? "", facts: [] };
    object.facts.push(f);
    objects.set(key, object);
  }
  const place = (f: ExtractedField) => order.indexOf(f.field_id);
  for (const o of objects.values()) o.facts.sort((a, b) => place(a) - place(b) || (b.period_end ?? "").localeCompare(a.period_end ?? ""));
  return [...objects.values()].sort((a, b) => place(a.facts[0]) - place(b.facts[0]));
}

/** The names of the company's object fields without any fact. */
export const featuresNotFound = (record: ExtractionRecord, objectFields: ObjectFields): string[] =>
  record.fields.filter((f) => f.field_id in objectFields && f.value_state === "not_found").map((f) => f.field_name);
