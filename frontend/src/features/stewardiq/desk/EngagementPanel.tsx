import { useState } from "react";
import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import { isUpcoming } from "../../data_hub/companies/companyStewardship";
import { useIssuerMeetings } from "../../data_hub/companies/companyQueries";
import { pagePath } from "../case_studies/caseStudies";
import type { S } from "../../../types";
import { actions, useEngagementChange } from "./engagementApi";
import { millions } from "./engagementList";
import { VIEWS, type OnePage } from "./engagements";

type Answer = S["AnswerViewIn"]["answer"];
type FormProps = { page: OnePage; onDone: () => void };

/** The next meeting that is known, else the last one. */
export function meetingDay(meetings: S["IssuerMeeting"][]): string | null {
  const next = meetings.filter(isUpcoming).map((m) => m.meeting_date!).sort()[0];
  return next ?? meetings.flatMap((m) => m.meeting_date ?? []).sort().at(-1) ?? null;
}

function Buttons({ save, pending, error, onDone }: { save: string; pending: boolean; error: unknown; onDone: () => void }) {
  return (
    <>
      {error ? <p className="error-text" role="alert">{detailOf(error)}</p> : null}
      <div className="row-actions">
        <button type="submit" className="btn-primary" disabled={pending} aria-busy={pending}>{save}</button>
        <button type="button" className="secondary" onClick={onDone}>Cancel</button>
      </div>
    </>
  );
}

function AskView({ page, onDone }: FormProps) {
  const [to, setTo] = useState("");
  const [question, setQuestion] = useState("Does this change your view of the holding?");
  const save = useEngagementChange(page.engagement_id);
  return (
    <form className="co-form" onSubmit={(e) => { e.preventDefault(); save.mutate(() => actions.askView(page.engagement_id, { to, question }), { onSuccess: onDone }); }}>
      <label className="field-label">To<input required autoFocus placeholder="Name of the colleague" value={to} onChange={(e) => setTo(e.target.value)} /></label>
      <label className="field-label">Question<textarea rows={3} required value={question} onChange={(e) => setQuestion(e.target.value)} /></label>
      <p className="muted">ARP sends nothing. The answer is entered here.</p>
      <Buttons save="Ask" pending={save.isPending} error={save.error} onDone={onDone} />
    </form>
  );
}

function AnswerView({ page, onDone }: FormProps) {
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [text, setText] = useState("");
  const save = useEngagementChange(page.engagement_id);
  return (
    <form className="co-form" onSubmit={(e) => { e.preventDefault(); if (answer) save.mutate(() => actions.answerView(page.engagement_id, { answer, text }), { onSuccess: onDone }); }}>
      <fieldset className="co-stack">
        <legend>Answer</legend>
        {(Object.keys(VIEWS) as Answer[]).map((id) => <label key={id}><input type="radio" name="view" required checked={id === answer} onChange={() => setAnswer(id)} />{VIEWS[id]}</label>)}
      </fieldset>
      <label className="field-label">Comment<textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} /></label>
      <Buttons save="Save" pending={save.isPending} error={save.error} onDone={onDone} />
    </form>
  );
}

function View({ page, mayChange }: { page: OnePage; mayChange: boolean }) {
  const [form, setForm] = useState<"ask" | "answer" | null>(null);
  const view = page.investment_view;
  const done = () => setForm(null);
  return (
    <section>
      <h3>Investment view</h3>
      {view && <p>{view.question}<small>Asked {view.to} on {dayMonth(view.asked_at)}</small></p>}
      {view?.answer && <p><b>{VIEWS[view.answer]}</b>{view.text && <><br />{view.text}</>}<small>Entered by {view.answered_by} on {dayMonth(view.answered_at!)}</small></p>}
      {form === "ask" && <AskView page={page} onDone={done} />}
      {form === "answer" && <AnswerView page={page} onDone={done} />}
      {mayChange && !form && (
        <div className="row-actions">
          {view && !view.answer && <button type="button" className="secondary" onClick={() => setForm("answer")}>Enter the answer</button>}
          <button type="button" className="secondary" onClick={() => setForm("ask")}>{view ? "Ask again" : "Ask for their view"}</button>
        </div>
      )}
    </section>
  );
}

function HandOver({ page }: { page: OnePage }) {
  const [open, setOpen] = useState(false);
  const [lead, setLead] = useState("");
  const [note, setNote] = useState("");
  const save = useEngagementChange(page.engagement_id);
  const done = () => { setOpen(false); setLead(""); setNote(""); };
  if (!open) return <button type="button" className="secondary" onClick={() => setOpen(true)}>Hand over</button>;
  return (
    <form className="co-form" onSubmit={(e) => { e.preventDefault(); save.mutate(() => actions.handOver(page.engagement_id, { lead, note }), { onSuccess: done }); }}>
      <h3>Hand over</h3>
      <label className="field-label">New lead<input required autoFocus value={lead} onChange={(e) => setLead(e.target.value)} /></label>
      <label className="field-label">Note<textarea rows={2} placeholder="Optional" value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <Buttons save="Save" pending={save.isPending} error={save.error} onDone={done} />
    </form>
  );
}

/** What stands beside an engagement: the holding, the view of the investment team, and the ways on. */
export function EngagementPanel({ page, mayChange }: { page: OnePage; mayChange: boolean }) {
  const company = page.company_uuid ?? undefined;
  const meetings = useIssuerMeetings(company);
  const meeting = meetings.data && meetingDay(meetings.data);
  const facts: [string, string][] = [
    ...(page.held_eur === null ? [] : [["Held", page.portfolios ? `€${millions(page.held_eur)}m` : "Not held"], ["Portfolios", String(page.portfolios ?? 0)]] as [string, string][]),
    ...(meeting ? [["Shareholder meeting", dayMonth(meeting)]] as [string, string][] : []),
  ];
  return (
    <div className="dk-profile">
      <div>
        <dl className="dk-holding">{facts.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
        {company && page.held_eur === null && <p className="muted">You may not see holdings.</p>}
      </div>
      <View page={page} mayChange={mayChange} />
      <p className="dk-links">
        <a href={pagePath(page.company_id, page.engagement_id)}>Case study</a>
        {company && <a href={`#/companies/${encodeURIComponent(company)}/stewardship`}>Open company</a>}
      </p>
      {mayChange && <HandOver page={page} />}
    </div>
  );
}
