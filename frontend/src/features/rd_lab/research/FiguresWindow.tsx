import { useId, useState, type FormEvent } from "react";
import { Modal } from "../../../components/ui/Modal";
import { Failure, Field } from "../../../pages/theme-builder/parts";
import type { Figures, GivenFigures } from "./contents";

type Key = Exclude<keyof Figures, "unit" | "shares">;
const FIELDS: [Key, string, optional?: "optional"][] = [
  ["revenue", "Revenue"], ["material_cost", "Material cost", "optional"], ["energy_cost", "Energy cost", "optional"], ["other_cost", "Other operating cost"],
  ["other_cost_variable_pct", "Of that, moves with sales, %", "optional"], ["depreciation", "Depreciation"], ["capex", "Capital expenditure"],
  ["working_capital", "Working capital"], ["tax_rate_pct", "Tax rate, %"], ["net_debt", "Net debt", "optional"],
];

/** A company's last reported year, typed in from its report. */
export function FiguresWindow({ company, given, busy = false, error, onSave, onClose }: {
  company: string; given?: GivenFigures; busy?: boolean; error?: unknown; onSave: (given: GivenFigures) => void; onClose: () => void;
}) {
  const form = useId();
  const [unit, setUnit] = useState(given?.figures.unit ?? "EUR m");
  const [source, setSource] = useState(given?.source ?? "");
  const [typed, setTyped] = useState<Partial<Record<Key, string>>>(() => Object.fromEntries(FIELDS.map(([key]) => [key, given?.figures[key]?.toString() ?? ""])));
  const save = (e: FormEvent) => {
    e.preventDefault();
    const values = Object.fromEntries(FIELDS.flatMap(([key]) => (typed[key] ? [[key, Number(typed[key])]] : [])));
    onSave({ company, source: source.trim(), figures: { other_cost_variable_pct: 0, ...values, unit: unit.trim() } as Figures });
  };
  return (
    <Modal title={`Figures of ${company}`} onClose={onClose} foot={(
      <>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
        <button type="submit" form={form} disabled={busy} aria-busy={busy}>Save figures</button>
      </>
    )}>
      <form id={form} className="tb-pane" onSubmit={save}>
        <p>The last reported year, all amounts in one currency and unit. A cost that the report does not state on its own belongs in other operating cost.</p>
        <div className="rs-figures">
          <Field label="Currency and unit"><input value={unit} required maxLength={20} onChange={(e) => setUnit(e.target.value)} /></Field>
          {FIELDS.map(([key, label, optional]) => (
            <Field key={key} label={optional ? `${label} (optional)` : label}>
              <input type="number" step="any" inputMode="decimal" required={!optional} value={typed[key]} onChange={(e) => setTyped((all) => ({ ...all, [key]: e.target.value }))} />
            </Field>
          ))}
        </div>
        <Field label="Where they stand"><input value={source} required placeholder="Annual report 2025, page 112" onChange={(e) => setSource(e.target.value)} /></Field>
        <Failure of={error} />
      </form>
    </Modal>
  );
}
