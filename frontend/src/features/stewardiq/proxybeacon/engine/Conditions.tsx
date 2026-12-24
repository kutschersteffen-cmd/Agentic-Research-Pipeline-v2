import { useMemo } from "react";
import { Icon } from "../../../../components/Icon";
import type { Leaf, Rule } from "../votes";
import { CRITERION_GROUPS, OP_WORDS, criterionName, rangeOf, type CriterionRow } from "./labels";
import { boolOn, isDeep, isSub, kindOf, limitValueOf, paramPath, rowOf, conditionText, type Ctx, type Slot, type SlotItem } from "./rule";
import { Choice, IconButton } from "./ui";

// The list of conditions of one part of a rule (`Only if`, `If`, `Unless`). Conditions nest one group deep; anything deeper is
// shown as a sentence and kept as it is.

type Props = {
  slot: Slot; onChange: (s: Slot) => void; ctx: Ctx; rule: Rule; criteria: CriterionRow[]; addLabel: string; label: string;
  onParam: (path: string, value: number) => void; onNewCriterion: (done: (key: string, type: string) => void) => void;
};

const NUMBER_OPS = ["<", "<=", ">", ">="];

function blankLeaf(row: { type: string; unit?: string | null } | undefined, key: string): Leaf {
  if (row?.type === "number") return { fact: key, op: ">", value: rangeOf(row, 0)[0] };
  return { fact: key, op: "==", value: true };
}

/** A criterion as a leaf the form shows: yes or no, or a number. Text criteria are shown as sentences. */
const editable = (l: Leaf, ctx: Ctx): boolean => {
  const kind = kindOf(ctx, l.fact);
  if (kind === "bool") return l.op === "is_not_true" || ((l.op === "==" || l.op === "!=") && typeof l.value === "boolean");
  return kind === "number" && (NUMBER_OPS.includes(l.op) || l.op === "==" || l.op === "!=");
};


export function Conditions({ slot, onChange, ctx, rule, criteria, addLabel, label, onParam, onNewCriterion }: Props) {
  const options = useMemo(() => {
    const groups = new Map<string, CriterionRow[]>();
    for (const r of criteria.filter((c) => c.type !== "text")) groups.set(r.group, [...(groups.get(r.group) ?? []), r]);
    return CRITERION_GROUPS.filter((g) => groups.has(g)).map((g) => [g, groups.get(g) ?? []] as const);
  }, [criteria]);
  const setItem = (i: number, item: SlotItem | null) => onChange({ ...slot, items: item === null ? slot.items.filter((_, j) => j !== i) : slot.items.map((x, j) => (j === i ? item : x)) });
  const add = () => { const row = criteria.find((c) => c.type !== "text" && c.group === "Board") ?? criteria[0]; onChange({ ...slot, items: [...slot.items, blankLeaf(row, row?.key ?? "attendance_pct")] }); };
  const leafProps = { ctx, rule, options, onParam, onNewCriterion };
  return (
    <div className="pe-conds" role="group" aria-label={label}>
      {slot.items.length > 1 && <Choice label={`${label}: how the conditions combine`} value={slot.join} options={[["all", "All apply"], ["any", "At least one applies"]]} onChange={(join) => onChange({ ...slot, join })} />}
      {slot.items.length === 0 && label === "If" && <p className="pd-quiet">No condition: the rule always applies.</p>}
      {slot.items.map((item, i) => {
        if (isDeep(item)) return <p key={i} className="pe-sentence">{conditionText(item.deep, ctx, rule)} <span className="pd-quiet">Shown as a sentence, it is too deep to edit.</span></p>;
        if (isSub(item)) {
          return (
            <div key={i} className="pe-sub">
              {item.leaves.length > 1 && <Choice label={`${label}: how the group combines`} value={item.join} options={[["all", "All apply"], ["any", "At least one applies"]]} onChange={(join) => setItem(i, { ...item, join })} />}
              {item.leaves.map((l, j) => (
                <LeafRow key={j} leaf={l} {...leafProps} onChange={(n) => setItem(i, { ...item, leaves: item.leaves.map((x, k) => (k === j ? n : x)) })} onRemove={() => setItem(i, { ...item, leaves: item.leaves.filter((_, k) => k !== j) })} />
              ))}
            </div>
          );
        }
        return <LeafRow key={i} leaf={item} {...leafProps} onChange={(n) => setItem(i, n)} onRemove={() => setItem(i, null)} />;
      })}
      <button type="button" className="pe-add" onClick={add}><Icon name="Add" />{addLabel}</button>
    </div>
  );
}

