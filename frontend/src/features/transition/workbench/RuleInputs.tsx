import { useId } from "react";
import { StepTabs } from "../../../components/StepTabs";
import { unitOf } from "../../../lib/fieldRules";
import type { FieldDefinition } from "../../../types";
import { keepFocusInGroup } from "./useKeepFocus";
import { choices, KIND_NAMES, newRuleForm, type Choice, type RuleForm, type RuleKind } from "./ruleForm";

const TABS = (Object.entries(KIND_NAMES) as [RuleKind, string][]).map(([id, label]) => ({ id, label }));

/** A field picker. Each line names the field's unit, or why the field cannot be chosen. */
function FieldPicker({ label, value, from, onChange }: {
  label: string; value: string; from: Choice[]; onChange: (id: string) => void;
}) {
  return (
    <label><span className="swb-label">{label}</span>
      <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="" disabled>Choose a field</option>
        {from.map((c) => <option key={c.id} value={c.id} disabled={c.disabled}>{c.note ? `${c.name} · ${c.note}` : c.name}</option>)}
      </select>
    </label>
  );
}

const NumberInput = ({ label, unit, value, onChange }: { label: string; unit: string; value: string; onChange: (value: string) => void }) => (
  <label><span className="swb-label">{label}{unit && ` (${unit})`}</span>
    <input type="number" step="any" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} /></label>
);

/** The inputs of one kind of rule; with `pickKind` also the four kinds. */
export function RuleInputs({ form, fields, pickKind, onForm }: {
  form: RuleForm; fields: FieldDefinition[]; pickKind: boolean; onForm: (form: RuleForm) => void;
}) {
  const set = (patch: Partial<RuleForm>) => onForm({ ...form, ...patch });
  const picker = (label: string, slot: "field" | "other") => (
    <FieldPicker label={label} value={form[slot]} from={choices(form, slot, fields)} onChange={(id) => set({ [slot]: id })} />
  );
  const holder = fields.find((f) => f.field_id === form.field);
  const unit = holder ? unitOf(holder) : "";
  const nameOf = (id: string) => fields.find((f) => f.field_id === id)?.name ?? id;
  return (
    <>
      {pickKind && <StepTabs label="Kind of rule" tabs={TABS} active={form.kind} onSelect={(kind) => onForm({ ...newRuleForm(kind as RuleKind), during: form.during })} />}
      {form.kind === "compare" && (
        <>
          <div className="swb-form-pair">
            {picker("Field", "field")}
            <label><span className="swb-label">Must be</span>
              <select aria-label="Must be" value={form.notSmaller ? "not smaller than" : "not larger than"} onChange={(e) => set({ notSmaller: e.target.value === "not smaller than" })}>
                <option>not larger than</option>
                {!(holder?.computed_from && !form.notSmaller) && <option>not smaller than</option>}
              </select></label>
          </div>
          {picker("Other field", "other")}
        </>
      )}
      {form.kind === "sum" && (
        <>
          <div role="group" aria-label="Parts" tabIndex={-1}>
            <span className="swb-label">Parts</span>
            <ul className="swb-words">
              {form.parts.map((id) => (
                <li key={id} className="swb-word">
                  {nameOf(id)}<button type="button" className="link-button" aria-label={`Remove ${nameOf(id)}`} onClick={(e) => { keepFocusInGroup(e.currentTarget); set({ parts: form.parts.filter((p) => p !== id) }); }}>×</button>
                </li>
              ))}
            </ul>
          </div>
          <FieldPicker label="Add a part" value="" from={choices(form, "parts", fields)} onChange={(id) => set({ parts: [...form.parts, id] })} />
          <div className="swb-form-pair">
            {picker("Add up to", "field")}
            <NumberInput label="Allowed difference" unit="%" value={form.tolerance} onChange={(tolerance) => set({ tolerance })} />
          </div>
        </>
      )}
      {form.kind === "range" && (
        <>
          {picker("Field", "field")}
          <div className="swb-form-pair">
            <NumberInput label="Lowest value" unit={unit} value={form.min} onChange={(min) => set({ min })} />
            <NumberInput label="Highest value" unit={unit} value={form.max} onChange={(max) => set({ max })} />
          </div>
        </>
      )}
      {form.kind === "needs" && <>{picker("If this field has an answer", "field")}{picker("this field needs one too", "other")}</>}
    </>
  );
}

const APPLIES = [
  [true, "During extraction", "ARP knows the rule while reading. If an answer breaks it, ARP reads the report once more."],
  [false, "After extraction", "ARP reads without the rule. A broken value is kept and goes to Review."],
] as const;

/** When the rule applies; `onlyAfter` for a field that is made from other fields and so never read. */
export function AppliesChoice({ during, onlyAfter, onChange }: { during: boolean; onlyAfter: boolean; onChange: (during: boolean) => void }) {
  const name = useId();
  return (
    <fieldset className="swb-ways swb-applies">
      <legend className="swb-label">When does the rule apply?</legend>
      {APPLIES.map(([value, title, text]) => {
        const off = value && onlyAfter;
        const on = value === (during && !onlyAfter);
        return (
          <label key={title} data-chosen={on || undefined} data-off={off || undefined}>
            <input type="radio" name={name} checked={on} disabled={off} aria-label={title} aria-describedby={`${name}${value}`} onChange={() => onChange(value)} />
            <strong>{title}</strong>
            <span id={`${name}${value}`}>{off ? "Not for a field that is made from other fields: ARP does not read it." : text}</span>
          </label>
        );
      })}
    </fieldset>
  );
}
