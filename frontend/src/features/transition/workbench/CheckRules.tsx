import { useEffect, useRef, type ReactElement, type ReactNode } from "react";
import { LEVELS, schemaRules, type SchemaRule } from "../../../lib/fieldRules";
import type { FieldDefinition } from "../../../types";
import type { FieldForm } from "./fieldForm";
import { isNumeric, type Problem } from "./fieldSettings";

const Sentences = ({ rules }: { rules: SchemaRule[] }) => <ul>{rules.map((r) => <li key={r.key}>{r.sentence}</li>)}</ul>;

/** `Check rules` of the field form, in the three levels of the template: the limits are typed here, the rules between fields are read here
 * and made under `Rules`. An input with a `problem` gets the focus. `field` is null for a new one. */
export function CheckRules({ field, fields, form, set, problem, entry }: {
  field: FieldDefinition | null; fields: FieldDefinition[]; form: FieldForm; set: (patch: Partial<FieldForm>) => void; problem: Problem | null;
  entry: (name: string, input: ReactElement) => ReactNode;
}) {
  const group = useRef<HTMLFieldSetElement>(null);
  useEffect(() => { if (problem) group.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus(); }, [problem]);
  const rules = schemaRules(fields).filter((r) => field && r.field_id === field.field_id);
  const between = rules.filter((r) => r.level === 2);
  const notes = rules.filter((r) => r.level === 3);
  const number = isNumeric(form);
  if (!number && !between.length && !notes.length) return null;
  const input = (name: "min" | "max" | "priorChange" | "crossSource") => (
    <input type="text" inputMode="decimal" value={form[name]} aria-invalid={problem?.input === name} onChange={(e) => set({ [name]: e.target.value })} />
  );
  const wrong = (...names: Problem["input"][]) => problem && names.includes(problem.input) && <p className="error-text" role="alert">{problem.text}</p>;
  const unit = form.data_type === "percentage" ? " in %" : form.unit.trim() && ` in ${form.unit.trim()}`;
  return (
    <fieldset ref={group} className="swb-group">
      <legend>Check rules</legend>
      {number && entry("Limits of the value", (
        <div className="swb-level">
          <p>{LEVELS[0][1]}{unit && <span className="muted">{unit}</span>}</p>
          <div className="swb-limits">
            <label><span className="swb-label">Lowest value</span>{input("min")}</label>
            <label><span className="swb-label">Highest value</span>{input("max")}</label>
            <label className="swb-check"><input type="checkbox" checked={form.nonNegative} onChange={(e) => set({ nonNegative: e.target.checked })} /> <span>Never negative</span></label>
          </div>
          {wrong("min", "max")}
        </div>
      ))}
      <div className="swb-level">
        <p>{LEVELS[1][1]}</p>
        {between.length ? <Sentences rules={between} /> : <p className="muted">None yet. Add one under “Rules” of the schema.</p>}
      </div>
      {(number || notes.length > 0) && (
        <div className="swb-level">
          <p>{LEVELS[2][1]}</p>
          {number && (
            <>
              <label className="swb-percent"><span>Flag it when it moves by more than</span>{input("priorChange")}<span>% from the year before</span></label>
              <label className="swb-percent"><span>Flag it when it differs by more than</span>{input("crossSource")}<span>% from another source</span></label>
              {wrong("priorChange", "crossSource")}
            </>
          )}
          {notes.length > 0 && <Sentences rules={notes} />}
        </div>
      )}
      {number && <p className="muted">A value that breaks a limit or a rule is read once more, then a person decides.</p>}
    </fieldset>
  );
}
