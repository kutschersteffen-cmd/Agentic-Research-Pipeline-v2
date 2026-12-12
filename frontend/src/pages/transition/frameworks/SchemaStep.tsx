import type { SchemaChoice } from "../../../lib/frameworks";
import type { StepProps } from "./ThemeStep";

/** Step 2: the schema ARP reads reports with; it is picked, never copied. */
export function SchemaStep({ fields, set, locked, choices }: StepProps & { choices: SchemaChoice[] | undefined }) {
  const current = fields.schema_id ?? "";
  const options = choices ?? [];
  return (
    <div className="fw-fields">
      <label className="field-label">
        Schema
        <select aria-label="Schema" value={current} disabled={locked} onChange={(e) => set({ schema_id: e.target.value || null })}>
          <option value="">Pick a schema</option>
          {current && !options.some((o) => o.id === current) && <option value={current}>{current}</option>}
          {options.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
        </select>
      </label>
      <p className="help-text">The framework points at this schema by id; the indicators stay in the Schema Workbench. <a href="#/definitions/extraction">Open in Schema Workbench</a></p>
    </div>
  );
}
