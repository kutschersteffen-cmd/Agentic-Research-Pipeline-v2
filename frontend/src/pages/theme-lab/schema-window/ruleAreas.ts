import { randomId } from "../../../lib/randomId";
import type { FieldDefinition, FormulaRule } from "../../../types";
import { typedId, withoutRule, withRule, withTyped, type RuleForm } from "../../../features/transition/workbench/ruleForm";
import type { LimitLine, RuleAreas, RuleLine, RuleRow } from "../../../features/transition/workbench/SchemaRules";
import { ruleIdOf, schemaRules, type SchemaRule } from "../../../lib/fieldRules";
import { formulaInputs, renameFormula } from "../../../lib/formulaSentence";
import { fractionToPercent } from "../../../lib/monitoringLabels";
import { isNumber } from "../../../lib/schemaTemplate";
import type { Draft } from "./draftApi";

const ALL = "all";
const ACROSS = "across";

/** The word of a value without its activity: "Revenue amount" for "Electrolysers: revenue amount". */
const bare = (name: string) => name.replace(/^.*?: /, "").replace(/^./, (c) => c.toUpperCase());
const grouped = <T>(list: T[], keyOf: (item: T) => string): [string, T[]][] => {
  const groups = new Map<string, T[]>();
  for (const item of list) groups.set(keyOf(item), [...(groups.get(keyOf(item)) ?? []), item]);
  return [...groups];
};

/** `form` for another activity: every field it names, with the id of that activity. Null when that activity lacks one of them. */
function translated(form: RuleForm, from: string, to: string, have: Set<string>): RuleForm | null {
  const move = (id: string) => (id ? to + id.slice(from.length) : id);
  const next = { ...form, field: move(form.field), other: move(form.other), parts: form.parts.map(move) };
  return [next.field, next.other, ...next.parts].every((id) => !id || have.has(id)) ? next : null;
}

/** What the view "Rules" shows and stores for a schema with the same values for several activities. A rule that is the same in several
 * activities is one line; it is changed and deleted in all of them. A rule for all is written with the values of the activity that has the
 * most of them, and added to each activity that has the values it names. */
