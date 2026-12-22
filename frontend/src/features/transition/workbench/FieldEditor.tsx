import type { ReactNode, Ref } from "react";
import { DOC_KINDS } from "../../../lib/argusProjects";
import type { DocType, FieldDataType } from "../../../types";
import { docTypesText, TYPE_NAMES, type FieldForm } from "./fieldForm";
import { KeywordInput } from "./KeywordInput";

const TYPES = Object.entries(TYPE_NAMES) as [FieldDataType, string][];

/** The form of one field. `missing` is the label of the input that still has to be filled; its message stands at that input. */
export function FieldEditor({ form, onForm, missing, formRef, onSubmit, preview, children }: {
  form: FieldForm;
  onForm: (form: FieldForm) => void;
  missing: string | null;
  formRef: Ref<HTMLFormElement>;
  onSubmit: () => void;
  /** Stands under the seed keywords. */
  preview?: ReactNode;
  /** The form's message and buttons. */
  children: ReactNode;
}) {
  const set = (patch: Partial<FieldForm>) => onForm({ ...form, ...patch });
  const hint = (label: string) => missing === label && <span className="error-text" role="alert">Fill in {label}.</span>;
  const needed = (label: string) => ({ "aria-label": label, "aria-invalid": missing === label });
  const toggle = (type: DocType) => set({ doc_types: form.doc_types.includes(type) ? form.doc_types.filter((t) => t !== type) : [...form.doc_types, type] });
  return (
    <form className="swb-form" ref={formRef} noValidate onSubmit={(e) => { e.preventDefault(); onSubmit(); }}>
      <div className="swb-form-row">
        <label><span className="swb-label">Field name</span>
          <input type="text" {...needed("Field name")} placeholder="For example: Total capex" value={form.name} onChange={(e) => set({ name: e.target.value })} />{hint("Field name")}</label>
        <label><span className="swb-label">Type</span>
          <select {...needed("Type")} value={form.data_type} onChange={(e) => set({ data_type: e.target.value as FieldDataType })}>
            <option value="" disabled>Choose</option>
            {TYPES.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
          </select>{hint("Type")}</label>
        <label><span className="swb-label">Unit</span>
          <input type="text" aria-label="Unit" value={form.unit} onChange={(e) => set({ unit: e.target.value })} /></label>
      </div>
      {form.data_type === "enum" && <div><KeywordInput label="Choices" words={form.choices} onChange={(choices) => set({ choices })} />{hint("Choices")}</div>}
      <label><span className="swb-label">What it asks</span>
        <textarea rows={2} {...needed("What it asks")} placeholder="One sentence" value={form.description} onChange={(e) => set({ description: e.target.value })} />{hint("What it asks")}</label>
      <label><span className="swb-label">Extraction instructions</span>
        <textarea rows={4} {...needed("Extraction instructions")} placeholder="How ARP should read the report" value={form.extraction_instructions} onChange={(e) => set({ extraction_instructions: e.target.value })} />{hint("Extraction instructions")}</label>
      <div className="swb-form-pair">
        <div><KeywordInput label="Seed keywords" words={form.seed_keywords} onChange={(seed_keywords) => set({ seed_keywords })} />{preview}</div>
        <KeywordInput label="Section headings" words={form.sections} onChange={(sections) => set({ sections })} />
      </div>
      <fieldset className="swb-types">
        <legend className="swb-label">Document type</legend>
        <p className="muted">{docTypesText(form.doc_types)}</p>
        {DOC_KINDS.map(([value, name]) => (
          <label key={value}><input type="checkbox" checked={form.doc_types.includes(value)} onChange={() => toggle(value)} /> {name}</label>
        ))}
      </fieldset>
      {children}
    </form>
  );
}
