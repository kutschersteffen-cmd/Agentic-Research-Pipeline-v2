import { useId, type ReactElement, type ReactNode } from "react";
import { needsMeasure } from "../../../lib/schemaTemplate";
import type { FieldDataType } from "../../../types";
import type { FieldForm } from "./fieldForm";
import { KINDS, readAs, WHOSE } from "./fieldMeaning";
import { isNumeric } from "./fieldSettings";
import { KeywordInput } from "./KeywordInput";

/** `What exactly is meant`: whose value and which value a field asks for, once its type is chosen. `item`: the kind of thing the field
 * describes, such as a bond, which then says whose value it is. `entry` puts what the template still misses beside an input. */
export function MeaningInputs({ form, type, set, item, entry }: {
  form: FieldForm; type: FieldDataType; set: (patch: Partial<FieldForm>) => void; item: string | null; entry: (name: string, input: ReactElement) => ReactNode;
}) {
  const id = useId();
  const sentence = readAs(form, item);
  const choice = <T extends string>(label: string, options: [T, string, string][], chosen: T | null, choose: (value: T) => void) => entry(label, (
    <fieldset className="swb-choice">
      <legend className="swb-label">{label}</legend>
      {options.map(([value, name, hint]) => (
        <label key={value} className="swb-check">
          <input type="radio" name={`${id}${label}`} aria-label={name} checked={chosen === value} onChange={() => choose(value)} />
          <span>{name} <span className="muted">{hint}</span></span>
        </label>
      ))}
    </fieldset>
  ));
  return (
    <fieldset className="swb-group swb-meaning">
      <legend>What exactly is meant</legend>
      <div className="swb-form-pair">
        {item ? <div><span className="swb-label">Whose value</span><p>Each {item.toLowerCase()} on its own</p></div> : choice("Whose value", WHOSE, form.whose, (whose) => set({ whose }))}
        {isNumeric(form) && choice("Which value", KINDS, form.value_kind, (value_kind) => set({ value_kind }))}
      </div>
      {!item && form.whose === "part" && (
        <div className="swb-form-pair">
          {entry("Which part", <label><span className="swb-label">Which part</span>
            <input type="text" placeholder="For example: the cement business" value={form.part} onChange={(e) => set({ part: e.target.value })} /></label>)}
          {entry("Words for the part", <KeywordInput label="Words for the part" words={form.part_words} onChange={(part_words) => set({ part_words })} />)}
        </div>
      )}
      {needsMeasure({ ...form, data_type: type }) && entry("Measured against", <label><span className="swb-label">Measured against</span>
        <input type="text" placeholder="For example: total revenue, the year before, one tonne of cement" value={form.measured_against} onChange={(e) => set({ measured_against: e.target.value })} /></label>)}
      <p role="status">{sentence ? <><span className="muted">ARP looks for</span> {sentence}</> : <span className="muted">Once everything is chosen, one sentence here says what ARP looks for.</span>}</p>
    </fieldset>
  );
}
