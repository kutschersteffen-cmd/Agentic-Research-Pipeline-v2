import { fractionToPercent, percentToFraction } from "../../../lib/monitoringLabels";
import { NUMERIC } from "../../../lib/fieldRules";
import { ruleInputs } from "../../../lib/ruleSentence";
import { countryName } from "../../../lib/country";
import { isicName } from "../../../lib/isicNames";
import type { FieldDefinition, S } from "../../../types";
import type { FieldForm } from "./fieldForm";
import { isMade } from "./ruleForm";
import { countOf } from "./tables";

// `More settings` of the field editor without React (spec schema-workbench-more-settings): what the form holds, how it is stored, what the
// closed line and the details say, and why an answer cannot be made from other fields.

/** A yes or no made from other fields. `other`: a stored rule the form cannot show; it is kept. */
export interface Derived { when: "all" | "any" | "atLeast" | "other"; least: string; parts: string[] }

export interface FieldSettings extends Record<Limit, string> {
  derived: Derived | null;
  /** The answer is a formula: nothing is read for it. */
  computed: boolean;
  /** The document types stand in an order: only the first a company has is read. */
  ordered: boolean;
  /** Counts only with an order or with headings (`readsRest`). */
  fallback: boolean;
  xbrl_tags: string[];
  sectors: string[];
  unknownSector: boolean;
  countries: string[];
  /** What was typed as a country and is none; the field cannot be saved with it. */
  unknownCountry: string;
  regimes: string[];
  highRisk: boolean;
}

/** The limits in percent that count when nobody set another. The form holds them as typed. */
const STANDARD = { priorChange: 50, crossSource: 1, acceptFrom: 90 };
export type Limit = keyof typeof STANDARD;

/** An input with a value that cannot be stored, and what to do about it. */
export interface Problem { input: "parts" | "least" | "country" | Limit; text: string }

export const WHEN_TEXTS: [Derived["when"], string][] = [["all", "all of these are yes"], ["any", "one of these is yes"], ["atLeast", "at least … are yes"]];
export const HIGH_RISK = "High risk: read twice, and a second person confirms each review";
export const REGIMES = ["CSRD", "SEC", "ISSB"];

/** A stored limit as it stands in the form; null means that it never sends a value to review. */
const asTyped = (limit: Limit, fraction: number | null | undefined) => (fraction === null ? "" : String(fraction === undefined ? STANDARD[limit] : fractionToPercent(fraction)));
/** A typed percent as a number, with a comma or a point; NaN when it is none. */
const typedNumber = (text: string) => (text.trim() ? Number(text.replace(",", ".")) : NaN);

/** The ids of the fields a derived rule is made from. */
export const fieldsIn = (rule: S["DerivedRule"] | null | undefined) => [...new Set([...(rule?.all_of ?? []), ...(rule?.any_of ?? [])])];

function derivedOf(rule: S["DerivedRule"] | null | undefined): Derived | null {
  if (!rule) return null;
  const parts = fieldsIn(rule);
  if (rule.all_of?.length && rule.any_of?.length) return { when: "other", least: "", parts };
  if (rule.min_true != null) return { when: "atLeast", least: String(rule.min_true), parts };
  return { when: rule.all_of?.length ? "all" : "any", least: "2", parts };
}

export const settingsOf = (field: Partial<FieldDefinition>): FieldSettings => {
  const { applicability_rules: only, check_config: checks, document_routing: routing } = field;
  return {
    derived: derivedOf(field.derived_rule),
    computed: !!field.computed_from,
    ordered: !!routing,
    fallback: routing?.fallback ?? true,
    xbrl_tags: field.xbrl_tags ?? [],
    sectors: only?.sector_codes ?? [],
    unknownSector: only?.unknown_sector !== "exclude",
    countries: only?.countries ?? [],
    unknownCountry: "",
    regimes: only?.regimes ?? [],
    priorChange: asTyped("priorChange", checks?.prior_change_max),
    crossSource: asTyped("crossSource", checks?.cross_source_tolerance),
    acceptFrom: asTyped("acceptFrom", field.auto_accept_min),
    highRisk: !!field.high_risk,
  };
};

