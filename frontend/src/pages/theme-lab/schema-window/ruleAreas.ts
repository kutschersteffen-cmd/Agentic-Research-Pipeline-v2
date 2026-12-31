import { randomId } from "../../../lib/randomId";
import type { FieldDefinition } from "../../../types";
import { withRule, type RuleForm } from "../../../features/transition/workbench/ruleForm";
import type { RuleAreas } from "../../../features/transition/workbench/SchemaRules";
import type { Draft } from "./draftApi";

const ALL = "all";

/** The word of a value without its activity: "Revenue amount" for "Electrolysers: revenue amount". */
const bare = (name: string) => name.replace(/^.*?: /, "").replace(/^./, (c) => c.toUpperCase());

/** `form` for another activity: every field it names, with the id of that activity. Null when that activity lacks one of them. */
function translated(form: RuleForm, from: string, to: string, have: Set<string>): RuleForm | null {
  const move = (id: string) => (id ? to + id.slice(from.length) : id);
  const next = { ...form, field: move(form.field), other: move(form.other), parts: form.parts.map(move) };
  return [next.field, next.other, ...next.parts].every((id) => !id || have.has(id)) ? next : null;
}

/** "Applies to" of a new rule: all activities of the theme, or one. A rule for all is written with the values of the activity that has the
 * most of them, and added to each activity that has the values it names. */
export function ruleAreas(view: Draft, themeId: string): RuleAreas {
  const activities = view.groups[0]?.activities ?? [];
  const prefix = (id: string) => `${themeId}_${id}_`;
  const own = (id: string, fields: FieldDefinition[]) => fields.filter((f) => f.field_id.startsWith(prefix(id)));
  const reference = (area: string, fields: FieldDefinition[]) =>
    area === ALL ? activities.map((a) => a.activity_id).sort((x, y) => own(y, fields).length - own(x, fields).length)[0] : area;
  // A value reads as the window names it ("On the market", not "commercial-stage evidence"), so a rule says what the person switched.
  const label = new Map(view.groups.flatMap((g) => g.activities.flatMap((a) => a.values)).map((v) => [String(v.field_id), String(v.name)]));
  return {
    options: [{ id: ALL, name: "All activities" }, ...activities.map((a) => ({ id: a.activity_id, name: a.name }))],
    fieldsOf: (area, fields) => own(reference(area, fields), fields).map((f) => ({ ...f, name: label.get(f.field_id) ?? (area === ALL ? bare(f.name) : f.name) })),
    add: (area, fields, form) => {
      const from = reference(area, fields);
      const have = new Set(fields.map((f) => f.field_id));
      const forms = (area === ALL ? activities.map((a) => a.activity_id) : [area]).map((id) => (id === from ? form : translated(form, prefix(from), prefix(id), have)));
      let next = { fields, id: "" };
      for (const one of forms) if (one) next = withRule(next.fields, one, null, randomId());
      const lack = forms.filter((f) => !f).length;
      const lacking = lack ? ` ${lack === 1 ? "One lacks" : `${lack} lack`} a value.` : "";
      return { ...next, said: area === ALL ? `Added to ${forms.length - lack} of ${forms.length} activities.${lacking}` : "Rule added." };
    },
  };
}
