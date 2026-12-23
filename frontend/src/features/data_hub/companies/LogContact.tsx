import { useMutation } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useMe } from "../../../lib/reviewer";
import type { S } from "../../../types";
import { logContact } from "./api";
import { useStewardshipChanged, useStewardshipPage } from "./companyQueries";
import { byNewestContact, contactPath, dated, KIND_WORDS, SENT_TEXT, today, wasDue, type Engagement } from "./stewardshipPage";
import "./companyPanel.css";

type Kind = S["ContactIn"]["kind"];
type Point = S["PointIn"];
const KINDS: Kind[] = ["call", "meeting", "email", "letter", "shareholder_meeting"];
const NO_POINT: Point = { question: "", answer: "" };

type Props = {
  companyRef: string; companyId: string; kind?: Kind; date?: string; onClose: () => void;
  /** The engagement the form starts on, else the one with the newest contact. */
  engagementId?: string;
  /** Stays on the page it was opened from; else the stored contact's page opens. */
  stay?: boolean;
};

const emptyForm = (engagement: string, kind: Kind = "call", date = today()) => ({
  engagement, kind, date, title: "", with: "", summary: "", notes: "",
  answered: false, stepDone: null as boolean | null, sentText: "", promise: "", promiseDue: "", nextStep: "", nextStepDue: "", place: "", minutes: "", ourSide: "",
});
/** What was typed and not saved yet, per user, company and start kind. Kept outside React, because the form is gone whenever the
 * panel shows something else or a contact's page is opened. */
const drafts = new Map<string, { form: ReturnType<typeof emptyForm>; points: Point[] }>();

function Points({ points, onChange }: { points: Point[]; onChange: (points: Point[]) => void }) {
  const set = (at: number, change: Partial<Point>) => onChange(points.map((p, i) => (i === at ? { ...p, ...change } : p)));
  return (
    <fieldset className="co-points">
      <legend>Questions and answers</legend>
      {points.map((p, i) => (
        <div key={i}>
          <textarea rows={2} aria-label={`Question ${i + 1}`} placeholder="Our question" required={!!p.answer} value={p.question} onChange={(e) => set(i, { question: e.target.value })} />
          <textarea rows={2} aria-label={`Answer ${i + 1}`} placeholder="Their answer" value={p.answer ?? ""} onChange={(e) => set(i, { answer: e.target.value })} />
        </div>
      ))}
      <button type="button" className="secondary" onClick={() => onChange([...points, NO_POINT])}>Add question</button>
    </fieldset>
  );
}

