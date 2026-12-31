import { useState, type FormEvent } from "react";
import type { S } from "../../../types";
import { today } from "../../data_hub/companies/stewardshipPage";
import { Field } from "../desk/DeskForm";
import { changes, type NewRecord } from "./api";
import type { Change } from "./GoalRecords";
import { ADDED_VALUES, DOCUMENTS, RECORDS, type RecordKind } from "./records";
import { DayField } from "../../../components/DayField";

const EMPTY = { text: "", request: "", terms: "", proven: "1", total: "1", value: "", document: "", date: "", quote: "", source: "" };
type Form = typeof EMPTY;
const TERM = String.raw`\s*[^,\s][^,]{2,}[^,\s]\s*`;
const TERMS = `${TERM}(,${TERM}){0,4},?\\s*`;
const NOTES: Partial<Record<RecordKind, string>> = {
  change: "The document shows that the company did it, not only that it plans it.",
  recognition: "Word for word, as the company wrote it.",
  role: "Names us as lead or co-lead for this company.",
};

/** Only the fields of the kind are sent; the server refuses what does not fit. */
function recordOf(kind: RecordKind, f: Form, version: number): NewRecord {
  const dated = { document: f.document, date: f.date, source: f.source };
  const fields: Record<RecordKind, object> = {
    reason: { text: f.text, source: f.source },
    request: { request: f.request, terms: f.terms.split(",").map((t) => t.trim()).filter(Boolean) },
    change: { proven: Number(f.proven), total: Number(f.total), ...dated },
    added_value: { value: f.value, source: f.source },
    obstacle: { text: f.text, ...dated },
    obstacle_removed: dated,
    recognition: { quote: f.quote, ...dated },
    role: dated,
  };
  return { version, kind, ...fields[kind] } as NewRecord;
}

/** `Add a record`: a kind that is in use stands no longer in the choice, because one of each counts.
    `again`: one was just stored, so the focus stays here. */
export function RecordForm({ change, requests, again, onAdded }: { change: Change; requests: S["RequestOut"][]; again: boolean; onAdded: () => void }) {
  const { goal, pending } = change;
  const [kind, setKind] = useState<RecordKind | "">("");
  const [form, setForm] = useState(EMPTY);
  const used = new Set(goal.records.filter((r) => !r.excluded).map((r) => r.kind));
  const free = (Object.keys(RECORDS) as RecordKind[]).filter((k) => !used.has(k) && (k !== "role" || (goal.role !== "bilateral")));
  const bind = (name: keyof Form) => ({ required: true, value: form[name], onChange: (e: { target: { value: string } }) => setForm({ ...form, [name]: e.target.value }) });
  const save = (e: FormEvent) => { e.preventDefault(); if (kind) change.run(() => changes.add(goal.objective_id, recordOf(kind, form, goal.version)), onAdded); };
  const documents = kind && DOCUMENTS[kind];
  const choose = (word: string, options: readonly string[]) => [<option key="" value="">{word}</option>, ...options.map((o) => <option key={o}>{o}</option>)];
  return (
    <section aria-label="Add a record">
      <h4>Add a record</h4>
      <form className="dk-add vo-form" onSubmit={save}>
        <Field label="Record"><select autoFocus={again} value={kind} onChange={(e) => { setKind(e.target.value as RecordKind | ""); setForm(EMPTY); }}><option value="">Choose a record</option>{free.map((k) => <option key={k} value={k}>{RECORDS[k]}</option>)}</select></Field>
        {kind === "request" && (
          <>
            <Field label="Request"><select {...bind("request")}><option value="">Choose a request</option>{requests.map((r) => <option key={r.key} value={r.key}>{r.text} ({r.goal_type})</option>)}</select></Field>
            <Field label="Key terms" note="1 to 5 words or phrases from the goal, separated by commas, each with 4 characters or more. Test 5.3 looks for them in the company’s document."><input pattern={TERMS} title="1 to 5 terms, separated by commas, each with 4 characters or more" {...bind("terms")} /></Field>
          </>
        )}
        {(kind === "reason" || kind === "obstacle") && <Field label={RECORDS[kind].split(" ")[0]}><textarea rows={2} maxLength={2000} {...bind("text")} /></Field>}
        {kind === "added_value" && <Field label="Kind"><select {...bind("value")}>{choose("Choose a kind", ADDED_VALUES)}</select></Field>}
        {kind === "change" && (
          <>
            <Field label="Sub-targets proven"><input type="number" min={1} max={form.total || 20} {...bind("proven")} /></Field>
            <Field label="Sub-targets in total"><input type="number" min={1} max={20} {...bind("total")} /></Field>
          </>
        )}
        {documents && <Field label="Document" note={NOTES[kind]}><select {...bind("document")}>{choose("Choose a document", documents)}</select></Field>}
        {documents && <Field label="Date of the document"><DayField key={kind} required max={today()} value={form.date} onChange={(date) => setForm({ ...form, date })} /></Field>}
        {kind === "recognition" && <Field label="Quote"><textarea rows={3} maxLength={2000} {...bind("quote")} /></Field>}
        {kind && kind !== "request" && <Field label="Source" note="A link, or a document with its page."><input maxLength={500} {...bind("source")} /></Field>}
        {kind && <div className="dk-actions"><button type="submit" className="btn-primary" disabled={pending} aria-busy={pending}>Add</button></div>}
      </form>
    </section>
  );
}
