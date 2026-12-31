import { useState } from "react";
import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import { useMe } from "../../../lib/reviewer";
import { useListSearch } from "../../../lib/useListSearch";
import type { S } from "../../../types";
import { Frame, Waiting } from "./DeskPage";
import { engagementPath, newEngagementPath } from "./engagements";
import { hours, mailText, meetingsOf, NONE, OPEN, ORDER, REMINDERS_PAGE, STATES, whenText, type Meeting, type State } from "./tracker";
import { TrackerForm, type Act } from "./TrackerForms";
import { tracker, useTracker, useTrackerChange } from "./trackerApi";
import { Icon } from "../../../components/Icon";
import { EmptyCard } from "../../../components/EmptyCard";
import { Fold } from "../../../components/workbench/Fold";
import { GAP } from "../../../lib/gap";

type Open = (act: Act, meeting: Meeting) => void;
type Change = ReturnType<typeof useTrackerChange>;

function Actions({ m, open, change }: { m: Meeting; open: Open; change: Change }) {
  const link = (act: Act, text: string) => <button type="button" className="link-button" onClick={() => open(act, m)}>{text}</button>;
  if (m.state === "missing")
    return <><button type="button" className="wg-button" onClick={() => open("create", m)}><Icon name="Add" />Create entry</button>{link("link", "Link entry")}{link("dismiss", "Not an engagement")}</>;
  if (m.state === "to_check") return <><button type="button" className="wg-button" onClick={() => open("assign", m)}>Is an engagement</button>{link("dismiss", "Not an engagement")}</>;
  if (m.state === "upcoming") {
    if (!m.company_uuid) return <button type="button" className="wg-button" onClick={() => open("assign", m)}>Choose company</button>;
    return <a className="wg-button" href={m.engagement_id ? engagementPath(m.engagement_id, "prepare") : newEngagementPath(m.company_uuid)}>{m.engagement_id ? "Prepare" : "New engagement"}</a>;
  }
  if (m.state === "in_tracker" && !m.entry?.linked_by) return null; // found by the control; nothing to take back
  return <button type="button" className="link-button" disabled={change.isPending} onClick={() => change.mutate(() => tracker.reopen(m.id))}>Take back</button>;
}

/** Below the title: who was there, then what the control knows. */
function Standing({ m, page, open, mayChange }: { m: Meeting; page: S["TrackerPage"]; open: Open; mayChange: boolean }) {
  if (m.state === "in_tracker" && m.entry) return <small>{[m.entry.subject || null, m.entry.id, m.entry.linked_by ? `linked by ${m.entry.linked_by}` : `entered ${dayMonth(m.entry.day)}`].filter(Boolean).join(GAP)}</small>;
  if (m.state === "dismissed" && m.dismissed) return <small>{m.dismissed.reason}{GAP}{m.dismissed.by}, {dayMonth(m.dismissed.at)}</small>;
  const mail = m.state === "missing" ? mailText(m, page.reminders_on, dayMonth) : "";
  return (
    <>
      {m.topics.length > 0 && m.state !== "to_check" && <small>Open topics: {m.topics.join(", ")}</small>}
      {m.problem && <small>{m.problem}{m.state === "missing" && mayChange && <>{GAP}{page.team.length > 0 ? <button type="button" className="link-button" onClick={() => open("lead", m)}>Choose lead</button> : <a href={REMINDERS_PAGE}>Set up the team</a>}</>}</small>}
      {m.state === "missing" && m.create_unsure && <small className="dk-amber">Not known if the entry was created. Look in Aladdin.</small>}
      {mail && <small>{mail}</small>}
    </>
  );
}

