import type { ReactNode } from "react";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import type { S } from "../../../types";
import { meetingName } from "../../data_hub/companies/companyStewardship";
import { useStewardshipPage } from "../../data_hub/companies/companyQueries";
import { byYear, contactPath, isTalk, kindText, lastContact, ownMeetings, summaryOf, titleOf, votesText, type Contact, type Page } from "../../data_hub/companies/stewardshipPage";
import { emissions, historyText, isPastYear, millions, themesText, type List, type Listed } from "./engagementList";
import { newEngagementPath } from "./engagements";
import { StageDots } from "./StageDots";
import { useThemeNames } from "./standardsApi";
import { Icon } from "../../../components/Icon";

type Meeting = S["IssuerMeeting"];
const MEETINGS_SHOWN = 3;

const when = (c: Contact): string => [c.date && dayMonth(c.date), kindText(c).toLowerCase()].filter(Boolean).join(", ");
const initials = (name: string): string => name.split(/\s+/).slice(0, 2).map((word) => word[0]).join("").toUpperCase();

function Head({ company: c }: { company: Listed }) {
  return (
    <>
      <div className="dk-who">
        <span aria-hidden="true">{initials(c.name)}</span>
        <p>{c.sector || "No sector"}<br /><span className="muted">{c.region}</span></p>
        <a href={`#/companies/${encodeURIComponent(c.company_uuid)}/stewardship`}>Stewardship page</a>
      </div>
      {c.held_eur !== null && (
        <dl className="dk-figures">
          <div><dd>€{millions(c.held_eur)}m</dd><dt>held</dt></div>
          <div><dd>{c.portfolios}</dd><dt>{c.portfolios === 1 ? "portfolio" : "portfolios"}</dt></div>
          <div><dd>{c.financed_t === null ? "—" : emissions(c.financed_t)}</dd><dt>financed CO2e</dt></div>
        </dl>
      )}
    </>
  );
}

function Latest({ companyId, contact: c, page }: { companyId: string; contact: Contact; page: Page }) {
  const engagement = page.engagements.find((e) => e.engagement_id === c.engagement_id);
  const objective = engagement?.objectives.find((o) => o.objective_id === c.objective_id) ?? engagement?.objectives[0];
  const next = engagement?.next_step;
  const summary = summaryOf(c);
  const rows: [string, ReactNode][] = [
    ["Theme", engagement?.desk_theme ?? c.theme],
    ["Objective", objective && <>{objective.description ?? "No text stored"}{objective.target_date && <small>Target date: {dayMonth(objective.target_date)}</small>}</>],
    ["With", c.with_whom],
    ["By", c.our_side ?? c.logged_by],
    ["Stage", engagement && <StageDots stage={engagement.step} />],
    ["Next", next && <>{next.text}{next.due && <small>{dayMonth(next.due)}</small>}</>],
  ];
  return (
    <section>
      <p className="dk-latest"><i className="st-mark" data-filled={isTalk(c) || undefined} /><span className="muted">Latest, {when(c)}</span></p>
      <h3 className="dk-title">{titleOf(c)}</h3>
      {summary && <p>{summary}</p>}
      <dl className="st-details">{rows.filter(([, value]) => value).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
      <a href={contactPath(companyId, c.contact_id)}>All details and notes</a>
    </section>
  );
}

function Earlier({ companyId, contacts }: { companyId: string; contacts: Contact[] }) {
  return (
    <section>
      <h3>Earlier interactions</h3>
      {byYear(contacts).map(([year, rows]) => (
        <div key={year}>
          <h4>{year}</h4>
          <ol className="st-contacts dk-earlier">
            {rows.map((c) => (
              <li key={c.contact_id}>
                <a href={contactPath(companyId, c.contact_id)}>
                  <i className="st-mark" data-filled={isTalk(c) || undefined} />
                  <span className="muted">{when(c)}</span>
                  <b>{titleOf(c)}</b>
                  {summaryOf(c) && <span>{summaryOf(c)}</span>}
                  {c.with_whom && <span className="muted">With: {c.with_whom}</span>}
                </a>
              </li>
            ))}
          </ol>
        </div>
      ))}
    </section>
  );
}

function LastVotes({ meetings }: { meetings: Meeting[] }) {
  return (
    <section>
      <h3>Last votes</h3>
      {meetings.map((m) => (
        <div key={m.meeting_id} className="dk-votes">
          <p><span>{dayMonth(m.meeting_date)}<small>{meetingName(m)}</small></span><b>{votesText(m)}</b></p>
          <ul>
            {m.items.filter((i) => i.against_management).map((i, at) => (
              <li key={at}>{i.description ?? `Item ${i.item_number ?? at + 1}`}<small>{i.rationale || "No reason recorded"}</small></li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

function Record({ companyId, mayChange }: { companyId: string; mayChange: boolean }) {
  const { page, meetings } = useStewardshipPage(companyId);
  const error = page.error ?? meetings.error;
  if (error) return <p className="error-text" role="alert">{detailOf(error)}</p>;
  if (!page.data || !meetings.data) return <p className="muted loading" role="status">Loading…</p>;
  const latest = lastContact(page.data.contacts);
  const earlier = page.data.contacts.filter((c) => c !== latest);
  const held = ownMeetings(meetings.data).slice(0, MEETINGS_SHOWN);
  return (
    <>
      {latest ? <Latest companyId={companyId} contact={latest} page={page.data} /> : <p className="muted">No contact yet.</p>}
      {mayChange && !page.data.engagements.some((e) => e.open) && <a className="wg-button" href={newEngagementPath(companyId)}>New engagement</a>}
      {earlier.length > 0 && <Earlier companyId={companyId} contacts={earlier} />}
      {held.length > 0 && <LastVotes meetings={held} />}
    </>
  );
}

function Changes({ history }: { history: List["history"] }) {
  const names = useThemeNames();
  return (
    <section>
      <h3>Changes</h3>
      <ul className="dk-changes">
        {history.map((h, i) => <li key={i}><span className="muted">{dayMonth(h.at)}, {h.by}</span>{historyText(h, names)}<small>{h.reason}</small></li>)}
      </ul>
    </section>
  );
}

type Props = {
  company: Listed; list: List; mayChange: boolean; onClose: () => void;
  onChangeThemes: () => void; onAdd: () => void;
  takeOff: ReactNode;
};

/** Everything we know of one company, newest first (spec engagement-desk, slice 1). */
export function CompanyProfile({ company: c, list, mayChange, onClose, onChangeThemes, onAdd, takeOff }: Props) {
  const names = useThemeNames();
  const history = list.history.filter((h) => h.company_uuid === c.company_uuid);
  const editable = mayChange && !isPastYear(list.year);
  const listed = c.themes.length > 0;
  return (
    <SidePanel title={c.name} tab="Profile" onClose={onClose}>
      <div className="dk-profile">
        <Head company={c} />
        <Record companyId={c.company_uuid} mayChange={mayChange} />
        <section>
          <h3>Themes</h3>
          <p>{listed ? themesText(c, names) : `Not on the engagement list ${list.year}.`}</p>
          {c.why && <p className="muted">{c.why}</p>}
          {editable && (listed
            ? <button type="button" className="secondary" onClick={onChangeThemes}>Change themes</button>
            : <button type="button" className="secondary" onClick={onAdd}><Icon name="Add" />Add to list</button>)}
        </section>
        {history.length > 0 && <Changes history={history} />}
        {editable && listed && takeOff}
      </div>
    </SidePanel>
  );
}