function ContactForm({ companyRef, companyId, engagements, onClose, ...start }: Props & { engagements: Engagement[] }) {
  const draftKey = `${useMe()?.name}:${companyId}:${start.engagementId ?? ""}:${start.kind ?? ""}`;
  const [form, setForm] = useState(drafts.get(draftKey)?.form ?? emptyForm(start.engagementId ?? engagements[0].engagement_id, start.kind, start.date));
  const [points, setPoints] = useState(drafts.get(draftKey)?.points ?? [NO_POINT]);
  const [opened] = useState({ form, points });
  useEffect(() => {
    if (form !== opened.form || points !== opened.points) drafts.set(draftKey, { form, points }); // only once something was typed
  }, [draftKey, form, points, opened]);
  const close = () => { drafts.delete(draftKey); onClose(); };
  const changed = useStewardshipChanged(companyId);
  const sentLabel = SENT_TEXT[form.kind]; // a letter, an e-mail or a shareholder meeting: we sent or read out a text, and may have no answer
  const planned = engagements.find((e) => e.engagement_id === form.engagement)?.next_step;
  const stepDone = form.stepDone ?? wasDue(planned, form.date);
  const save = useMutation({
    mutationFn: () => logContact(companyId, {
      engagement_id: form.engagement, kind: form.kind, date: form.date, title: form.title, summary: form.summary,
      with_whom: form.with || null, notes: form.notes || null, points: points.filter((p) => p.question.trim()),
      answered: !!sentLabel && form.answered, sent_text: (sentLabel && form.sentText) || null,
      promise: dated(form.promise, form.promiseDue), next_step: dated(form.nextStep, form.nextStepDue), next_step_done: !!planned && stepDone,
      place: form.place || null, minutes: form.minutes ? Number(form.minutes) : null, our_side: form.ourSide || null,
    }),
    onSuccess: async ({ contact_id }) => { await changed(); close(); if (!start.stay) window.location.hash = contactPath(companyRef, contact_id); },
  });

  type Text = Exclude<keyof typeof form, "answered" | "stepDone">;
  const bind = (name: Text) => ({ value: form[name], onChange: (e: { target: { value: string } }) => setForm({ ...form, [name]: e.target.value }) });
  const field = (label: string, control: ReactNode) => <label className="field-label">{label}{control}</label>;
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  return (
    <form className="co-form" onSubmit={submit}>
      {field("Theme", <select value={form.engagement} onChange={(e) => setForm({ ...form, engagement: e.target.value, stepDone: null })}>{engagements.map((e) => <option key={e.engagement_id} value={e.engagement_id}>{e.theme}</option>)}</select>)}
      {field("Kind", <select {...bind("kind")}>{KINDS.map((k) => <option key={k} value={k}>{KIND_WORDS[k]}</option>)}</select>)}
      {field("Date", <input required type="date" max={today()} {...bind("date")} />)}
      {field("Title", <input required pattern=".*\S.*" {...bind("title")} />)}
      {field("With", <input {...bind("with")} />)}
      {field("Summary", <textarea required rows={3} {...bind("summary")} />)}
      <Points points={points} onChange={setPoints} />
      {field("Notes", <textarea rows={5} {...bind("notes")} />)}
      {sentLabel && field(sentLabel, <textarea rows={5} {...bind("sentText")} />)}
      {sentLabel && <label className="co-tick"><input type="checkbox" checked={form.answered} onChange={(e) => setForm({ ...form, answered: e.target.checked })} />The company answered</label>}
      {field("Promise", <input required={!!form.promiseDue} {...bind("promise")} />)}
      {field("Due", <input type="date" aria-label="Promise due" {...bind("promiseDue")} />)}
      {planned && !form.nextStep.trim() && <label className="co-tick"><input type="checkbox" checked={stepDone} onChange={(e) => setForm({ ...form, stepDone: e.target.checked })} />Planned step “{planned.text}” is done</label>}
      {field("Next step", <input required={!!form.nextStepDue} {...bind("nextStep")} />)}
      {field("Due", <input type="date" aria-label="Next step due" {...bind("nextStepDue")} />)}
      <details>
        <summary>More details</summary>
        <div className="co-form">
          {field("Place", <input {...bind("place")} />)}
          {field("Minutes", <input type="number" min={1} step={1} {...bind("minutes")} />)}
          {field("Our side", <input {...bind("ourSide")} />)}
        </div>
      </details>
      {save.isError && <p className="error-text" role="alert">{save.error.message}</p>}
      <div className="row-actions">
        <button type="submit" disabled={save.isPending} aria-busy={save.isPending}>Save</button>
        <button type="button" className="secondary" onClick={close}>Cancel</button>
      </div>
    </form>
  );
}

/** The form behind `Log contact` and `Log questions and statement` (spec company-stewardship-page, slice 2). */
export function LogContact(props: Props) {
  const { page } = useStewardshipPage(props.companyId);
  if (page.error) return <p className="error-text" role="alert">{page.error.message}</p>;
  if (!page.data) return <p className="muted loading" role="status">Loading…</p>;
  const open = byNewestContact(page.data).filter((e) => e.open);
  if (!open.length) return <p className="muted">Start an engagement first.</p>;
  return <ContactForm {...props} engagements={open} />;
}
