import type { SchemaDraftKind } from "../../../types";
import type { DocumentInput } from "./schemaEdit";

const KINDS: [SchemaDraftKind, string][] = [["criteria", "Technical criteria"], ["disclosures", "Disclosure requirements"]];

/** The file, `Kind` and `Focus` of a schema drafted from a document, with the licence note. */
export function DocumentFields({ value, onChange }: { value: DocumentInput; onChange: (next: DocumentInput) => void }) {
  return (
    <>
      <label className="field-label">
        File
        <input type="file" accept=".pdf,.docx,.html,.htm" onChange={(e) => onChange({ ...value, file: e.target.files?.[0] ?? null })} />
      </label>
      <div className="inline-fields">
        <label className="field-label">
          Kind
          <select value={value.kind} onChange={(e) => onChange({ ...value, kind: e.target.value as SchemaDraftKind })}>
            {KINDS.map(([kind, label]) => <option key={kind} value={kind}>{label}</option>)}
          </select>
        </label>
        <label className="field-label">
          Focus (optional)
          <input value={value.focus} maxLength={500} onChange={(e) => onChange({ ...value, focus: e.target.value })} />
        </label>
      </div>
      <p className="muted">Use standards you may share, such as EU law, TPT or TNFD. ISO texts are not licensed.</p>
    </>
  );
}