function Rows({ state, page, open, mayChange }: { state: State; page: S["TrackerPage"]; open: Open; mayChange: boolean }) {
  const meetings = meetingsOf(page.meetings, state);
  const { shown, search } = useListSearch(meetings, (m) => `${m.company ?? ""} ${m.title} ${m.lead ?? ""}`, `Search ${STATES[state].toLowerCase()}`);
  const change = useTrackerChange();
  if (meetings.length === 0) return <p className="muted">{NONE[state]}</p>;
  return (
    <>
      {search}
      <div className={meetings.length > 10 ? "scroll-box" : undefined}>
        <table className="co-table dk-table dk-plain dk-today dk-tracker">
          <thead><tr><th scope="col" className="dk-company">Company</th><th scope="col">Meeting</th><th scope="col" className="dk-day">When</th><th scope="col" className="dk-led">Lead</th><th aria-label="Action" className="dk-act" /></tr></thead>
          <tbody>
            {shown.map((m) => (
              <tr key={m.id}>
                <td className="dk-company">{m.company && m.engagement_id ? <a href={engagementPath(m.engagement_id)}>{m.company}</a> : m.company ?? "Not recognised"}</td>
                <td>{m.web_link ? <a href={m.web_link} target="_blank" rel="noreferrer">{m.title}</a> : m.title}{m.people.length > 0 && <small>{m.people.join(", ")}</small>}<Standing m={m} page={page} open={open} mayChange={mayChange} /></td>
                <td className="dk-day"><span className={state === "missing" ? "dk-amber" : undefined}>{dayMonth(m.day)}</span><small>{whenText(m.day)}</small><small>{hours(m)}</small></td>
                <td className="dk-led">{m.lead ?? "—"}</td>
                <td className="dk-act">{mayChange && <Actions m={m} open={open} change={change} />}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {change.isError && <p className="error-text" role="alert">{detailOf(change.error)}</p>}
    </>
  );
}

const CARDS = {
  Outlook: { icon: "Meeting", text: "Company meetings and mails from the shared mailbox appear on the engagement." },
  Aladdin: { icon: "Portfolio", text: "Research notes go to Aladdin when an engagement changes." },
} as const;

/** The state of a connection in a word: what it last read, or why it does not. */
function Status({ on, text, wrong }: { on: boolean; text: string; wrong?: boolean }) {
  return <span className="dk-status" data-on={on || undefined} data-wrong={wrong || undefined}><i aria-hidden="true" />{text}</span>;
}

/** Outlook, Aladdin and the reminders as three cards: what each does and whether it runs. */
function Connections({ page, mayChange }: { page: S["TrackerPage"]; mayChange: boolean }) {
  const check = useTrackerChange();
  const ready = page.connections.every((c) => c.needs.length === 0);
  return (
    <>
      <div className="dk-cards">
        {page.connections.map(({ name, needs, reading }) => {
          const card = CARDS[name as keyof typeof CARDS];
          const off = needs.length > 0;
          const read = reading.error ?? (reading.at ? `Read ${dayMonth(reading.at)}, ${new Date(reading.at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}` : "Not read yet");
          return (
            <section key={name} className="dk-card" data-box="card" aria-label={name}>
              <header><b>{card && <Icon name={card.icon} />}{name}</b><Status on={!off && !reading.error} text={off ? "Not connected" : read} wrong={!off && !!reading.error} /></header>
              <p>{card?.text}</p>
              {off && <footer className="muted">Your administrator connects this once.</footer>}
            </section>
          );
        })}
        <section className="dk-card" data-box="card" aria-label="Reminders">
          <header><b><Icon name="Alert" />Reminders</b><Status on={page.reminders_on} text={page.reminders_on ? "On" : "Off"} /></header>
          <p>Promises and next steps that are due come up in the Inbox.</p>
          <footer><a className="button-link secondary" href={REMINDERS_PAGE}><Icon name="Settings" />{page.reminders_on ? "Reminder settings" : "Turn on in Settings"}</a></footer>
        </section>
      </div>
      {ready && mayChange && <p><button type="button" className="wg-button" disabled={page.checking || check.isPending} aria-busy={page.checking} onClick={() => check.mutate(tracker.check)}><Icon name="Refresh" />{page.checking ? "Checking…" : "Check now"}</button></p>}
      {check.isError && <p className="error-text" role="alert">{detailOf(check.error)}</p>}
    </>
  );
}

function SetUp({ connections }: { connections: S["Connection"][] }) {
  return (
    <Fold title="For the administrator" summary="Where the connections are set up">
      <p>Your administrator enters these settings in <code>backend/.env</code> and restarts ARP. How to get them: <code>docs/OUTLOOK_ALADDIN.md</code>.</p>
      <ul className="dk-setup">
        {connections.map((c) => <li key={c.name} data-done={c.needs.length === 0 || undefined}><i aria-hidden="true" /><p><b>{c.name}</b><small>{c.needs.length === 0 ? "Done" : c.needs.join(", ")}</small></p></li>)}
      </ul>
    </Fold>
  );
}

function Loaded({ page, mayChange }: { page: S["TrackerPage"]; mayChange: boolean }) {
  const [picked, setPicked] = useState<State | null>(null);
  const [acting, setActing] = useState<{ act: Act; id: string } | null>(null);
  const meeting = acting && page.meetings.find((m) => m.id === acting.id);
  if (acting && meeting) return <TrackerForm act={acting.act} meeting={meeting} team={page.team} onDone={() => setActing(null)} />;
  const needs = page.connections.some((c) => c.needs.length > 0);
  const count = (state: State) => page.meetings.filter((m) => m.state === state).length;
  const shown = picked ? [picked] : OPEN.filter((s) => s === "missing" || count(s) > 0);
  return (
    <div className="dk-engagement">
      <p className="page-sub">Connect the calendar and Aladdin, and ARP keeps meetings and notes in step with the engagements.</p>
      <Connections page={page} mayChange={mayChange} />
      <h2>Matched meetings</h2>
      {page.meetings.length === 0 ? (
        <EmptyCard title="No meetings yet" text={needs ? "They appear here once Outlook is connected. Until then you log a contact on the engagement." : "No meeting of the last 60 days or the next 90 days was found."}>
          <a className="button-link" href="#/stewardiq/log"><Icon name="Add" />Log a contact</a>
        </EmptyCard>
      ) : (
        <>
          <div className="dk-cats dk-states" role="group" aria-label="State">
            {ORDER.map((s) => <button key={s} type="button" aria-pressed={s === picked} data-late={(s === "missing" && count(s) > 0) || undefined} onClick={() => setPicked(s === picked ? null : s)}><b>{count(s)}</b>{STATES[s]}</button>)}
          </div>
          {shown.map((s) => <section key={s}><h3>{STATES[s]}</h3><Rows state={s} page={page} open={(act, m) => setActing({ act, id: m.id })} mayChange={mayChange} /></section>)}
        </>
      )}
      {needs && <SetUp connections={page.connections} />}
    </div>
  );
}

/** `#/stewardiq/tracker` (spec outlook-tracker-control): engagement meetings in Outlook against the entries in Aladdin. */
export function TrackerPage() {
  const me = useMe();
  const page = useTracker();
  return (
    <Frame title="Outlook & Tracker">
      <Waiting query={page} />
      {page.data && <Loaded page={page.data} mayChange={!!me && me.role !== "viewer"} />}
    </Frame>
  );
}
