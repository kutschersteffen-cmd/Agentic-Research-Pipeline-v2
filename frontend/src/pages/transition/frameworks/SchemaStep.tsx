import { FrameworkSchemaDraft } from "../../../features/data_hub";
import type { SchemaChoice } from "../../../lib/frameworks";
import { WORKBENCH } from "../../../lib/schemaAddress";
import type { StepProps } from "./ThemeStep";

/** Step 2: the schema ARP reads reports with; it is picked, never copied. */
export function SchemaStep({ fields, set, locked, choices, draftFrom }: StepProps & { choices: SchemaChoice[] | undefined; draftFrom?: { frameworkId: string; name: string } }) {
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
      <p className="help-text">The framework points at this schema by id; the indicators stay in the Schema Workbench. <a href={`#${WORKBENCH}`}>Open in Schema Workbench</a></p>
      {draftFrom && <FrameworkSchemaDraft frameworkId={draftFrom.frameworkId} name={draftFrom.name} returnTo={`/transition/frameworks/${draftFrom.frameworkId}`} />}
    </div>
  );
}