export function ruleAreas(view: Draft, themeId: string): RuleAreas {
  const activities = view.groups[0]?.activities ?? [];
  const prefix = (id: string) => `${themeId}_${id}_`;
  const actOf = (fieldId: string) => activities.find((a) => fieldId.startsWith(prefix(a.activity_id)))?.activity_id ?? "";
  const nameOf = (id: string) => activities.find((a) => a.activity_id === id)?.name ?? "Other values";
  const own = (id: string, fields: FieldDefinition[]) => fields.filter((f) => f.field_id.startsWith(prefix(id)));
  const reference = (area: string, fields: FieldDefinition[]) =>
    area === ALL ? activities.map((a) => a.activity_id).sort((x, y) => own(y, fields).length - own(x, fields).length)[0] : area;
  /** The value without its activity: the same in every activity that has it. */
  const keyOf = (fieldId: string) => (actOf(fieldId) ? fieldId.slice(prefix(actOf(fieldId)).length) : fieldId);
  // A value reads as the window names it ("On the market", not "commercial-stage evidence"), so a rule says what the person switched.
  const label = new Map(view.groups.flatMap((g) => g.activities.flatMap((a) => a.values)).map((v) => [String(v.field_id), String(v.name)]));
  const short = (f: FieldDefinition) => label.get(f.field_id) ?? (actOf(f.field_id) ? bare(f.name) : f.name);
  const long = (f: FieldDefinition) => (actOf(f.field_id) ? `${nameOf(actOf(f.field_id))}: ${short(f)}` : f.name);
  const named = (fields: FieldDefinition[], name: (f: FieldDefinition) => string) => fields.map((f) => ({ ...f, name: name(f) }));

  const placesOf = (r: SchemaRule) => new Set([r.field_id, ...r.reads].map(actOf));
  const isAcross = (r: SchemaRule) => placesOf(r).size > 1;
  /** The rule without its activity; the id of a typed rule ends with it when it was written for all of them. */
  const stemOf = (key: string, act: string) => key.replace(prefix(act), "").replace(new RegExp(`_${act}$`), "");
  const withActivity = (n: number) => (n < activities.length ? `${n} of ${activities.length} activities` : "");
  const differ = (versions: string[]) => {
    const alike = Math.max(...grouped(versions, (v) => v).map(([, same]) => same.length));
    const odd = versions.length - alike;
    return alike === 1 ? `${versions.length} activities differ` : `${odd} of ${versions.length} activities ${odd === 1 ? "differs" : "differ"}`;
  };

  function lines(show: string, fields: FieldDefinition[]): RuleLine[] {
    const say = (name: (f: FieldDefinition) => string) => new Map(schemaRules(named(fields, name)).map((r) => [ruleIdOf(r), r.sentence]));
    const [shortly, fully] = [say(short), say(long)];
    const text = (r: SchemaRule) => shortly.get(ruleIdOf(r))!;
    const rowOf = (members: SchemaRule[], alone = false): RuleRow => {
      const acts = [...new Set(members.map((m) => actOf(m.field_id)))];
      return { rule: members[0], members, sentence: alone ? fully.get(ruleIdOf(members[0]))! : text(members[0]), acts: acts.length,
        appliesTo: acts.length > 1 && acts.length === activities.length ? "All activities" : acts.map(nameOf).join(", ") };
    };
    /** The rule of several activities: stored once, or at the value of each one with the same words. */
    const across = (members: SchemaRule[]): RuleLine => {
      const key = keyOf(members[0].field_id);
      const same = fields.filter((f) => keyOf(f.field_id) === key);
      const sentence = fully.get(ruleIdOf(members[0]))!.replace(same.map(long).join(", "), `${short(same[0])} of ${same.length === activities.length ? "all" : same.length} activities`);
      return { group: ruleIdOf(members[0]), level: members[0].level, sentence, note: "across activities", rows: [{ rule: members[0], members, sentence, acts: 0, appliesTo: "Across activities" }] };
    };
    const together = (rules: SchemaRule[]) => grouped(rules, (r) => `${keyOf(r.field_id)}|${fully.get(ruleIdOf(r))}`).map(([, members]) => across(members));

    const rules = schemaRules(fields);
    const inOne = rules.filter((r) => !isAcross(r) && (show === ALL || actOf(r.field_id) === show));
    const joint = together(rules.filter((r) => isAcross(r) && (show === ALL || placesOf(r).has(show))));
    if (show !== ALL) return [...inOne.map((r) => ({ group: r.level === 1 ? r.field_id : ruleIdOf(r), level: r.level, sentence: text(r), note: "", rows: [rowOf([r])] })), ...joint];

    const line = (group: string, members: SchemaRule[]): RuleLine => {
      const row = rowOf(members, members.length === 1);
      return { group, level: members[0].level, sentence: row.sentence, note: row.acts > 1 ? withActivity(row.acts) : "", rows: [row] };
    };
    const open = (group: string, title: string, members: SchemaRule[], versions: string[]): RuleLine =>
      ({ group, level: members[0].level, sentence: title, note: differ(versions), rows: members.map((m) => rowOf([m], true)) });
    // Level 1 counts values: all limits of a value are compared at once, also with an activity whose value has none.
    const values = grouped(inOne.filter((r) => r.level === 1), (r) => keyOf(r.field_id)).flatMap(([key, members]) => {
      const holders = fields.filter((f) => keyOf(f.field_id) === key);
      const versions = holders.map((f) => members.filter((m) => m.field_id === f.field_id).map(text).join("; "));
      return new Set(versions).size > 1 ? [open(key, short(holders[0]), members, versions)] : grouped(members, text).map(([, same]) => line(key, same));
    });
    const between = grouped(inOne.filter((r) => r.level !== 1), (r) => {
      const stem = stemOf(r.key, actOf(r.field_id));
      return `${keyOf(r.field_id)}|${r.key.startsWith("rule:") && stem === r.key ? text(r) : stem}`;
    }).map(([key, members]) => {
      const versions = members.map(text);
      return new Set(versions).size > 1 ? open(key, short(fields.find((f) => f.field_id === members[0].field_id)!), members, versions) : line(key, members);
    });
    return [...values, ...between, ...joint];
  }

  const priorOf = (f: FieldDefinition) => f.check_config?.prior_change_max === undefined ? 0.5 : f.check_config.prior_change_max;
  function limits(show: string, fields: FieldDefinition[]): { lines: LimitLine[]; without: string[] } {
    const numbers = fields.filter((f) => isNumber(f) && (show === ALL || actOf(f.field_id) === show));
    const said = (f: FieldDefinition, name: string) => `${name} moves by ${priorOf(f) === null ? "any amount" : `at most ${fractionToPercent(priorOf(f)!)} %`} from the year before`;
    const row = (list: FieldDefinition[], name: string) => ({ ids: list.map((f) => f.field_id), name, sentence: said(list[0], name), percent: priorOf(list[0]) === null ? "" : String(fractionToPercent(priorOf(list[0])!)) });
    const all = grouped(numbers, (f) => keyOf(f.field_id));
    return {
      without: all.filter(([, same]) => same.every((f) => priorOf(f) === null)).map(([, same]) => short(same[0])),
      lines: all.filter(([, same]) => same.some((f) => priorOf(f) !== null)).map(([group, same]) => {
        const versions = same.map((f) => said(f, short(f)));
        if (new Set(versions).size > 1) return { group: `limit:${group}`, sentence: short(same[0]), note: differ(versions), rows: same.map((f) => row([f], long(f))) };
        const one = row(same, same.length > 1 || show !== ALL ? short(same[0]) : long(same[0]));
        return { group: `limit:${group}`, sentence: one.sentence, note: same.length > 1 ? withActivity(same.length) : "", rows: [one] };
      }),
    };
  }

  /** `rule` of the activity `from`, for the activity `to`; null when that one lacks a value it names. */
  const movedRule = (rule: FormulaRule, holder: string, from: string, to: string, have: Set<string>) => {
    const move = (id: string) => (id.startsWith(prefix(from)) ? prefix(to) + id.slice(prefix(from).length) : id);
    const next = renameFormula(rule, move);
    return [move(holder), ...formulaInputs(next)].every((id) => have.has(id)) ? { holder: move(holder), rule: next } : null;
  };
  const addedTo = (area: string, written: number, of: number) => {
    if (area === ACROSS) return activities.length ? "Rule added across activities." : "Rule added.";
    const lack = of - written;
    return area === ALL ? `Added to ${written} of ${of} activities.${lack ? ` ${lack === 1 ? "One lacks" : `${lack} lack`} a value.` : ""}` : "Rule added.";
  };
  const savedIn = (n: number) => (n > 1 ? `Saved in ${n} activities. The rule applies from the next test.` : undefined);
  const targets = (area: string) => (area === ALL ? activities.map((a) => a.activity_id) : [area]);

  const options = [{ id: ALL, name: "All activities" }, { id: ACROSS, name: "Across activities" }, ...activities.map((a) => ({ id: a.activity_id, name: a.name }))];
  return {
    // A copied schema has no activities: every rule can name every value.
    options: activities.length ? options : [{ id: ACROSS, name: "All values" }],
    shows: activities.length ? options.filter((o) => o.id !== ACROSS) : [{ id: ALL, name: "All values" }],
    lines, limits,
    // Without the rules across activities: the server refuses a schema whose rules name fields that are not in it.
    fieldsOf: (area, fields) => (area === ACROSS ? named(fields, long)
      : named(own(reference(area, fields), schemaRules(fields).filter(isAcross).reduce((f, r) => withoutRule(f, r), fields)), short)),
    areaOf: ({ rule }) => (isAcross(rule) || !actOf(rule.field_id) ? ACROSS : actOf(rule.field_id)),
    change: (fields, form, { rule: old, members }) => {
      const have = new Set(fields.map((f) => f.field_id));
      let next = { fields, id: "" };
      for (const m of members) {
        const one = m === old ? form : translated(form, prefix(actOf(old.field_id)), prefix(actOf(m.field_id)), have);
        const made = one && withRule(next.fields, one, m, randomId());
        if (made) next = { fields: made.fields, id: m === old ? made.id : next.id };
      }
      return { ...next, said: savedIn(members.length) };
    },
    changeFormula: (fields, holder, rule, { rule: old, members, acts }) => {
      const have = new Set(fields.map((f) => f.field_id));
      const all = withTyped(fields, holder, rule, old);
      let next = all.fields, n = 1;
      for (const m of members.filter((x) => x !== old)) {
        // The copies of a rule across activities stay copies, each at the value of its activity, or leave when it is checked at another value now.
        const one = acts > 0 ? movedRule(rule, holder, actOf(old.field_id), actOf(m.field_id), have) : holder === old.field_id ? { holder: m.field_id, rule } : null;
        if (!one && acts > 0) continue;
        next = one ? withTyped(next, one.holder, { ...one.rule, rule_id: typedId(m, "") }, m).fields : withoutRule(next, m);
        n += 1;
      }
      return { fields: next, id: all.id, said: savedIn(acts > 0 ? n : 1) };
    },
    remove: (fields, members) => members.reduce((f, m) => withoutRule(f, m), fields),
    add: (area, fields, form) => {
      if (area === ACROSS) return { ...withRule(fields, form, null, randomId()), said: addedTo(area, 1, 1) };
      const from = reference(area, fields);
      const have = new Set(fields.map((f) => f.field_id));
      const stem = randomId();
      let next = { fields, id: "" }, n = 0;
      for (const id of targets(area)) {
        const one = id === from ? form : translated(form, prefix(from), prefix(id), have);
        if (one) { next = withRule(next.fields, one, null, `${stem}_${id}`); n += 1; }
      }
      return { ...next, said: addedTo(area, n, targets(area).length) };
    },
    addFormula: (area, fields, holder, rule) => {
      if (area === ACROSS) return { ...withTyped(fields, holder, rule, null), said: addedTo(area, 1, 1) };
      const have = new Set(fields.map((f) => f.field_id));
      let next = { fields, id: "" }, n = 0;
      for (const id of targets(area)) {
        const one = movedRule(rule, holder, reference(area, fields), id, have);
        if (one) { next = withTyped(next.fields, one.holder, { ...one.rule, rule_id: `${rule.rule_id}_${id}` }, null); n += 1; }
      }
      return { ...next, said: addedTo(area, n, targets(area).length) };
    },
    setLimit: (fields, ids, max) => fields.map((f) => (ids.includes(f.field_id) ? { ...f, check_config: { ...f.check_config, prior_change_max: max } as FieldDefinition["check_config"] } : f)),
  };
}