type RowProps = { leaf: Leaf; onChange: (l: Leaf) => void; onRemove: () => void } & Pick<Props, "ctx" | "rule" | "onParam" | "onNewCriterion"> & { options: (readonly [string, CriterionRow[]])[] };

function LeafRow({ leaf, onChange, onRemove, ctx, rule, options, onParam, onNewCriterion }: RowProps) {
  const row = rowOf(ctx, leaf.fact);
  const kind = kindOf(ctx, leaf.fact);
  const known = options.some(([, rows]) => rows.some((r) => r.key === leaf.fact));
  const pick = (key: string) => {
    if (key === "+") return onNewCriterion((k, type) => onChange(blankLeaf({ type }, k)));
    const next = options.flatMap(([, rows]) => rows).find((r) => r.key === key);
    onChange(blankLeaf(next, key));
  };
  const numbers = options.flatMap(([, rows]) => rows).filter((r) => r.type === "number" && r.key !== leaf.fact && r.level === (row?.level ?? "company"));
  const value = leaf.value;
  const ref = value != null && typeof value === "object" && "fact" in value ? String((value as { fact: string }).fact) : null;
  const param = paramPath(leaf);
  const shown = param !== null ? limitValueOf(ctx, rule, leaf) : typeof value === "number" ? value : 0;
  return (
    <div className="pe-leaf">
      <div className="pe-leaf-head">
        <select aria-label="Criterion" value={leaf.fact} onChange={(e) => pick(e.target.value)}>
          {!known && <option value={leaf.fact}>{criterionName(leaf.fact, row)}</option>}
          {options.map(([g, rows]) => <optgroup key={g} label={g}>{rows.map((r) => <option key={r.key} value={r.key}>{criterionName(r.key, r)}</option>)}</optgroup>)}
          <option value="+">+ New criterion…</option>
        </select>
        <IconButton icon="Remove" label="Remove condition" danger onClick={onRemove} />
      </div>
      {!editable(leaf, ctx) ? <p className="pe-sentence">{conditionText(leaf, ctx, rule)} <span className="pd-quiet">Shown as a sentence.</span></p> : kind === "bool" ? (
        <Choice label="Value" value={boolOn(leaf)} options={[[true, "Is true"], [false, "Is not true"]]} onChange={(on) => onChange({ fact: leaf.fact, op: "==", value: on })} />
      ) : (
        <div className="pe-leaf-value">
          <select aria-label="Comparison" value={leaf.op} onChange={(e) => onChange({ ...leaf, op: e.target.value })}>
            {[...new Set([...NUMBER_OPS, leaf.op])].map((o) => <option key={o} value={o}>{OP_WORDS[o] ?? o}</option>)}
          </select>
          {ref !== null ? (
            <select aria-label="Compared criterion" value={ref} onChange={(e) => onChange({ ...leaf, value: { fact: e.target.value } })}>
              {!numbers.some((r) => r.key === ref) && <option value={ref}>{criterionName(ref, rowOf(ctx, ref))}</option>}
              {numbers.map((r) => <option key={r.key} value={r.key}>{criterionName(r.key, r)}</option>)}
            </select>
          ) : (
            <input type="number" aria-label="Value" step={rangeOf(row, shown ?? 0)[2]} value={shown ?? ""} onChange={(e) => { if (e.target.value === "") return; const n = Number(e.target.value); if (param !== null) onParam(param, n); else onChange({ ...leaf, value: n }); }} />
          )}
          {param === null && (ref !== null
            ? <button type="button" className="link-button" onClick={() => onChange({ ...leaf, value: rangeOf(row, 0)[0] })}>Use a fixed value</button>
            : numbers[0] && <button type="button" className="link-button" onClick={() => onChange({ ...leaf, value: { fact: numbers[0].key } })}>Compare with a criterion</button>)}
          {param !== null && <span className="pd-quiet">Limit of the policy</span>}
          {row?.unit && ref === null && <span className="pd-quiet">{row.unit}</span>}
        </div>
      )}
    </div>
  );
}
