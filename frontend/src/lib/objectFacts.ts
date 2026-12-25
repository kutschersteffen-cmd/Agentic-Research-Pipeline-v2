import type { ExtractedField, ExtractionRecord, ObjectFields } from "../types";
import { valueLabel } from "./fieldValue";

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

/** The kinds of object a run's schema has, in schema order, each with the fields that describe it. */
export function objectTypes(objectFields: ObjectFields): { type: string; dated: boolean; fieldIds: string[] }[] {
  const types = new Map<string, { type: string; dated: boolean; fieldIds: string[] }>();
  for (const [id, { type, dated }] of Object.entries(objectFields)) types.set(type, { type, dated, fieldIds: [...(types.get(type)?.fieldIds ?? []), id] });
  return [...types.values()];
}

/** One line of a kind of object: an object in one year (and one distinction, such as `net`), with its facts. */
export interface ObjectRow {
  key: string;
  name: string;
  distinction: string;
  year: string | null;
  facts: ExtractedField[];
}

/** A company's objects of one kind as table lines: objects in the order of the schema, each object's years newest first. */
export function objectRows(record: ExtractionRecord, type: string, objectFields: ObjectFields): ObjectRow[] {
  return factsByObject(record, objectFields).filter((o) => o.type === type).flatMap((o) => {
    const rows = new Map<string, ObjectRow>();
    for (const f of o.facts) {
      const distinction = distinctionText(f.basis);
      const key = `${o.key}|${f.period_end ?? ""}|${distinction}`;
      const row = rows.get(key) ?? { key, name: o.name, distinction, year: f.period_end?.slice(0, 4) ?? null, facts: [] };
      row.facts.push(f);
      rows.set(key, row);
    }
    return [...rows.values()].sort((a, b) => (b.year ?? "").localeCompare(a.year ?? ""));
  });
}

/** A value as the results table and the panel write it: a word the model wrote in lower case (`base`, `cash`, `cfo`) stands with a capital, a short one as the letters it is. */
export function shownValue(f: ExtractedField): string {
  const v = valueLabel(f);
  if (typeof f.value !== "string" || !/^[a-z]/.test(v)) return v;
  const text = v.replace(/_/g, " ");
  return /^[a-z]{1,3}$/.test(text) ? text.toUpperCase() : text[0].toUpperCase() + text.slice(1);
}
