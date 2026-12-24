import { useState, type FormEvent, type ReactNode } from "react";
import { dayMonth } from "../../../lib/issuer360";
import type { S } from "../../../types";
import { Field } from "../desk/DeskForm";
import { changes, type Detail } from "./api";
import { CONTACT_LEVELS, CONTACT_TYPES, STARTED_BY } from "./voice";
import { recordText, RECORDS, type RecordKind } from "./records";

type Row = S["LinkRow"];
export type Change = { goal: Detail; mayChange: boolean; pending: boolean; run: (send: () => Promise<Detail>, done?: () => void) => void };

const KINDS: Record<Row["kind"], string> = { contact: "Contact", promise: "Promise", escalation: "Escalation" };
const factsOf = (r: Row): string =>
  [r.type ?? KINDS[r.kind], r.day && dayMonth(r.day), r.level, r.started_by && `Started by ${r.started_by === "us" ? "us" : "the company"}`, r.answer_requested && "Answer requested", r.about_obstacle && "About the obstacle", r.our_side && `Our side: ${r.our_side}`]
    .filter(Boolean).join(", ");

function Line({ title, facts, children }: { title: string; facts: ReactNode; children?: ReactNode }) {
  return <div className="vo-record"><div>{title}<small>{facts}</small></div>{children}</div>;
}

/** A row that counts, or that somebody excluded with a reason. */
function Used({ change, title, facts, excluded, onExclude, onRestore, children }: {
  change: Change; title: string; facts: string; excluded: S["Excluded"] | null | undefined; onExclude: (reason: string) => () => Promise<Detail>; onRestore: () => Promise<Detail>; children?: ReactNode;
}) {
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState("");
  if (excluded) {
    return (
      <Line title={title} facts={`Excluded by ${excluded.by} on ${dayMonth(excluded.at)}. Reason: ${excluded.reason}`}>
        {change.mayChange && <button type="button" className="wg-button" disabled={change.pending} onClick={() => change.run(onRestore)}>Use again</button>}
      </Line>
    );
  }
  const exclude = (e: FormEvent) => { e.preventDefault(); change.run(onExclude(reason), () => { setAsking(false); setReason(""); }); };
  return (
    <Line title={title} facts={facts}>
      {change.mayChange && (asking
        ? (
          <form className="vo-inline" onSubmit={exclude}>
            <input required pattern=".*\S.*" aria-label="What is wrong with this record" placeholder="What is wrong with this record" value={reason} onChange={(e) => setReason(e.target.value)} />
            <button type="submit" className="wg-button" disabled={change.pending} aria-busy={change.pending}>Exclude</button>
            <button type="button" className="wg-button" onClick={() => setAsking(false)}>Cancel</button>
          </form>
        )
        : <span className="vo-inline">{children}<button type="button" className="wg-button" onClick={() => setAsking(true)}>Wrong record</button></span>)}
    </Line>
  );
}

const yesNo = (value: boolean | null | undefined) => (value === true ? "yes" : value === false ? "no" : "");
const fromYesNo = (value: string) => (value === "" ? null : value === "yes");

function YesNo({ id, value, onChange }: { id?: string; value: string; onChange: (value: string) => void }) {
  return <select id={id} value={value} onChange={(e) => onChange(e.target.value)}><option value="">Not recorded</option><option value="yes">Yes</option><option value="no">No</option></select>;
}

