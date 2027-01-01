import { useState } from "react";
import { ConfidenceBadge } from "../../../components/ConfidenceBadge";
import { Icon } from "../../../components/Icon";
import { Failure, Field, ListWindow, SidePanel } from "../../theme-builder/parts";
import { NUMBER_TYPES, canDecideValue, correctedTo, fieldOf, valueDecisionWord, valueKey, valueProposal, valueWord } from "./valuesLogic";
import type { ClearValues, ThemeValues, ValueRow, ValueVerdict } from "./valuesApi";

type Verdict = Exclude<ValueVerdict, { kind: "undo" }>;

/** The rows of the values a person has to or did decide, in the table of Review under "Is the value right?". */
export function ValueTable({ rows, view, picked, checked, onPick, onCheck }: {
  rows: ValueRow[]; view: ThemeValues; picked: string | null; checked: Set<string>; onPick: (key: string) => void; /** left out: nothing can be selected */ onCheck?: (key: string, on: boolean) => void;
}) {
  const names = new Map(view.fields.map((f) => [f.field_id, f.name]));
  return (
    <ListWindow rows={rows} name={(r) => `${r.name} ${names.get(r.field_id) ?? ""}`} find="Find a value">{(shown) => shown.length === 0 ? null : (
      <table className="tb-table phone-rows" aria-label="Values to review">
        <thead><tr>{onCheck && <th className="tb-w-check"><span className="visually-hidden">Select</span></th>}<th>Company</th><th>ARP proposes</th><th className="tb-w-confidence">Confidence</th><th className="tb-w-review">Decision</th></tr></thead>
        <tbody>
          {shown.map((r) => (
            <tr key={valueKey(r)} aria-selected={picked === valueKey(r)}>
              {onCheck && <td><input type="checkbox" aria-label={`Select ${r.name}: ${names.get(r.field_id) ?? r.field_id}`} checked={checked.has(valueKey(r))} onChange={(e) => onCheck(valueKey(r), e.target.checked)} /></td>}
              <td className="tb-company">
                <button type="button" className="tl-pick" onClick={() => onPick(valueKey(r))}><strong>{r.name}</strong><small className="muted tl-value-name">{names.get(r.field_id) ?? r.field_id}</small></button>
              </td>
              <td data-label="ARP proposes">{valueProposal(r)}<Warnings of={r} /></td>
              <td className="tb-w-confidence" data-label="Confidence">{r.confidence == null ? "–" : <ConfidenceBadge value={r.confidence} />}</td>
              <td data-label="Decision"><span>{valueDecisionWord(r)}</span>{correctedTo(r) && <small className="muted tl-value-name">{correctedTo(r)}</small>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    )}</ListWindow>
  );
}

/** What ARP notes about a value that is clear all the same, for instance a big change from the year before: a grey line, never amber, since nobody has to act. */
export function Warnings({ of }: { of: { warnings?: string[] } }) {
  return of.warnings?.length ? <small className="muted tl-value-name tl-warning">{of.warnings.join(" ")}</small> : null;
}

/** The value a person types for a value: a number, yes or no, or text, as its field says. */
export function Override({ row, view, busy, onSave, onCancel }: { row: ValueRow; view: ThemeValues; busy: boolean; onSave: (value: string | number | boolean) => void; onCancel: () => void }) {
  const field = fieldOf(view, row);
  const type = field?.type ?? "string";
  const choices = type === "boolean" ? [["yes", "Yes"], ["no", "No"]] : type === "enum" ? (field?.allowed_values ?? []).map((v) => [v, v.replaceAll("_", " ")]) : null;
  const [text, setText] = useState(row.value == null ? "" : typeof row.value === "boolean" ? (row.value ? "yes" : "no") : String(row.value));
  const number = NUMBER_TYPES.has(type);
  const ok = text.trim() !== "" && (!number || Number.isFinite(Number(text)));
  const typed = (): string | number | boolean => (number ? Number(text) : type === "boolean" ? text === "yes" : text.trim());
  return (
    <form onSubmit={(e) => { e.preventDefault(); if (ok && !busy) onSave(typed()); }}>
      <Field label="Value">
        {choices
          ? <select value={text} onChange={(e) => setText(e.target.value)}><option value="" disabled>Choose</option>{choices.map(([value, word]) => <option key={value} value={value}>{word}</option>)}</select>
          : <input type={number ? "number" : "text"} step="any" inputMode={number ? "decimal" : undefined} value={text} maxLength={2000} onChange={(e) => setText(e.target.value)} />}
      </Field>
      <div className="tb-actions">
        <button type="submit" disabled={busy || !ok} aria-busy={busy}><Icon name="Save" />Save</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

type PanelProps = {
  row: ValueRow; view: ThemeValues; editable: boolean; busy: boolean; overriding: boolean; note: string; error: unknown;
  onNote: (text: string) => void; onOverriding: (on: boolean) => void; onVerdict: (verdict: Verdict) => void; onClose: () => void;
};

/** The panel of one value: the quote with its source, why it is here, and Approve, Change and Reject. */
export function ValuePanel({ row, view, editable, busy, overriding, note, error, onNote, onOverriding, onVerdict, onClose }: PanelProps) {
  const name = fieldOf(view, row)?.name ?? row.field_id;
  const decided = row.decision;
  return (
    <SidePanel title={`${row.name}: ${name}`} onClose={onClose}>
      <p>ARP proposes: {valueProposal(row) || "no value"}.{row.confidence != null && ` Confidence ${Math.round(row.confidence * 100)}%.`}</p>
      <Warnings of={row} />
      {decided && <p>{{ approved: "Approved", corrected: "Changed", rejected: "Rejected" }[decided.state]} by {decided.by}{correctedTo(row) && `, to ${correctedTo(row)}`}{decided.note ? `: “${decided.note}”` : "."}</p>}
      {row.quote
        ? <blockquote className="tl-quote">{row.quote}<footer className="muted">{[row.title, row.page != null ? `page ${row.page}` : null].filter(Boolean).join(", ") || "Source not known"}</footer></blockquote>
        : <p className="muted">No quote.</p>}
      {row.reasons.length > 0 && <><h3>Why it is here</h3><ul>{row.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul></>}
      <Failure of={error} />
      {editable && (overriding
        ? <Override key={valueKey(row)} row={row} view={view} busy={busy} onSave={(value) => onVerdict({ kind: "correct", value, note: note.trim() })} onCancel={() => onOverriding(false)} />
        : <>
          <Field label="Note"><textarea rows={3} value={note} maxLength={2000} onChange={(e) => onNote(e.target.value)} /></Field>
          <div className="tb-actions">
            <button type="button" disabled={busy || !canDecideValue(row)} aria-keyshortcuts="A" onClick={() => onVerdict({ kind: "approve", note: note.trim() })}><Icon name="Approve" />Approve <kbd>A</kbd></button>
            <button type="button" className="secondary" disabled={busy} aria-keyshortcuts="E" onClick={() => onOverriding(true)}><Icon name="Edit" />Change <kbd>E</kbd></button>
            <button type="button" className="secondary" disabled={busy || !canDecideValue(row)} aria-keyshortcuts="R" onClick={() => onVerdict({ kind: "reject", note: note.trim() })}><Icon name="Reject" />Reject <kbd>R</kbd></button>
          </div>
          <p className="muted">Reject: The value is left out.</p>
        </>)}
    </SidePanel>
  );
}

const time = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : "");

/** "Values with a proven quote": the clear values, approved all at once. */
export function ValuesGroup({ group, view, editable, busy, seeing, onSee, onApprove }: {
  group: ClearValues; view: ThemeValues; editable: boolean; busy: boolean; seeing: boolean; onSee: () => void; onApprove: (pairs: [string, string][], approved: boolean) => void;
}) {
  const waiting = group.items.filter((i) => !i.approved_by);
  const approved = group.items.find((i) => i.approved_by);
  const everyone = waiting.length === 0;
  const warned = group.items.filter((i) => i.warnings?.length).length;
  const pair = (i: ClearValues["items"][number]): [string, string] => [i.company_id, i.field_id];
  const names = new Map(view.fields.map((f) => [f.field_id, f.name]));
  return (
    <div className="tl-group" data-box="card">
      <div className="tb-actions">
        <h3>Values with a proven quote: {group.items.length.toLocaleString("en-US")}</h3>
        <button type="button" className="secondary" aria-expanded={seeing} onClick={onSee}>See them</button>
        {editable && !everyone && <button type="button" className="secondary" disabled={busy} aria-busy={busy} onClick={() => onApprove(waiting.map(pair), true)}>Approve all {waiting.length.toLocaleString("en-US")}</button>}
        {everyone && approved && <>
          <span>Approved by {approved.approved_by} at {time(approved.approved_at)}</span>
          {editable && <button type="button" className="secondary" disabled={busy} onClick={() => onApprove(group.items.map(pair), false)}><Icon name="Undo" />Undo</button>}
        </>}
      </div>
      <p className="muted">ARP found the sentence in the report and no rule is broken.</p>
      {warned > 0 && <p className="muted">{group.items.length.toLocaleString("en-US")} values, {warned.toLocaleString("en-US")} with a warning</p>}
      {seeing && (
        <ul className="tl-group-list">
          {group.items.map((i) => <li key={valueKey(i)}><span>{i.name}: {names.get(i.field_id) ?? i.field}</span><span className="muted">{valueWord(i.value, i.unit)}</span><Warnings of={i} /></li>)}
        </ul>
      )}
    </div>
  );
}
