import type { FieldDefinition } from "../../../types";
import { hasPair, OUTCOMES, readName, valueOf, wrongExample, type Checked, type Example, type Expect } from "./formulaForm";
import { unitOf } from "../../../lib/fieldRules";
import { Icon } from "../../../components/Icon";

const EXPECTS: Expect[] = ["kept", "broken", "not_checked"];
const TONES: Partial<Record<Checked["results"][number]["outcome"], string>> = { kept: "done", broken: "failed" };

/** What can be chosen as the value of a field or the answer to a question; null when it is typed. */
function optionsOf(read: Checked["reads"][number], field: FieldDefinition | undefined): [value: string, text: string][] | null {
  if (read.question || field?.data_type === "boolean") return [["yes", "Yes"], ["no", "No"]];
  return field?.data_type === "enum" ? (field.allowed_values ?? []).map((v) => [v, v]) : null;
}

function ValueInput({ options, placeholder, label, value, wrong, onChange }: { options: ReturnType<typeof optionsOf>; placeholder?: string; label: string; value: string; wrong: boolean; onChange: (value: string) => void }) {
  if (!options) return <input aria-label={label} placeholder={placeholder} aria-invalid={wrong || undefined} value={value} onChange={(e) => onChange(e.target.value)} />;
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value=""></option>
      {options.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
    </select>
  );
}

/** `Try it`: one row per value the rule reads, one column per example, and what ARP says about each. */
export function FormulaExamples({ checked, results, right, examples, fields, onChange }: {
  /** The formula whose values are listed. */
  checked: Checked;
  /** Empty while the formula has a mistake. */
  results: Checked["results"];
  /** Nothing in the rule keeps it from being saved. */
  right: boolean;
  examples: Example[]; fields: FieldDefinition[]; onChange: (examples: Example[]) => void;
}) {
  const set = (n: number, patch: Partial<Example>) => onChange(examples.map((e, i) => (i === n ? { ...e, ...patch } : e)));
  const add = () => onChange([...examples, { values: {}, expect: examples.some((e) => e.expect === "kept") ? "broken" : "kept" }]);
  const expects = examples.map((e) => e.expect);
  const wrong = wrongExample(expects, results);
  return (
    <div role="group" aria-label="Try it">
      <h3>Try it</h3>
      <p className="muted">An empty value means the report does not give it. A field with several rows takes 10 + 20.</p>
      {examples.length > 0 && (
        <div className="swb-tries">
          <table>
            <thead><tr><th scope="col">Value</th>{examples.map((_, i) => <th key={i} scope="col">Example {i + 1}</th>)}</tr></thead>
            <tbody>
              {checked.reads.map((read) => {
                const field = fields.find((f) => f.field_id === read.field_id);
                const name = readName(read, fields);
                const options = optionsOf(read, field);
                return (
                  <tr key={read.key}>
                    <th scope="row">{name} {field && unitOf(field) && <span className="muted">{unitOf(field)}</span>}</th>
                    {examples.map((e, i) => {
                      const value = e.values[read.key] ?? "";
                      return (
                        <td key={i}><ValueInput options={options} placeholder={field?.data_type === "date" ? "2030-12-31" : undefined} label={`${name}, example ${i + 1}`} value={value} wrong={valueOf(read.key, value, fields) === null}
                          onChange={(v) => set(i, { values: { ...e.values, [read.key]: v } })} /></td>
                      );
                    })}
                  </tr>
                );
              })}
              <tr>
                <th scope="row">You expect</th>
                {examples.map((e, i) => (
                  <td key={i}>
                    <select aria-label={`You expect, example ${i + 1}`} value={e.expect} onChange={(ev) => set(i, { expect: ev.target.value as Expect })}>
                      {EXPECTS.map((x) => <option key={x} value={x}>{OUTCOMES[x]}</option>)}
                    </select>
                  </td>
                ))}
              </tr>
              <tr aria-live="polite">
                <th scope="row">ARP says</th>
                {examples.map((_, i) => {
                  const r = results[i];
                  return (
                    <td key={i}>
                      {r ? <span data-tone={TONES[r.outcome]}>{OUTCOMES[r.outcome]}</span> : "—"}
                      {r?.detail && r.outcome !== "broken" && <span className="muted">{r.detail}</span>}
                    </td>
                  );
                })}
              </tr>
            </tbody>
          </table>
        </div>
      )}
      {wrong && <p className="error-text">{wrong[0].toUpperCase() + wrong.slice(1)}</p>}
      <div className="toolbar">
        <button type="button" className="secondary" onClick={add}><Icon name="Add" />Add example</button>
        {examples.length > 0 && <button type="button" className="secondary" onClick={() => onChange(examples.slice(0, -1))}><Icon name="Remove" />Remove the last one</button>}
      </div>
      {right && (wrong || !hasPair(expects)) && <p className="muted">You can save now. The release waits for one example that is kept and one that is broken.</p>}
    </div>
  );
}
