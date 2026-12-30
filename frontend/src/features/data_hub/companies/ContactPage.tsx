import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { CompanyLogo } from "../../../components/ui/CompanyLogo";
import { PANEL_DOCKED, useContextSelection, useShowPanel, type PanelSelection } from "../../../lib/contextPanel";
import { dayMonth } from "../../../lib/issuer360";
import { useMe } from "../../../lib/reviewer";
import { useReportScreenTitle } from "../../../lib/screenTitle";
import { AddAnswers } from "./AddAnswers";
import { useLedgerTab, useStewardshipPage } from "./companyQueries";
import { Details } from "./Details";
import { ExportStewardship } from "./ExportStewardship";
import { ownMeetings, contactPath, dueText, kindText, SENT_TEXT, summaryOf, titleOf, type Contact, type Engagement, type Page } from "./stewardshipPage";
import type { Meeting } from "./companyStewardship";
import "./companyStewardship.css";
import { Icon } from "../../../components/Icon";
import { apiMessage } from "../../../lib/apiError";

function Points({ points }: { points: Contact["points"] }) {
  if (!points.length) return null;
  return (
    <section className="wb-section">
      <h2>Points discussed</h2>
      <table className="co-table st-plain st-halves">
        <thead><tr><th scope="col">Our question</th><th scope="col">Answer</th></tr></thead>
        <tbody>{points.map((p, i) => <tr key={i}><td>{p.question}</td><td>{p.answer || <span className="muted">Not answered</span>}</td></tr>)}</tbody>
      </table>
    </section>
  );
}

function WordForWord({ title, text, by }: { title: string; text: string | null; by?: string }) {
  if (!text) return null;
  return <section className="wb-section"><div className="st-head"><h2>{title}</h2>{by && <span className="muted">{by}</span>}</div><p className="st-text">{text}</p></section>;
}

/** Our votes at the shareholder meeting this contact belongs to: the one held on the same day. */
function HowWeVoted({ contact, meetings }: { contact: Contact; meetings: Meeting[] }) {
  const meeting = contact.kind === "shareholder_meeting" && ownMeetings(meetings).find((m) => m.meeting_date?.slice(0, 10) === contact.date);
  if (!meeting) return null;
  const against = meeting.items.filter((i) => i.against_management);
  const others = meeting.items.length - against.length;
  return (
    <section className="wb-section">
      <div className="st-head"><h2>How we voted</h2>{against.length > 0 && <span className="muted">{others} other {others === 1 ? "item" : "items"}</span>}</div>
      {against.length === 0 ? <p>{others} {others === 1 ? "item" : "items"}, no vote against management.</p> : (
        <table className="co-table st-plain st-halves">
          <thead><tr><th scope="col">Resolution</th><th scope="col">Our reason</th><th scope="col">Our vote</th></tr></thead>
          <tbody>{against.map((i, n) => <tr key={n}><td>{i.description ?? "—"}</td><td>{i.rationale ?? <span className="muted">No reason stored</span>}</td><td><b>{i.vote ? i.vote.charAt(0).toUpperCase() + i.vote.slice(1).toLowerCase() : "—"}</b></td></tr>)}</tbody>
        </table>
      )}
    </section>
  );
}

type Row = { what: string; detail: ReactNode; date: string | null };

function WhatFollowed({ contact: c, engagement: e, next, companyRef }: { contact: Contact; engagement: Engagement; next?: Contact; companyRef: string }) {
  const rows: Row[] = [
    ...(c.step_after ? [{ what: "Step", detail: c.step_before ? `${c.step_before}, now ${c.step_after}` : c.step_after, date: c.date }] : []),
    ...e.promises.filter((p) => p.contact_id === c.contact_id).map((p) => ({ what: "Promise", detail: p.due ? `${p.text}. ${dueText(p.due)}` : p.text, date: p.made_at })),
    ...(next ? [{ what: "Next contact", detail: <a href={contactPath(companyRef, next.contact_id)}>{titleOf(next)}</a>, date: next.date }] : []),
    { what: "Case study", detail: <a href={`#/stewardiq/reports/case-studies/${encodeURIComponent(e.company_id)}/${encodeURIComponent(e.engagement_id)}`}>{e.theme}</a>, date: null },
  ];
  return (
    <section className="wb-section">
      <h2>What followed</h2>
      <table className="co-table st-plain st-followed">
        <thead><tr><th scope="col">What</th><th scope="col">Detail</th><th scope="col">Date</th></tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}><td>{r.what}</td><td>{r.detail}</td><td className="mono">{r.date && dayMonth(r.date)}</td></tr>)}</tbody>
      </table>
    </section>
  );
}

