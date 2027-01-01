import { DayField } from "../../../components/DayField";
import { Select } from "../../../components/ui/Select";
import { anyText, objectText, type CalcInput, type StoredValue } from "../../../lib/argusCalculations";
import { reviewHref } from "../../../lib/argusFlow";
import type { FieldDefinition } from "../../../types";
import { ownOf, type Change, type OwnKind } from "./caseForm";
import { GAP } from "../../../lib/gap";

/** A value a person has not decided yet: ARP does not count it. */
const isOpen = (i: CalcInput) => i.status === "needs_you" || i.status === "unreviewed";
const WORDS = { read: "Read from the report", pick: "Another stored value", own: "Own value", left_out: "Left out" } as const;

const kindOf = (f: FieldDefinition | undefined): OwnKind => (f?.data_type === "boolean" ? "boolean" : ["string", "enum", "date"].includes(f?.data_type ?? "") ? "string" : "number");

/** The own value as the field's type asks for it. */
function OwnInput({ field, value, unitId, onChange }: { field: FieldDefinition | undefined; value: string; unitId: string | undefined; onChange: (own: string) => void }) {
  const choices = field?.data_type === "boolean" ? [{ value: "yes", label: "Yes" }, { value: "no", label: "No" }] : field?.data_type === "enum" ? (field.allowed_values ?? []).map((v) => ({ value: v, label: v })) : null;
  if (choices) return <Select value={value} options={[{ value: "", label: "Choose", disabled: true }, ...choices]} onChange={onChange} />;
  if (field?.data_type === "date") return <DayField value={value} noDayIsEmpty onChange={onChange} />;
  const number = kindOf(field) === "number";
  return <input type={number ? "number" : "text"} step={number ? "any" : undefined} inputMode={number ? "decimal" : undefined} maxLength={number ? undefined : 300}
    value={value} aria-describedby={unitId} onChange={(e) => onChange(e.target.value)} />;
}

/** One input of the value, with where it comes from and what a person may change about it. */
export function InputRow({ i, source, change, others, open, canChange, field, fieldUnit, choosing, onOpen, onChange }: {
  /** The value waits for the choice of an object: the report has values, but nobody said whose. */
  choosing?: boolean; i: CalcInput; source: Pick<CalcInput, "document" | "page"> | undefined; change: Change | undefined; others: StoredValue[]; open: boolean; canChange: boolean; field: FieldDefinition | undefined; fieldUnit: string | null;
  onOpen: (open: boolean) => void; onChange: (next: Change | null) => void;
}) {
  const found = i.status !== null;
  const value = change?.kind === "own" ? anyText(change.own && ownOf(change), fieldUnit ?? i.unit) : change?.kind === "leave_out" ? "left out" : found ? anyText(i.value, i.unit) : "missing";
  const picked = change?.kind === "pick" ? others.find((o) => o.run_id === change.run_id && o.item_key === change.item_key) : undefined;
  const origin = change ? (change.kind === "leave_out" ? "left_out" : change.kind) : i.origin;
  return (
    <li className="calc-input">
      <div><span id={`in-${i.field_id}-${i.year}`}>{i.name}</span><span className="mono">{picked ? anyText(picked.value, picked.unit) : value}</span></div>
      {objectText(picked ? { object: picked.object, answers: picked.answers } : i) && <div className="muted calc-object">{objectText(picked ? { object: picked.object, answers: picked.answers } : i)}</div>}
      {i.assumed?.net === "gross" && <div className="muted">Counted as gross: the report does not say.</div>}
      <div className="muted">
        {origin !== "read" && WORDS[origin]}
        {origin === "read" && !found && (choosing ? "Several objects have a value: choose one below" : "Not found in the report")}
        {origin === "read" && found && isOpen(i) && <>Not reviewed yet{i.run_id && i.item_key && <>{GAP}<a href={reviewHref(i.run_id, i.item_key)}>Review</a></>}</>}
        {origin === "read" && found && !isOpen(i) && WORDS.read}
      </div>
      {origin !== "own" && origin !== "left_out" && source?.document && <div className="muted">{source.document}{source.page ? `, page ${source.page}` : ""}</div>}
      {canChange && (
        <div className="calc-row">
          <button type="button" className="secondary" aria-describedby={`in-${i.field_id}-${i.year}`} aria-expanded={open} onClick={() => onOpen(!open)}>Change</button>
          {change && <button type="button" className="link-button" aria-describedby={`in-${i.field_id}-${i.year}`} onClick={() => { onChange(null); onOpen(false); }}>Undo</button>}
        </div>
      )}
      {open && (
        <div className="calc-choose" role="group" aria-label={`Change ${i.name}`}>
          {others.length > 0 && (
            <>
              <p className="muted">Another stored value</p>
              <ul className="calc-others">
                {others.map((o) => {
                  const used = o.run_id === i.run_id && o.item_key === i.item_key;
                  return <li key={`${o.run_id}/${o.item_key}`}>
                    <button type="button" className="secondary" disabled={used} onClick={() => { onChange({ kind: "pick", run_id: o.run_id, item_key: o.item_key }); onOpen(false); }}>
                      {anyText(o.value, o.unit)}{o.object && <small className="calc-object"> {objectText(o)}</small>}{used && " (used now)"}
                    </button>
                  </li>;
                })}
              </ul>
            </>
          )}
          <label className="field-label">Own value
            <OwnInput field={field} value={change?.kind === "own" ? change.own : ""} unitId={fieldUnit ? `unit-${i.field_id}-${i.year}` : undefined}
              onChange={(own) => onChange({ kind: "own", own, of: kindOf(field), source: change?.kind === "own" ? change.source : "" })} />
          </label>
          {fieldUnit && <p className="muted" id={`unit-${i.field_id}-${i.year}`}>Counted in {fieldUnit}, as the field is.</p>}
          <label className="field-label">Source
            <input value={change?.kind === "own" ? change.source : ""} maxLength={300} placeholder="Where the value comes from"
              onChange={(e) => onChange({ kind: "own", own: change?.kind === "own" ? change.own : "", of: kindOf(field), source: e.target.value })} />
          </label>
          <div className="calc-row">
            <button type="button" className="secondary" onClick={() => { onChange({ kind: "leave_out" }); onOpen(false); }}>Leave out</button>
            <button type="button" className="link-button" onClick={() => onOpen(false)}>Done</button>
          </div>
        </div>
      )}
    </li>
  );
}
