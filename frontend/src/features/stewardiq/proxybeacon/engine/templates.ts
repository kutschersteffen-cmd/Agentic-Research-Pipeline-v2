import type { IconName } from "../../../../lib/icons";
import type { Condition, Position, Rule } from "../votes";
import type { GroupId } from "./labels";
import { ownId, ownPosition, withWho } from "./rule";

// The eight templates of a new rule (spec proxy-desk-rules-builder, "Texts"): all own rules with the result `against`.

type Template = { name: string; fires_if: Condition; who: string; reason: string; group: GroupId };

const leaf = (fact: string, op: string, value?: unknown): Condition => (value === undefined ? { fact, op } : { fact, op, value });

export const TEMPLATES: Template[] = [
  { name: "Environmental controversy: responsible person", fires_if: leaf("environmental_severity", ">=", 4), who: "resp:environment:chair", group: "accountability",
    reason: "Severe environmental controversy. The director responsible for environmental matters is held accountable." },
  { name: "Social controversy: responsible person", fires_if: leaf("social_severity", ">=", 4), who: "resp:social:chair", group: "accountability",
    reason: "Severe social controversy. The director responsible for social matters is held accountable." },
  { name: "Missed engagement commitments", fires_if: leaf("missed_commitments", ">=", 1), who: "resp:environment:chair", group: "accountability",
    reason: "The company missed a commitment made in our engagement." },
  { name: "Escalation reaches the responsible person", fires_if: leaf("engagement_escalating", "==", true), who: "resp:environment:chair", group: "accountability",
    reason: "The engagement has reached the vote-against stage." },
  { name: "Repeat breach: nomination committee chair", fires_if: leaf("repeat_years_against", ">=", 2), who: "role:nomination_committee_chair", group: "accountability",
    reason: "The same guideline was breached two years in a row." },
  { name: "Weak financial controls", fires_if: leaf("material_weakness", "==", true), who: "resp:audit:chair", group: "pay",
    reason: "The audit committee chair answers for weak financial controls." },
  { name: "No climate target: responsible person", fires_if: { all: [leaf("high_emitter", "==", true), leaf("net_zero_target", "==", false)] }, who: "resp:environment:chair", group: "accountability",
    reason: "A high emitter without a net-zero target." },
  { name: "Pay criticism ignored", fires_if: { all: [leaf("prior_say_on_pay_dissent_pct", ">", 20), leaf("dissent_addressed", "==", false)] }, who: "role:compensation_committee_chair", group: "pay",
    reason: "More than 20% voted against and the company did not respond." },
];

/** A blank own rule: one condition a person changes, for every director. */
const ICON: Record<string, IconName> = {
  "Environmental controversy: responsible person": "ESG", "Social controversy: responsible person": "Team", "Missed engagement commitments": "Engagement",
  "Escalation reaches the responsible person": "Escalation", "Repeat breach: nomination committee chair": "History", "Weak financial controls": "Auditor",
  "No climate target: responsible person": "Target", "Pay criticism ignored": "Finance",
};
export const templateIcon = (name: string): IconName => ICON[name] ?? "Rule";

export const BLANK: Template = { name: "New rule", fires_if: leaf("attendance_pct", "<", 75), who: "every", group: "board", reason: "" };

/** The own rule of a template and the position it stands on. `taken` are the rule ids and position ids in use. */
export function ruleFromTemplate(t: Template, taken: string[], name = t.name): { rule: Rule; position: Position } {
  const base: Rule = {
    rule_id: ownId(name, taken), issue_id: "", level: "house", kinds: ["director_election"], fires_if: t.fires_if, result: "against", on_missing: "refer", rationale: t.reason, name,
  };
  const rule = withWho({ ...base, issue_id: base.rule_id }, t.who);
  return { rule, position: ownPosition(rule, t.group) };
}