export const isNumeric = (form: Pick<FieldForm, "data_type">) => NUMERIC.includes(form.data_type);
/** Headings and an order both need the routing, because only that can hold them. */
export const isRouted = (form: FieldForm) => form.ordered || form.sections.length > 0;
/** Whether other documents and sections are read when the ticked types and the headings are missing. */
export const readsRest = (form: FieldForm) => isRouted(form) && form.fallback;
const onlyThese = (form: FieldForm) => isRouted(form) && !form.fallback && form.doc_types.length + form.sections.length > 0;

/** What the answer is made from; only a yes or no can be. */
export const derivedIn = (form: FieldForm) => (form.data_type === "boolean" ? form.derived : null);
/** Whether a limit counts for this field and is not the standard one. */
const isOwn = (form: FieldForm, limit: Limit) => (limit === "acceptFrom" || isNumeric(form)) && typedNumber(form[limit]) !== STANDARD[limit];

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

function derivedRule({ when, least, parts }: Derived): S["DerivedRule"] {
  return { all_of: when === "all" ? parts : [], any_of: when === "all" ? [] : parts, min_true: when === "atLeast" ? Number(least) : null };
}

/** What the settings of the form change on `field`, apart from the order and the fallback, which `applyForm` stores with the document types; a setting nobody touched is not in it, so it stays exactly as it is stored. */
export function changedSettings(field: FieldDefinition, form: FieldForm): Partial<FieldDefinition> {
  const before = settingsOf(field);
  const touched = (...keys: (keyof FieldSettings)[]) => keys.some((k) => !same(form[k], before[k]));
  const out: Partial<FieldDefinition> = {};
  if (form.data_type !== "boolean") {
    if (field.derived_rule) out.derived_rule = null;
  } else if (touched("derived")) out.derived_rule = form.derived && derivedRule(form.derived);
  if (touched("xbrl_tags")) out.xbrl_tags = form.xbrl_tags;
  if (touched("sectors", "unknownSector", "countries", "regimes")) {
    const any = form.sectors.length + form.countries.length + form.regimes.length > 0 || !form.unknownSector;
    out.applicability_rules = any
      ? { sector_codes: form.sectors, countries: form.countries, regimes: form.regimes, unknown_sector: form.unknownSector ? "include" : "exclude" } : null;
  }
  if (isNumeric(form) && touched("priorChange", "crossSource")) {
    out.check_config = {
      ...field.check_config,
      ...(touched("priorChange") && { prior_change_max: form.priorChange.trim() ? percentToFraction(typedNumber(form.priorChange)) : null }),
      ...(touched("crossSource") && { cross_source_tolerance: percentToFraction(typedNumber(form.crossSource)) }),
    } as S["CheckConfig"]; // the server fills in what a new field leaves out
  }
  if (touched("acceptFrom")) out.auto_accept_min = percentToFraction(typedNumber(form.acceptFrom));
  if (touched("highRisk")) out.high_risk = form.highRisk;
  return out;
}

/** The first input of `More settings` that cannot be stored, in the order they stand; one that does not show is not looked at. */
export function settingsProblem(form: FieldForm): Problem | null {
  const derived = derivedIn(form);
  if (derived && derived.when !== "other") {
    if (!derived.parts.length) return { input: "parts", text: "Tick at least one field." };
    const least = Number(derived.least);
    if (derived.when === "atLeast" && !(Number.isInteger(least) && least >= 1 && least <= derived.parts.length)) return { input: "least", text: `Enter a number from 1 to ${derived.parts.length}.` };
  }
  if (form.unknownCountry) return { input: "country", text: `No country named “${form.unknownCountry}”.` };
  const percent = (input: "crossSource" | "acceptFrom"): Problem | null => {
    const value = typedNumber(form[input]);
    return value >= 0 && value <= 100 ? null : { input, text: "Enter a number from 0 to 100." };
  };
  if (isNumeric(form)) {
    const prior = typedNumber(form.priorChange);
    if (form.priorChange.trim() && !(prior >= 0 && prior < Infinity)) return { input: "priorChange", text: "Enter a number of 0 or more." };
    const cross = percent("crossSource");
    if (cross) return cross;
  }
  return percent("acceptFrom");
}

