import { randomId } from "../../../lib/randomId";
import type { FieldDefinition } from "../../../types";
import { formOfRule, withoutRule, withRule, type RuleForm } from "../../../features/transition/workbench/ruleForm";
import type { LimitRow, RuleAreas, RuleRow } from "../../../features/transition/workbench/SchemaRules";
import type { SchemaRule } from "../../../lib/fieldRules";
import { plausibilityOf } from "../../../lib/schemaTemplate";
import type { Draft } from "./draftApi";

const ALL = "all";
const ACROSS = "across";
const capital = (text: string) => text.replace(/^./, (c) => c.toUpperCase());
const differ = (n: number) => `${n} activities differ`;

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
  const actOf = (fieldId: string) => activities.find((a) => fieldId.startsWith(prefix(a.activity_id)))?.activity_id ?? "";
  /** The text of a rule or value without the activity: the same in every activity that has it. */
  const plain = (text: string) => capital(activities.reduce((t, a) => t.split(`${a.name}: `).join("").split(prefix(a.activity_id)).join(""), text));
  const places = (r: SchemaRule) => new Set([r.field_id, ...r.reads].map(actOf));
  const holder = (r: SchemaRule) => plain(r.field_id);
  /** Only the rules that read one value of the rule's own activity can be written for all activities at once. */
  const joinable = (r: SchemaRule, fields: FieldDefinition[]) => places(r).size === 1 && formOfRule(r, fields)?.kind !== "formula";
  const sameKey = (r: SchemaRule) => `${holder(r)}|${plain(r.key.startsWith("rule:") ? r.sentence : r.key)}`;
  return {
    options: [{ id: ALL, name: "All activities" }, { id: ACROSS, name: "Across activities" }, ...activities.map((a) => ({ id: a.activity_id, name: a.name }))],
    shows: [{ id: ALL, name: "All activities" }, ...activities.map((a) => ({ id: a.activity_id, name: a.name }))],
    fieldsOf: (area, fields) => area === ACROSS ? fields : own(reference(area, fields), fields).map((f) => ({ ...f, name: label.get(f.field_id) ?? (area === ALL ? bare(f.name) : f.name) })),
    appliesTo: (rule) => (places(rule).size > 1 ? "Across activities" : activities.find((a) => a.activity_id === actOf(rule.field_id))?.name ?? ""),
    rows: (show, rules, fields) => {
      const one = (r: SchemaRule, members: SchemaRule[], group: string, note = ""): RuleRow => ({ rule: r, members, group, note, sentence: r.sentence });
      if (show !== ALL) return rules.filter((r) => places(r).size === 1 && actOf(r.field_id) === show).map((r) => one(r, [r], r.field_id + r.key));
      const groups = new Map<string, SchemaRule[]>();
      for (const r of rules) {
        const group = joinable(r, fields) ? sameKey(r) : r.field_id + r.key;
        groups.set(group, [...(groups.get(group) ?? []), r]);
      }
      return [...groups].flatMap(([group, members]) => {
        const versions = new Map<string, SchemaRule[]>();
        for (const m of members) versions.set(plain(m.sentence), [...(versions.get(plain(m.sentence)) ?? []), m]);
        if (members.length === 1) return [one(members[0], members, group)];
        if (versions.size === 1) return [{ ...one(members[0], members, group), sentence: plain(members[0].sentence) }];
        // Rules that read the same are one row; every other one stands by itself, with its activity.
        return [...versions].flatMap(([sentence, same]) => same.length > 1
          ? [{ ...one(same[0], same, group, `${same.length} of ${members.length} activities`), sentence }]
          : [one(same[0], same, group, versions.size === members.length ? differ(members.length) : "differs from the others")]);
      });
    },
    limits: (show, fields) => {
      const all = plausibilityOf(fields).map((l) => ({ ...l, activity: actOf(l.field_id) }));
      const listed = show === ALL ? all : all.filter((l) => l.activity === show);
      if (show !== ALL) return listed.map((l): LimitRow => ({ ...l, group: l.field_id, note: "" }));
      const byValue = new Map<string, typeof all>();
      for (const l of listed) byValue.set(plain(l.field_id), [...(byValue.get(plain(l.field_id)) ?? []), l]);
      return [...byValue].flatMap(([group, members]) => {
        const same = new Set(members.map((m) => plain(m.sentences.join(" ")))).size === 1;
        if (members.length === 1 || !same) return members.map((m): LimitRow => ({ ...m, group, note: members.length > 1 ? differ(members.length) : "" }));
        return [{ ...members[0], name: plain(members[0].name), sentences: members[0].sentences.map(plain), group, note: "" }];
      });
    },
    change: (fields, form, old, members) => {
      const have = new Set(fields.map((f) => f.field_id));
      let next = { fields, id: "" };
      for (const m of members) {
        const one = m === old ? form : translated(form, prefix(actOf(old.field_id)), prefix(actOf(m.field_id)), have);
        const made = one && withRule(next.fields, one, m, randomId());
        if (made) next = { fields: made.fields, id: m === old ? made.id : next.id };
      }
      return { ...next, said: members.length > 1 ? `Saved in ${members.length} activities. The rule applies from the next test.` : undefined };
    },
    remove: (fields, members) => members.reduce((f, m) => withoutRule(f, m), fields),
    add: (area, fields, form) => {
      if (area === ACROSS) { const next = withRule(fields, form, null, randomId()); return { ...next, said: "Rule added across activities." }; }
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
