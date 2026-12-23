import { useEffect, useRef, type ReactElement, type ReactNode } from "react";
import { ExcludedNote } from "../../../components/ExcludedNote";
import { DOC_KINDS } from "../../../lib/argusProjects";
import { toggledList } from "../../../lib/toggledList";
import type { FieldDataType, FieldDefinition } from "../../../types";
import { docTypesText, TYPE_NAMES, type FieldForm } from "./fieldForm";
import type { Problem } from "./fieldSettings";
import { KeywordInput } from "./KeywordInput";
import { MoreSettings } from "./MoreSettings";

const TYPES = Object.entries(TYPE_NAMES) as [FieldDataType, string][];

/** The form of one field. `missing` is the label of the input that still has to be filled: it gets the focus and the message, as does the
 * input of a `problem`. */
export function FieldEditor({ field, fields, form, onForm, missing, problem, busy, onSubmit, preview, children }: {
  /** The field as it is stored, null for a new one, and all fields of its schema. */
  field: FieldDefinition | null;
  fields: FieldDefinition[];
  form: FieldForm;
  onForm: (form: FieldForm) => void;
  missing: string | null;
  problem: Problem | null;
  /** While it is saved nothing can be typed: it would not be in what is stored. */
  busy: boolean;
  onSubmit: () => void;
  /** Stands under the seed and excluded keywords. */
  preview: ReactNode;
  /** The form's message and buttons. */
  children: ReactNode;
}) {
  const formRef = useRef<HTMLFormElement>(null);
  useEffect(() => { formRef.current?.querySelector<HTMLElement>("[data-missing] :is(input, select, textarea, button)")?.focus(); }, [missing]);

  const set = (patch: Partial<FieldForm>) => onForm({ ...form, ...patch });
  const needed = (label: string, input: ReactElement) => (
    <div data-missing={missing === label || undefined}>
      {input}
      {missing === label && <span className="error-text" role="alert">Fill in {label}.</span>}
    </div>
  );
  return (
    <form className="swb-form" ref={formRef} noValidate onSubmit={(e) => { e.preventDefault(); onSubmit(); }}>
      <fieldset className="swb-inputs" disabled={busy}>
        <div className="swb-form-row">
          {needed("Field name", <label><span className="swb-label">Field name</span>
            <input type="text" placeholder="For example: Total capex" value={form.name} onChange={(e) => set({ name: e.target.value })} /></label>)}
          {needed("Type", <label><span className="swb-label">Type</span>
            <select value={form.data_type} onChange={(e) => set({ data_type: e.target.value as FieldDataType })}>
              <option value="" disabled>Choose</option>
              {TYPES.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
            </select></label>)}
          <label><span className="swb-label">Unit</span>
            <input type="text" value={form.unit} onChange={(e) => set({ unit: e.target.value })} /></label>
        </div>
        {form.data_type === "enum" && needed("Choices", <KeywordInput label="Choices" whole words={form.choices} onChange={(choices) => set({ choices })} />)}
        {needed("What it asks", <label><span className="swb-label">What it asks</span>
          <textarea rows={2} placeholder="One sentence" value={form.description} onChange={(e) => set({ description: e.target.value })} /></label>)}
        {needed("Extraction instructions", <label><span className="swb-label">Extraction instructions</span>
          <textarea rows={4} placeholder="How ARP should read the report" value={form.extraction_instructions} onChange={(e) => set({ extraction_instructions: e.target.value })} /></label>)}
        <div className="swb-form-pair">
          <div className="swb-keywords">
            <KeywordInput label="Seed keywords" words={form.seed_keywords} onChange={(seed_keywords) => set({ seed_keywords })} />
            <KeywordInput label="Excluded keywords" words={form.exclusion_keywords} onChange={(exclusion_keywords) => set({ exclusion_keywords })} />
            <ExcludedNote seeds={form.seed_keywords} excluded={form.exclusion_keywords} />
            {preview}
          </div>
          <KeywordInput label="Section headings" whole words={form.sections} onChange={(sections) => set({ sections })} />
        </div>
        <fieldset className="swb-types">
          <legend className="swb-label">Document type</legend>
          <p className="muted">{docTypesText(form.doc_types)}</p>
          {DOC_KINDS.map(([value, name]) => (
            <label key={value}><input type="checkbox" checked={form.doc_types.includes(value)} onChange={() => set({ doc_types: toggledList(form.doc_types, value) })} /> {name}</label>
          ))}
        </fieldset>
        <MoreSettings field={field} fields={fields} form={form} set={set} problem={problem} />
      </fieldset>
      {children}
    </form>
  );
}
