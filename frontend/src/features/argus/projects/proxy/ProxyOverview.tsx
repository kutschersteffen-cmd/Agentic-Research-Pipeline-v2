import "./proxy.css";
import { useQuery } from "@tanstack/react-query";
import { projectHref } from "../../../../lib/argusProjects";
import type { Project } from "../../../../types";
import { dateText } from "../../../stewardiq/proxybeacon/votes";
import { SearchList } from "../SearchList";
import { PAST_HREF, PROXY, STEPS, STEP_STATE, count, meetingHref, meetingsQuery, needsPerson, nextHref, standText, until, type Meeting } from "./meetings";

const AHEAD_DAYS = 90; // what the list asks for by default

/** The five steps of a meeting as dots; each says in words what its colour means. */
function StepDots({ meeting }: { meeting: Meeting }) {
  return STEPS.map(([key, label]) => (
    <td key={key} className="pxu-dot">
      <span role="img" aria-label={`${label}: ${STEP_STATE[meeting.steps[key]]}`} title={`${label}: ${STEP_STATE[meeting.steps[key]]}`} data-step={meeting.steps[key]} />
    </td>
  ));
}

export function StandText({ meeting }: { meeting: Meeting }) {
  return <span data-need={needsPerson(meeting) || undefined}>{standText(meeting)}</span>;
}

function Figure({ label, value, note, need }: { label: string; value: string; note?: string; need?: boolean }) {
  return <div className="aprj-figure"><dt>{label}</dt><dd className="mono" data-need={need || undefined}>{value}{note && <small> {note}</small>}</dd></div>;
}

function Figures({ meetings }: { meetings: Meeting[] }) {
  const sum = (of: (m: Meeting) => number) => meetings.reduce((n, m) => n + (m.released_at ? 0 : of(m)), 0);
  const facts = sum((m) => m.facts_missing);
  const reasons = sum((m) => m.reasons_missing);
  const last = new Date(Date.now() + AHEAD_DAYS * 86_400_000).toISOString();
  return (
    <dl className="aprj-figures" aria-label="Key figures">
      <Figure label={`Meetings until ${dateText(last)}`} value={String(meetings.length)} />
      <Figure label="Facts to decide" value={String(facts)} need={facts > 0} />
      <Figure label="Reasons missing" value={String(reasons)} need={reasons > 0} />
      <Figure label="Released" value={String(meetings.filter((m) => m.released_at).length)} note={`of ${meetings.length}`} />
    </dl>
  );
}

function MeetingSteps({ meetings }: { meetings: Meeting[] }) {
  return (
    <section aria-labelledby="pxu-meetings">
      <h2 id="pxu-meetings" className="aprj-sub">Meetings by cut-off date</h2>
      <SearchList label="Meetings" items={meetings} text={(m) => `${m.company} ${standText(m)}`}>
        {(shown) => (
          <table className="plain-table pxu-steps">
            <thead><tr><th scope="col">Company</th>{STEPS.map(([key, label]) => <th key={key} scope="col" className="pxu-dot"><span>{label}</span></th>)}<th scope="col" className="aprj-wide-only">Cut-off</th><th scope="col">Status</th></tr></thead>
            <tbody>
              {shown.map((m) => (
                <tr key={m.meeting_id}>
                  <th scope="row"><a href={meetingHref(m.meeting_id)}>{m.company}</a></th>
                  <StepDots meeting={m} />
                  <td className="mono aprj-wide-only">{until(m)}</td>
                  <td><StandText meeting={m} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </SearchList>
    </section>
  );
}

function NeedsYou({ meetings }: { meetings: Meeting[] }) {
  const waiting = meetings.filter(needsPerson);
  return (
    <section aria-labelledby="pxu-needs">
      <h2 id="pxu-needs" className="aprj-sub">Needs you</h2>
      {waiting.length === 0 ? <p className="muted">Nothing waits for a person.</p> : (
        <SearchList label="Meetings that need you" items={waiting} text={(m) => m.company}>
          {(shown) => (
            <table className="plain-table">
              <thead><tr><th scope="col">What</th><th scope="col">Until</th><th scope="col"><span className="visually-hidden">Action</span></th></tr></thead>
              <tbody>
                {shown.map((m) => (
                  <tr key={m.meeting_id}>
                    <td className="pxu-wrap"><strong>{m.company}:</strong> {standText(m).toLowerCase()}</td>
                    <td className="mono">{until(m)}</td>
                    <td className="pxu-end"><a className="button-link secondary" href={nextHref(m)} aria-label={`Open ${m.company}: ${standText(m).toLowerCase()}`}>Open</a></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </SearchList>
      )}
    </section>
  );
}

/** `#/argus/projects/proxy-usa`: the coming meetings of the project's companies, how far each is, and what needs a person. */
export function ProxyOverview({ project }: { project: Project }) {
  const meetings = useQuery(meetingsQuery());
  if (project.universe.length === 0) return <p className="scr-empty">This project has no companies yet. <a href={projectHref(PROXY, "setup")}>Choose them in Setup</a>.</p>;
  if (meetings.isError) return <p className="error-text" role="alert">The meetings could not be loaded: {meetings.error.message}.</p>;
  if (!meetings.data) return <p className="muted loading" role="status">Loading…</p>;
  return (
    <div className="aprj-body">
      <p className="muted">{count(project.universe.length, "company", "companies")}. ARP gives a recommendation and never votes.</p>
      <Figures meetings={meetings.data} />
      {meetings.data.length === 0
        ? <p className="scr-empty">None of these companies has a meeting in the next {AHEAD_DAYS} days. <a href={PAST_HREF}>See the last 12 months</a>.</p>
        : <><MeetingSteps meetings={meetings.data} /><NeedsYou meetings={meetings.data} /></>}
    </div>
  );
}