/** What the rule reads of a contact beside its day and kind (decision 5). */
function Details({ row, change, onClose }: { row: Row; change: Change; onClose: () => void }) {
  const [form, setForm] = useState({ level: row.level ?? "", started: row.started_by ?? "", asked: yesNo(row.answer_requested), about: yesNo(row.about_obstacle), ours: row.our_side ?? "" });
  const save = (e: FormEvent) => {
    e.preventDefault();
    const body = {
      version: change.goal.version, linked: true, level: (form.level || null) as Row["level"], started_by: (form.started || null) as Row["started_by"],
      answer_requested: fromYesNo(form.asked), about_obstacle: fromYesNo(form.about), our_side: form.ours.trim() || null,
    };
    change.run(() => changes.link(change.goal.objective_id, row.id, body), onClose);
  };
  return (
    <form className="dk-add vo-form" aria-label={`Details of ${row.title}`} onSubmit={save}>
      <Field label="Level of the contact person"><select value={form.level} onChange={(e) => setForm({ ...form, level: e.target.value as typeof form.level })}><option value="">Not recorded</option>{CONTACT_LEVELS.map((l) => <option key={l}>{l}</option>)}</select></Field>
      <Field label="Started by"><select value={form.started} onChange={(e) => setForm({ ...form, started: e.target.value as typeof form.started })}><option value="">Not recorded</option>{Object.entries(STARTED_BY).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></Field>
      <Field label="We asked for an answer"><YesNo value={form.asked} onChange={(asked) => setForm({ ...form, asked })} /></Field>
      <Field label="About the obstacle"><YesNo value={form.about} onChange={(about) => setForm({ ...form, about })} /></Field>
      <Field label="Our side"><input maxLength={200} value={form.ours} onChange={(e) => setForm({ ...form, ours: e.target.value })} /></Field>
      <div className="dk-actions"><button type="submit" className="btn-primary" disabled={change.pending} aria-busy={change.pending}>Save details</button><button type="button" className="wg-button" onClick={onClose}>Cancel</button></div>
    </form>
  );
}

function Linked({ row, change }: { row: Row; change: Change }) {
  const [editing, setEditing] = useState(false);
  const { goal, pending } = change;
  const seen = { version: goal.version };
  return (
    <>
      <Used change={change} title={row.title} facts={factsOf(row)} excluded={row.excluded}
        onExclude={(reason) => () => changes.excludeLink(goal.objective_id, row.id, { ...seen, reason })} onRestore={() => changes.restoreLink(goal.objective_id, row.id, seen)}>
        {row.kind === "contact" && row.type && <button type="button" className="wg-button" aria-expanded={editing} onClick={() => setEditing(!editing)}>Details</button>}
        {!row.by_itself && <button type="button" className="wg-button" disabled={pending} onClick={() => change.run(() => changes.link(goal.objective_id, row.id, { ...seen, linked: false }))}>Unlink</button>}
        {row.kind === "contact" && !row.type && <LinkButton row={row} change={change} word="Set kind" />}
      </Used>
      {editing && <Details row={row} change={change} onClose={() => setEditing(false)} />}
    </>
  );
}

/** Links a row to the goal; a contact without a kind needs one first. */
function LinkButton({ row, change, word = "Link to goal" }: { row: Row; change: Change; word?: string }) {
  const [type, setType] = useState("");
  const needsType = row.kind === "contact" && !row.type;
  const link = (e: FormEvent) => {
    e.preventDefault();
    change.run(() => changes.link(change.goal.objective_id, row.id, { version: change.goal.version, linked: true, ...(needsType ? { type: type as S["GoalLinkIn"]["type"] } : {}) }));
  };
  return (
    <form className="vo-inline" onSubmit={link}>
      {needsType && <select required aria-label={`Kind of contact: ${row.title}`} value={type} onChange={(e) => setType(e.target.value)}><option value="">Kind of contact</option>{CONTACT_TYPES.map((t) => <option key={t}>{t}</option>)}</select>}
      <button type="submit" className="wg-button" disabled={change.pending} aria-busy={change.pending}>{word}</button>
    </form>
  );
}

export function UnlinkedRows({ change }: { change: Change }) {
  const rows = change.goal.not_linked;
  if (rows.length === 0) return null;
  return (
    <section aria-label="Not linked to a goal">
      <h4>Not linked to a goal</h4>
      {rows.map((r) => <Line key={r.id} title={r.title} facts={[factsOf(r), r.why_not].filter(Boolean).join(". ")}>{change.mayChange && !r.why_not && <LinkButton row={r} change={change} />}</Line>)}
    </section>
  );
}

export function LinkedRows({ change }: { change: Change }) {
  const rows = change.goal.linked;
  return (
    <section aria-label="Records used">
      <h4>Records used</h4>
      {rows.length === 0 ? <p className="muted">No contact, promise or escalation is linked to this goal.</p> : rows.map((r) => <Linked key={r.id} row={r} change={change} />)}
    </section>
  );
}

export function StoredRecords({ change, requests }: { change: Change; requests: S["RequestOut"][] }) {
  const { goal } = change;
  if (goal.records.length === 0) return null;
  const seen = { version: goal.version };
  return (
    <section aria-label="Added by us">
      <h4>Added by us</h4>
      {goal.records.map((r) => (
        <Used key={r.id} change={change} title={RECORDS[r.kind as RecordKind]} facts={`${recordText(r, requests, dayMonth)}. ${r.by}, ${dayMonth(r.at)}`} excluded={r.excluded}
          onExclude={(reason) => () => changes.excludeRecord(goal.objective_id, r.id, { ...seen, reason })} onRestore={() => changes.restoreRecord(goal.objective_id, r.id, seen)} />
      ))}
    </section>
  );
}
