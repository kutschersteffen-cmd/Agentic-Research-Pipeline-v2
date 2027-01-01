import { isNumber, needsMeasure, type Kind, type Whose } from "../../../lib/schemaTemplate";
import type { FieldDefinition } from "../../../types";
import type { FieldForm } from "./fieldForm";

// What exactly a field means, without React: the entries of the template that say it, and the sentence that sums them up.

export const WHOSE: [Whose, string, string][] = [
  ["company", "The whole company", "the group total"],
  ["part", "A part of it", "one business, country or site"],
  ["either", "Either", "the answer says which one it is"],
];
export const KINDS: [Kind, string, string][] = [
  ["actual", "Actual", "what the company reached or spent"],
  ["base_year", "Base year", "the earlier year a target starts from"],
  ["target", "Target", "everything planned, also a cut by 42 %"],
  ["change", "Change", "more or less than an earlier year"],
  ["either", "Either", "reached or planned, the entry says which one it is"],
];

export interface Meaning {
  whose: Whose | null; part: string; part_words: string[]; value_kind: Kind | null; measured_against: string; does_not_count: string; group: string; unit_as_printed: boolean;
}
type Meant = Pick<FieldDefinition, "whose" | "part" | "part_words" | "value_kind" | "measured_against" | "does_not_count" | "group" | "unit_as_printed">;

export const meaningOf = (field: Meant): Meaning => ({
  whose: field.whose ?? null, part: field.part ?? "", part_words: field.part_words ?? [], value_kind: field.value_kind ?? null, measured_against: field.measured_against ?? "",
  does_not_count: field.does_not_count ?? "", group: field.group ?? "", unit_as_printed: !!field.unit_as_printed,
});

/** What the form changes on `field`: nothing when it was not touched, and only entries that fit the rest of the form. */
export function changedMeaning(field: FieldDefinition, form: Meaning & { data_type: FieldForm["data_type"] }): Meant {
  if (form.data_type === field.data_type && JSON.stringify(meaningOf(field)) === JSON.stringify(meaningOf({ ...form }))) return {};
  const text = (typed: string) => typed.trim() || null;
  const part = form.whose === "part";
  const number = !!form.data_type && isNumber({ data_type: form.data_type });
  return {
    whose: form.whose, part: part ? text(form.part) : null, part_words: part ? form.part_words : [], value_kind: number ? form.value_kind : null,
    measured_against: number ? text(form.measured_against) : null, does_not_count: text(form.does_not_count), group: text(form.group), unit_as_printed: form.data_type === "number" && form.unit_as_printed,
  };
}

/** The meaning as one sentence, or null while something is open. `item`: the kind of thing the field describes, such as a bond. */
export function readAs(form: Pick<FieldForm, "data_type" | "unit"> & Meaning, item: string | null): string | null {
  if (!form.data_type) return null;
  const asked = { ...form, data_type: form.data_type };
  const company = form.whose === "either" ? "the whole company or a part of it" : form.whose === "part" ? form.part.trim() : form.whose && "the whole company";
  const whom = item ? `one ${item.toLowerCase()}` : company;
  const against = form.measured_against.trim();
  if (!whom || (isNumber(asked) && !form.value_kind) || (needsMeasure(asked) && !against)) return null;
  if (!isNumber(asked)) return `an answer about ${whom}.`;
  const measure = form.value_kind === "change" ? "against" : form.data_type === "percentage" ? "in percent of" : "for each";
  const by = needsMeasure(asked) ? `, ${measure} ${against}` : "";
  return `${{ actual: "the actual value", base_year: "the value of the base year", target: "the planned value", change: "the change", either: "the value, reached or planned," }[form.value_kind!]} of ${whom}${by}.`;
}

/** The fields under the name of their group, in the order in which the groups first appear; the ones without a group last, under "". */
export function groupsOf(fields: FieldDefinition[]): [string, FieldDefinition[]][] {
  const groups = new Map<string, FieldDefinition[]>();
  for (const f of fields) groups.set(f.group ?? "", [...(groups.get(f.group ?? "") ?? []), f]);
  return [...groups].sort(([a], [b]) => Number(!a) - Number(!b));
}
