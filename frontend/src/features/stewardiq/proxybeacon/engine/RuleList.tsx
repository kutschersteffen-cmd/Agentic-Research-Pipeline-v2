import { Icon } from "../../../../components/Icon";
import { Slider } from "../../../../components/ui/Slider";
import { Switch } from "../../../../components/ui/Switch";
import type { IconName } from "../../../../lib/icons";
import type { Rule } from "../votes";
import { GROUPS, GROUP_ICON, RESULT, ruleIcon } from "./labels";
import { groupOf, isOn, isOwn, limitOf, nameOfRule, ruleSentence, scopeLabel, scopeOf, whoLabel, withLimit, type Content, type Ctx } from "./rule";
import { IconButton } from "./ui";

// The rules of the viewed policy in the three groups. A rule is a small card: switch, name, sentence, slider for a single limit, result, person.

type Props = {
  content: Content; ctx: Ctx; query: string; canWrite: boolean;
  onChange: (c: Content) => void; onEdit: (r: Rule) => void; onCopy: (r: Rule) => void; onDelete: (r: Rule) => void;
};

const RESULT_ICON: Record<string, IconName> = { against: "Reject", for: "Approve", refer: "Waiting for you", abstain: "Stopped", withhold: "Stopped" };

export function RuleList({ content, ctx, query, canWrite, onChange, onEdit, onCopy, onDelete }: Props) {
  const rules = content.rules ?? [];
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const text = (r: Rule) => `${nameOfRule(r)} ${whoLabel(r)} ${ruleSentence(r, ctx)}`.toLowerCase();
  const switchRule = (r: Rule, on: boolean) => {
    const { enabled: _was, ...rest } = r;
    onChange({ ...content, rules: rules.map((x) => (x.rule_id === r.rule_id ? (on ? rest : { ...rest, enabled: false }) : x)) });
  };
  const groups = GROUPS.map((g) => ({ ...g, list: rules.filter((r) => groupOf(r, content.positions) === g.id && words.every((w) => text(r).includes(w))).sort((a, b) => Number(isOwn(b)) - Number(isOwn(a))) })).filter((g) => g.list.length > 0);
  if (groups.length === 0) return <p className="pd-quiet">{rules.length === 0 ? "This policy has no rules yet." : "No rule matches."}</p>;
  return (
    <>
      {groups.map((g) => (
        <section key={g.id} className="pe-group" aria-label={g.title}>
          <h3><Icon name={GROUP_ICON[g.id]} />{g.title}<span className="pd-quiet">{g.list.length}</span></h3>
          <div className="pe-rules">
            {g.list.map((r) => {
              const limit = limitOf(r, ctx);
              const on = isOn(r);
              const result = r.result ?? "for";
              return (
                <article key={r.rule_id} className="pe-card pe-rule" data-rule={r.rule_id} data-off={!on || undefined}>
                  <div className="pe-rule-head">
                    <span className="pe-rule-icon"><Icon name={ruleIcon(r.issue_id)} /></span>
                    <Switch on={on} label={`${nameOfRule(r)}: on`} disabled={!canWrite} onChange={(v) => switchRule(r, v)} />
                    <button type="button" className="pe-rule-name" onClick={() => onEdit(r)} disabled={!canWrite} title={canWrite ? `Edit ${nameOfRule(r)}` : undefined}>{nameOfRule(r)}</button>
                    {isOwn(r) && <span className="pe-own">Own</span>}
                    <span className="pe-rule-actions">
                      <IconButton icon="Edit" label={`Edit ${nameOfRule(r)}`} disabled={!canWrite} onClick={() => onEdit(r)} />
                      <IconButton icon="Copy" label={`Copy ${nameOfRule(r)}`} disabled={!canWrite} onClick={() => onCopy(r)} />
                      <IconButton icon="Remove" danger label={`Delete ${nameOfRule(r)}`} disabled={!canWrite} onClick={() => onDelete(r)} />
                    </span>
                  </div>
                  <p className="pe-rule-sentence">{ruleSentence(r, ctx)}</p>
                  {limit && (
                    <Slider name={`${nameOfRule(r)}: limit`} min={limit.min} max={limit.max} step={limit.step} value={limit.value} disabled={!canWrite || !on}
                      onChange={(to) => { const moved = withLimit(r, content.positions, limit, to); onChange({ ...content, positions: moved.positions, rules: rules.map((x) => (x.rule_id === r.rule_id ? moved.rule : x)) }); }} />
                  )}
                  <p className="pe-rule-line">
                    <span data-result={result}><Icon name={RESULT_ICON[result] ?? "Info"} />{RESULT[result] ?? result}</span>
                    <span><Icon name="Person" />{whoLabel(r)}</span>
                    {scopeOf(r) !== "all" && <span><Icon name="Region" />{scopeLabel(r)}</span>}
                  </p>
                </article>
              );
            })}
          </div>
        </section>
      ))}
    </>
  );
}
