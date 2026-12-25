import { useMemo, useState } from "react";
import { Icon } from "../../../../components/Icon";
import { Modal } from "../../../../components/ui/Modal";
import { Select } from "../../../../components/ui/Select";
import type { ResearchedMeeting } from "../reviews";
import type { Position, Rule } from "../votes";
import { Conditions } from "./Conditions";
import { FALLBACK, GROUPS, RESULT, type CriterionRow, type GroupId } from "./labels";
import { RuleTest } from "./RuleTest";
import {
  SCOPES, WHO, clone, groupOf, isOwn, nameOfRule, ownId, restOfWhen, ruleSentence, scopeOf, slotCondition, toSlot, whoOf, withOnlyIf, withParam, withScope, withWho,
  type Ctx, type Scope, type Slot,
} from "./rule";
import { Labelled } from "./ui";

// The rule editor: the form on the left, what the rule does on real meetings on the right (spec proxy-desk-rules-builder, slice 5).

type Props = {
  rule: Rule; isNew: boolean; positions: Position[]; criteria: CriterionRow[]; meetings: ResearchedMeeting[]; taken: string[];
  onApply: (rule: Rule, positions: Position[], group: GroupId) => void; onClose: () => void; onNewCriterion: (done: (key: string, type: string) => void) => void;
};

const csv = (list: string[] | undefined) => (list ?? []).join(", ");
const fromCsv = (text: string) => text.split(",").map((x) => x.trim()).filter(Boolean);
const UNKNOWN = ["refer", "nomination_committee_chair", "board_chair"];
const NOT_UP = [...UNKNOWN, "next_election"];

