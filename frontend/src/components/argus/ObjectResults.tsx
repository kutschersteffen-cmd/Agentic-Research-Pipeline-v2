import { fieldTitle } from "../../lib/fieldNames";
import { isNumeric } from "../../lib/fieldValue";
import { objectRows, shownValue, type ObjectRow } from "../../lib/objectFacts";
import type { ExtractedField, ExtractionRecord, ObjectFields } from "../../types";
import { Select } from "../ui/Select";
import { StepTabs } from "../StepTabs";

/** Up to this many companies the switch shows them all side by side; more are a list to pick from. */
const SWITCH_UP_TO = 6;
const hasValue = (f: ExtractedField) => f.value !== null && f.value !== undefined;
/** A kind of object in the plural, as its tab reads: Pay component → Pay components, Loss → Losses. A name that is one already stays: Emissions. */
export const plural = (type: string) => (/[^suiy]s$/i.test(type) ? type : /(s|x|ch|sh)$/i.test(type) ? `${type}es` : /[^aeiou]y$/i.test(type) ? `${type.slice(0, -1)}ies` : `${type}s`);

interface Props {
  records: ExtractionRecord[];
  company: ExtractionRecord;
  onCompany: (companyId: string) => void;
  types: { type: string; dated: boolean; fieldIds: string[] }[];
  type: string;
  onType: (type: string) => void;
  objectFields: ObjectFields;
  names: Map<string, string>;
  /** The picked fact: its row stands out, and its cell is pressed. */
  picked: ExtractedField | undefined;
  onPick: (fact: ExtractedField) => void;
}

/** The results of a schema with list objects (spec new-screens, slice 4): one tab per kind of object, a switch for the company, one line
 * per object and year with its features as columns. A line, or one of its cells, opens in the panel. */
export function ObjectResults({ records, company, onCompany, types, type, onType, objectFields, names, picked, onPick }: Props) {
  const kind = types.find((t) => t.type === type) ?? types[0];
  const rows = objectRows(company, kind.type, objectFields);
  const isPicked = (f: ExtractedField) => !!picked && f.field_id === picked.field_id && f.basis === picked.basis && f.period_end === picked.period_end;
  const figures = new Set(kind.fieldIds.filter((id) => { // columns of numbers, right-aligned
    const found = rows.flatMap((r) => r.facts.filter((f) => f.field_id === id && hasValue(f)));
    return found.length > 0 && found.every((f) => isNumeric(f.value));
  }));
  const open = (row: ObjectRow) => onPick(row.facts.find((f) => f.citations.length > 0) ?? row.facts[0]);
  return (
    <div className="object-results">
      {records.length > 1 && (records.length <= SWITCH_UP_TO ? (
        <div className="seg" role="group" aria-label="Company">
          {records.map((r) => <button key={r.company_id} type="button" aria-pressed={r.company_id === company.company_id} onClick={() => onCompany(r.company_id)}>{r.name}</button>)}
        </div>
      ) : (
        <label className="field-label inline-label">
          Company
          <Select value={company.company_id} onChange={onCompany} options={records.map((r) => ({ value: r.company_id, label: r.name }))} />
        </label>
      ))}
      <StepTabs label="Kinds of objects" tabs={types.map((t) => ({ id: t.type, label: plural(t.type) }))} active={kind.type} onSelect={onType} />
      <div className="wb-scroll" role="region" aria-label="Objects" tabIndex={0}>
        <table className="plain-table run-grid phone-rows">
          <thead>
            <tr>
              <th scope="col">Name</th>
              {kind.dated && <th scope="col">Year</th>}
              {kind.fieldIds.map((id) => <th key={id} scope="col" className={figures.has(id) ? "r" : undefined}>{names.get(id) ?? id}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.key} aria-current={row.facts.some(isPicked)} onClick={() => open(row)}>
                <th scope="row" data-name>{row.name}{row.distinction && <small className="muted"> {row.distinction}</small>}</th>
                {kind.dated && <td data-label="Year">{row.year ?? <span className="muted">No year</span>}</td>}
                {kind.fieldIds.map((id) => {
                  const f = row.facts.find((x) => x.field_id === id);
                  return (
                    <td key={id} className={figures.has(id) ? "r" : undefined} data-label={names.get(id) ?? id}>
                      {f ? (
                        <button type="button" className="link-button run-cell" aria-label={`${row.name}, ${fieldTitle(f.field_name)}`} aria-pressed={isPicked(f)} onClick={(e) => { e.stopPropagation(); onPick(f); }}>
                          {hasValue(f) ? shownValue(f) : "—"}
                        </button>
                      ) : "—"}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 && <p className="scr-empty">{company.name} has no {kind.type.toLowerCase()} in this run.</p>}
      </div>
    </div>
  );
}
