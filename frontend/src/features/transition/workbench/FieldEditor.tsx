import { useEffect, useId, useRef, type ReactElement, type ReactNode } from "react";
import { ExcludedNote } from "../../../components/ExcludedNote";
import { DOC_KINDS } from "../../../lib/argusProjects";
import { toggledList } from "../../../lib/toggledList";
import type { FieldDataType, FieldDefinition } from "../../../types";
import { docTypesText, TYPE_NAMES, type FieldForm } from "./fieldForm";
import type { Problem } from "./fieldSettings";
import { KeywordInput } from "./KeywordInput";
import { MeaningInputs } from "./MeaningInputs";
import { MoreSettings } from "./MoreSettings";
import { groupsOf } from "./fieldMeaning";
import { CheckRules } from "./CheckRules";
import { Missing } from "./FieldDetails";

const TYPES = Object.entries(TYPE_NAMES) as [FieldDataType, string][];

/** The form of one field. `missing` is the label of the input that still has to be filled: it gets the focus and the message, as does the
 * input of a `problem`. */
export function FieldEditor({ field, fields, item, gaps, form, onForm, missing, problem, busy, onSubmit, preview, children }: {
  /** The field as it is stored, null for a new one, and all fields of its schema. */
  field: FieldDefinition | null;
  fields: FieldDefinition[];
  /** What the field describes when its schema lists things: a bond, a site. */
  item: string | null;
  /** The names of the entries the template still misses in the form as it stands. */
  gaps: string[];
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
  const groupsId = useId();
  const formRef = useRef<HTMLFormElement>(null);
  useEffect(() => { formRef.current?.querySelector<HTMLElement>("[data-missing] :is(input, select, textarea, button)")?.focus(); }, [missing]);

  const set = (patch: Partial<FieldForm>) => onForm({ ...form, ...patch });
  /** The input of a template entry: `Missing` stands beside its label while the entry has a gap, the message below it when it kept the form from being saved. */
  const entry = (name: string, input: ReactElement) => (
    <div className="swb-entry" data-missing={missing === name || undefined}>
      {input}
      {field && gaps.includes(name) && <Missing />}
      {missing === name && <span className="error-text" role="alert">Fill in {name}.</span>}
    </div>
  );
  const read = !form.derived && !form.computed; // the others are made from other fields, so nothing is looked for
  return (
    <form className="swb-form" ref={formRef} noValidate onSubmit={(e) => { e.preventDefault(); onSubmit(); }}>
      <fieldset className="swb-inputs" disabled={busy}>
        <div className="swb-form-row">
          {entry("Field name", <label><span className="swb-label">Field name</span>
            <input type="text" placeholder="For example: Total capex" value={form.name} onChange={(e) => set({ name: e.target.value })} /></label>)}
          {entry("Type", <label><span className="swb-label">Type</span>
            <select value={form.data_type} onChange={(e) => set({ data_type: e.target.value as FieldDataType })}>
              <option value="" disabled>Choose</option>
              {TYPES.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
            </select></label>)}
          {entry("Unit", <label><span className="swb-label">Unit</span>
            <input type="text" placeholder={form.data_type === "currency_amount" ? "Currency of the report" : undefined} value={form.unit} onChange={(e) => set({ unit: e.target.value })} /></label>)}
        </div>
        {form.data_type === "number" && <label className="swb-check"><input type="checkbox" checked={form.unit_as_printed} onChange={(e) => set({ unit_as_printed: e.target.checked })} /> <span>As printed in the report <span className="muted">only when companies use different units</span></span></label>}
        {!item && (
          <label><span className="swb-label">Group (optional)</span>
            <input type="text" list={groupsId} maxLength={60} placeholder="For example: Capex. ARP can read a group in one go" value={form.group} onChange={(e) => set({ group: e.target.value })} />
            <datalist id={groupsId}>{groupsOf(fields).filter(([g]) => g).map(([g]) => <option key={g} value={g} />)}</datalist></label>
        )}
        {form.data_type === "enum" && entry("Choices", <KeywordInput label="Choices" whole words={form.choices} onChange={(choices) => set({ choices })} />)}
        {entry("What it asks", <label><span className="swb-label">What it asks</span>
          <textarea rows={2} placeholder="One sentence" value={form.description} onChange={(e) => set({ description: e.target.value })} /></label>)}
        {read && form.data_type && <MeaningInputs form={form} type={form.data_type} set={set} item={item} entry={entry} />}
        {entry("What counts", <label><span className="swb-label">What counts</span>
          <textarea rows={4} placeholder="What belongs to the value, and where a report states it" value={form.extraction_instructions} onChange={(e) => set({ extraction_instructions: e.target.value })} /></label>)}
        {read && entry("What does not count", <label><span className="swb-label">What does not count</span>
          <textarea rows={2} placeholder="At least the value it is most easily confused with" value={form.does_not_count} onChange={(e) => set({ does_not_count: e.target.value })} /></label>)}
        <div className="swb-form-pair">
          <div className="swb-keywords">
            {entry("Words for the value", <KeywordInput label="Words for the value" words={form.seed_keywords} onChange={(seed_keywords) => set({ seed_keywords })} />)}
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
        <CheckRules field={field} fields={fields} form={form} set={set} problem={problem} entry={entry} />
        <MoreSettings field={field} fields={fields} form={form} set={set} problem={problem} />
      </fieldset>
      {children}
    </form>
  );
}