export function RuleEditor({ rule: first, isNew, positions: firstPositions, criteria, meetings, taken, onApply, onClose, onNewCriterion }: Props) {
  const [rule, setRule] = useState<Rule>(() => clone(first));
  const [positions, setPositions] = useState<Position[]>(firstPositions);
  const [group, setGroup] = useState<GroupId>(() => groupOf(first, firstPositions));
  const [name, setName] = useState(() => nameOfRule(first));
  const [touched, setTouched] = useState(isNew);
  const [scopeText, setScopeText] = useState(() => csv(first.markets ?? first.sectors));
  const [scope, setScope] = useState<Scope>(() => scopeOf(first)); // kept here: "Chosen markets" with no market yet is still what the person chose
  const ctx = useMemo<Ctx>(() => ({ rows: new Map(criteria.map((r) => [r.key, r])), positions }), [criteria, positions]);
  const set = (patch: Partial<Rule>) => setRule((r) => ({ ...r, ...patch }));
  const setCondition = (key: "fires_if" | "unless", slot: Slot) => setRule((r) => {
    const { [key]: _old, ...rest } = r;
    const cond = slotCondition(slot);
    return cond ? { ...rest, [key]: cond } : rest;
  });
  const onParam = (path: string, value: number) => setPositions((ps) => ps.map((p) => (p.issue_id === rule.issue_id ? withParam(p, path, value) : p)));
  const who = whoOf(rule);
  const responsible = rule.responsible;
  const own = isOwn(rule) || isNew;
  const shown = touched ? { ...rule, name: name.trim() || rule.name } : rule;
  const apply = () => {
    let done: Rule = touched && name.trim() ? { ...rule, name: name.trim() } : rule;
    // A position needs a reason; an own rule without one gets its sentence, so a rule can be added with no more than a condition.
    if (own && !done.rationale?.trim()) done = { ...done, rationale: `${ruleSentence(done, ctx)}.` };
    let list = positions;
    if (isNew) {
      const id = ownId(name.trim() || "rule", taken);
      done = { ...done, rule_id: id, issue_id: id };
      list = [...positions.filter((p) => p.issue_id !== rule.issue_id), { ...(positions.find((p) => p.issue_id === rule.issue_id) as Position), issue_id: id, action: done.result ?? "against", vote_target: done.kinds[0] ?? "director_election", rationale: done.rationale ?? "" }];
    }
    onApply(done, list, group);
  };
  const shownPositions = isNew ? positions.map((p) => (p.issue_id === rule.issue_id ? { ...p, group } : p)) : positions;

  return (
    <Modal title={isNew ? "New rule" : "Edit rule"} onClose={onClose} foot={(
      <>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
        <button type="button" disabled={!name.trim()} onClick={apply}><Icon name="Approve" />{isNew ? "Add rule" : "Apply"}</button>
      </>
    )}>
      <div className="pe-editor">
        <div className="pe-form">
          <Labelled label="Name" wide><input type="text" aria-label="Rule name" maxLength={80} value={name} onChange={(e) => { setName(e.target.value); setTouched(true); }} /></Labelled>
          <section aria-label="Only if"><h4><Icon name="Settings" />Only if</h4>
            <Conditions label="Only if" slot={restOfWhen(rule)} onChange={(slot) => setRule((r) => withOnlyIf(r, slot))} ctx={ctx} rule={rule} criteria={criteria} addLabel="Add condition" onParam={onParam} onNewCriterion={onNewCriterion} />
          </section>
          <section aria-label="If"><h4><Icon name="Rule" />If</h4>
            <Conditions label="If" slot={toSlot(rule.fires_if)} onChange={(slot) => setCondition("fires_if", slot)} ctx={ctx} rule={rule} criteria={criteria} addLabel="Add condition" onParam={onParam} onNewCriterion={onNewCriterion} />
          </section>
          <section aria-label="Unless"><h4><Icon name="Exception" />Unless</h4>
            <Conditions label="Unless" slot={toSlot(rule.unless)} onChange={(slot) => setCondition("unless", slot)} ctx={ctx} rule={rule} criteria={criteria} addLabel="Add exception" onParam={onParam} onNewCriterion={onNewCriterion} />
          </section>
          <div className="pe-pair">
            <Labelled label="Then">
              <Select name="Result" value={rule.result ?? "against"} onChange={(result) => set({ result })} options={Object.entries(RESULT).map(([k, l]) => ({ value: k, label: l, disabled: k === "for" && !!responsible }))} />
            </Labelled>
            <Labelled label="For whom">
              <Select name="For whom" value={who ?? "other"} onChange={(id) => setRule((r) => withWho(r, id))}
                options={[...(who === null ? [{ value: "other", label: rule.kinds.join(", ").replaceAll("_", " ") }] : []), ...WHO.map((w) => ({ value: w.id, label: w.label, group: w.group }))]} />
            </Labelled>
            {responsible && (
              <>
                <Labelled label="If no committee is named">
                  <Select name="If no committee is named" value={responsible.if_unknown ?? "refer"} onChange={(if_unknown) => set({ responsible: { ...responsible, if_unknown } })} options={UNKNOWN.map((k) => ({ value: k, label: FALLBACK[k] }))} />
                </Labelled>
                <Labelled label="If the person is not up for election">
                  <Select name="If the person is not up for election" value={responsible.if_not_up ?? "nomination_committee_chair"} onChange={(if_not_up) => set({ responsible: { ...responsible, if_not_up } })} options={NOT_UP.map((k) => ({ value: k, label: FALLBACK[k] }))} />
                </Labelled>
              </>
            )}
            <Labelled label="Applies to">
              <Select name="Applies to" value={scope} onChange={(s) => { setScope(s); setRule((r) => withScope(r, s, s === "markets" || s === "sectors" ? fromCsv(scopeText) : [])); }} options={SCOPES.map(([k, l]) => ({ value: k, label: l }))} />
            </Labelled>
            {(scope === "markets" || scope === "sectors") && (
              <Labelled label={scope === "markets" ? "Markets, separated by commas" : "Sectors, separated by commas"}>
                <input type="text" aria-label={scope === "markets" ? "Markets" : "Sectors"} value={scopeText} onChange={(e) => { setScopeText(e.target.value); setRule((r) => withScope(r, scope, fromCsv(e.target.value))); }} />
              </Labelled>
            )}
            {own && (
              <Labelled label="Group">
                <Select name="Group" value={group} onChange={setGroup} options={GROUPS.map((g) => ({ value: g.id, label: g.title }))} />
              </Labelled>
            )}
          </div>
          <Labelled label="Reason shown with the recommendation" wide>
            <textarea aria-label="Reason" rows={2} value={rule.rationale ?? ""} onChange={(e) => set({ rationale: e.target.value })} />
          </Labelled>
        </div>
        <div className="pe-side">
          <h4><Icon name="Watch" />What the rule does</h4>
          {meetings.length > 0 ? <RuleTest rule={shown} positions={shownPositions} rows={criteria} meetings={meetings} ctx={ctx} /> : <p className="pd-quiet">No meeting has finished research, so there is nothing to try the rule on.</p>}
        </div>
      </div>
    </Modal>
  );
}