function File({ file }: { file: string | null }) {
  if (!file) return null;
  return <section className="wb-section"><h2>File</h2><p>{/^https?:\/\//.test(file) ? <a href={file} target="_blank" rel="noopener noreferrer">Open the file ↗</a> : file}</p></section>;
}

function ContactDetails({ contact: c, engagement: e }: { contact: Contact; engagement: Engagement }) {
  // `objectives` holds the active ones only: a contact on a closed objective shows none rather than another one.
  const [only, ...others] = e.objectives;
  const objective = c.objective_id ? e.objectives.find((o) => o.objective_id === c.objective_id) : others.length ? undefined : only;
  return (
    <Details rows={[
      ["Date", c.date && dayMonth(c.date)],
      ["Length", c.minutes && `${c.minutes} minutes`],
      ["Place", c.place],
      ["With", c.with_whom],
      ["Our side", c.our_side],
      ["Theme", c.theme],
      ["Objective", objective?.description],
      ["Target date", objective?.target_date && dayMonth(objective.target_date)],
      ["Measured by", objective?.measured_by],
      ["Step after", c.step_after],
      ["Written by", c.logged_by],
      ["Source", c.simulated && "Example data"],
    ]} />
  );
}

function Loaded({ companyRef, companyId, name, page, meetings, contactId }: { companyRef: string; companyId: string; name: string; page: Page; meetings: Meeting[]; contactId: string }) {
  const at = page.contacts.findIndex((c) => c.contact_id === contactId);
  const contact: Contact | undefined = page.contacts[at];
  const engagement = page.engagements.find((e) => e.engagement_id === contact?.engagement_id);
  const [form, setForm] = useState<{ kind: "export" | "answers"; contactId: string }>(); // the form open in the panel
  const shownForm = form?.contactId === contactId ? form.kind : undefined;
  const selection = useMemo<PanelSelection | null>(() => {
    if (!contact || !engagement) return null;
    if (!shownForm) return { title: "Details", detail: name, tabs: {}, panes: [{ id: "contact", label: "Details", content: <ContactDetails contact={contact} engagement={engagement} /> }] };
    const done = () => setForm(undefined);
    if (shownForm === "answers") {
      return { title: "Add answers", detail: name, tabs: {}, clearOnEscape: done, panes: [{ id: "answers", label: "Answers", content: <AddAnswers companyId={companyId} contact={contact} onDone={done} /> }] };
    }
    const content = <ExportStewardship companyId={companyId} name={name} contact={{ id: contact.contact_id, date: contact.date }} onCancel={done} />;
    return { title: "Export", detail: name, tabs: {}, clearOnEscape: done, panes: [{ id: "export", label: "File", content }] };
  }, [contact, engagement, shownForm, companyId, name]);
  useContextSelection(selection);
  const showPanel = useShowPanel();
  const openForm = (kind: "export" | "answers") => { setForm({ kind, contactId }); showPanel(); };
  const me = useMe();
  const mayAct = !!me && me.role !== "viewer";
  const shownId = selection && contactId;
  const openPanel = useRef(showPanel);
  openPanel.current = showPanel;
  // Beside the page the details open with each contact (a change of route closes them); on a narrow screen the panel would cover the page.
  useEffect(() => { if (shownId && window.matchMedia(PANEL_DOCKED).matches) openPanel.current(); }, [shownId]);

  const back = <a href={`#/companies/${encodeURIComponent(companyRef)}/stewardship`}>Stewardship page</a>;
  if (!contact || !engagement) return <p>Contact not found. {back}</p>;
  const go = (label: string, to: Contact | undefined) => <button type="button" disabled={!to} onClick={() => { window.location.hash = contactPath(companyRef, to!.contact_id); }}>{label}</button>;
  const summary = summaryOf(contact);
  return (
    <div className="cs-page">
      <div className="st-head st-contact-nav">{back}<div className="scr-actions">{mayAct && <button type="button" className="secondary" aria-pressed={shownForm === "export"} onClick={() => openForm("export")}><Icon name="Download" />Export</button>}{go("Earlier", page.contacts[at + 1])}{go("Later", page.contacts[at - 1])}</div></div>
      <p className="muted">{[kindText(contact), contact.date && dayMonth(contact.date)].filter(Boolean).join(", ")}</p>
      <h2 className="st-title">{titleOf(contact)}</h2>
      {summary && <p className="st-summary">{summary}</p>}
      <Points points={contact.points} />
      {mayAct && engagement.open && contact.points.some((p) => !p.answer) && <p><button type="button" className="secondary" aria-pressed={shownForm === "answers"} onClick={() => openForm("answers")}><Icon name="Add" />Add answers later</button></p>}
      <WordForWord title="Notes" text={contact.notes} by={[contact.logged_by && `Written by ${contact.logged_by}`, contact.date && dayMonth(contact.date)].filter(Boolean).join(", ")} />
      <WordForWord title={SENT_TEXT[contact.kind] ?? "Text"} text={contact.sent_text} />
      <HowWeVoted contact={contact} meetings={meetings} />
      <WhatFollowed contact={contact} engagement={engagement} next={page.contacts.slice(0, at).reverse().find((c) => c.engagement_id === contact.engagement_id)} companyRef={companyRef} />
      <File file={contact.file} />
    </div>
  );
}

/** `#/companies/<ref>/stewardship/<contact id>` (spec company-stewardship-page): everything stored about one contact. */
export function ContactPage({ companyRef, contactId }: { companyRef: string; contactId: string }) {
  const ledger = useLedgerTab(companyRef, "profile");
  const head = ledger.data?.head;
  const { page, meetings } = useStewardshipPage(head?.id);
  useReportScreenTitle(head?.name ?? null);
  const error = ledger.error ?? page.error ?? meetings.error;
  return (
    <div className="page wb-page">
      <header className="page-bar">{head && <CompanyLogo company={head.id} name={head.name} size="page" />}<h1>{head?.name ?? "Company"}</h1></header>
      {error ? <p className="error-text" role="alert">{apiMessage(error)}</p>
        : !head || !page.data || !meetings.data ? <p className="muted loading" role="status">Loading…</p>
        : <Loaded companyRef={companyRef} companyId={head.id} name={head.name} page={page.data} meetings={meetings.data} contactId={contactId} />}
    </div>
  );
}