/** The closed line: the first two settings that differ from the standard, and how many more do. */
export function settingsLine(form: FieldForm): string {
  const derived = derivedIn(form);
  const notRead = derived || form.computed;
  const parts = [
    derived && `From ${countOf(derived.parts.length, "other field")}`,
    form.highRisk && "High risk",
    !notRead && form.xbrl_tags.length > 0 && countOf(form.xbrl_tags.length, "XBRL tag"),
    form.sectors.length > 0 && countOf(form.sectors.length, "sector"),
    form.countries.length > 0 && (form.countries.length === 1 ? "1 country" : `${form.countries.length} countries`),
    form.regimes.join(", "),
    !notRead && onlyThese(form) && "Only these sources",
    (isOwn(form, "acceptFrom") || isOwn(form, "priorChange") || isOwn(form, "crossSource")) && "Own limits",
  ].filter(Boolean);
  const more = parts.length > 2 ? [`${parts.length - 2} more`] : [];
  return [...parts.slice(0, 2), ...more].join(" · ") || "Standard";
}

/** The settings of a field that differ from the standard, as label and text; tags stay a list. */
export function settingsEntries(form: FieldForm, fields: FieldDefinition[]): [label: string, content: string | string[]][] {
  const derived = derivedIn(form);
  const notRead = derived || form.computed;
  const names = derived?.parts.map((id) => fields.find((f) => f.field_id === id)?.name ?? id).join(", ");
  const made = { all: "Yes when all of these are yes: ", any: "Yes when one of these is yes: ", atLeast: `Yes when at least ${derived?.least} of these are yes: `, other: "A rule over " };
  const above = (text: string) => (text ? `Sent to review above ${text} %` : "Never sent to review");
  const review = [form.highRisk && HIGH_RISK, isOwn(form, "acceptFrom") && `Accepted without a person from a confidence of ${form.acceptFrom} %`].filter(Boolean).join("\n");
  const entries: [string, string | string[] | false | null][] = [
    ["Made from", derived && made[derived.when] + names],
    ["XBRL tags", !notRead && form.xbrl_tags],
    ["Other documents and sections", !notRead && onlyThese(form) && "Not read"],
    ["Sectors", form.sectors.length > 0 && form.sectors.map(isicName).join(", ") + (form.unknownSector ? "; also companies whose sector is not known" : "")],
    ["Countries", form.countries.map((c) => countryName(c)).join(", ")],
    ["Reports under", form.regimes.join(", ")],
    ["Change from last year", isOwn(form, "priorChange") && above(form.priorChange)],
    ["Difference from another source", isOwn(form, "crossSource") && above(form.crossSource)],
    ["Review", review],
  ];
  return entries.filter((e): e is [string, string | string[]] => !!e[1] && e[1].length > 0);
}

/** The fields a yes or no can be made from; `field` is null for a new one. */
export const derivableFrom = (field: FieldDefinition | null, fields: FieldDefinition[]) =>
  fields.filter((f) => f.data_type === "boolean" && !isMade(f) && f.field_id !== field?.field_id);

/** Why the answer of `field` cannot be made from other fields, or null when it can. */
export function derivedBlocked(field: FieldDefinition | null, fields: FieldDefinition[]): string | null {
  if (!derivableFrom(field, fields).length) return "This schema has no other yes or no field.";
  if (!field) return null;
  const others = fields.filter((f) => f.field_id !== field.field_id);
  const maker = others.find((f) => fieldsIn(f.derived_rule).includes(field.field_id) || f.computed_from?.inputs?.includes(field.field_id));
  if (maker) return `${maker.name} is made from this field.`;
  if (field.rules?.length) return "This field has rules. Delete them first.";
  const reader = others.find((f) => f.rules?.some((r) => ruleInputs(r).includes(field.field_id)));
  return reader ? `${reader.name} uses this field in a rule.` : null;
}

/** Why the type of `field` cannot become the form's, or null when it can. */
export function typeBlocked(field: FieldDefinition, form: FieldForm, fields: FieldDefinition[]): string | null {
  const maker = form.data_type !== "boolean" && fields.find((f) => fieldsIn(f.derived_rule).includes(field.field_id));
  return maker ? `${maker.name} is made from this field. Change that field first.` : null;
}
