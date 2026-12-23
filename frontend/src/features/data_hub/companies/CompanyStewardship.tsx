import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { dayMonth } from "../../../lib/issuer360";
import type { OpenSource } from "./CompanyPage";
import { useHolders, useStewardshipPage } from "./companyQueries";
import { dateText, lastMeeting, meetingSentence, type Meeting } from "./companyStewardship";
import { Interactions } from "./Interactions";
import { weightText } from "./ledgerFormat";
import { LogContact, type ContactDrafts } from "./LogContact";
import { SetObjective } from "./SetObjective";
import { ShareholderMeetings } from "./ShareholderMeetings";
import { StewardshipObjectives } from "./StewardshipObjectives";
import { kindText, lastContact, people, since2024, themeColors, type Contact, type Page, type ThemeWithoutObjective } from "./stewardshipPage";
import { ThemeTimeline } from "./ThemeTimeline";
import "./companyStewardship.css";

type Holder = ReturnType<typeof useHolders>["holders"][number];

function Programmes({ programmes }: { programmes: Page["programmes"] }) {
  return (
    <p className="st-programmes">
      <b>Engagement Programme</b>
      {programmes.length ? programmes.map((p) => <span key={p.programme_id} className="st-tag">{p.label}</span>) : <span className="muted">Not in a programme.</span>}
    </p>
  );
}

function Facts({ contacts, meetings, holders }: { contacts: Contact[]; meetings: Meeting[]; holders: Holder[] | null }) {
  const last = lastContact(contacts);
  const meeting = lastMeeting(meetings);
  const held = holders && {
    label: "Held", value: holders.length ? `${holders.length} ${holders.length === 1 ? "portfolio" : "portfolios"}` : "Not held",
    note: holders[0]?.weight_pct != null ? `largest weight ${weightText(holders[0].weight_pct)}` : undefined,
  };
  return (
    <KeyFigures figures={[
      { label: "Last contact", value: last ? dayMonth(last.date) : "None yet", note: last && kindText(last).toLowerCase() },
      { label: "Contacts since 2024", value: String(contacts.filter((c) => since2024(c.date)).length) },
      { label: "Last shareholder meeting", value: meeting ? dateText(meeting.meeting_date) : "None yet", note: meeting && meetingSentence(meeting) },
      ...(held ? [held] : []),
    ]} />
  );
}

function People({ contacts }: { contacts: Contact[] }) {
  const rows = people(contacts);
  if (!rows.length) return null;
  return (
    <section className="wb-section">
      <h2>People</h2>
      <div className="scroll-box">
        <table className="co-table st-plain">
          <thead><tr><th scope="col">With</th><th scope="col">Last contact</th></tr></thead>
          <tbody>{rows.map((r) => <tr key={r.who}><td>{r.who}</td><td className="mono">{dateText(r.last)}</td></tr>)}</tbody>
        </table>
      </div>
    </section>
  );
}

function Holding({ holders }: { holders: Holder[] }) {
  if (!holders.length) return null;
  return (
    <section className="wb-section">
      <h2>Holding</h2>
      <div className="scroll-box">
        <table className="co-table st-plain">
          <thead><tr><th scope="col">Portfolio</th><th scope="col">Weight</th></tr></thead>
          <tbody>{holders.map((h) => <tr key={h.holder_id}><td>{h.name}</td><td className="mono">{weightText(h.weight_pct)}</td></tr>)}</tbody>
        </table>
      </div>
    </section>
  );
}

type Props = { companyRef: string; companyId: string; mayAct: boolean; drafts: ContactDrafts; openSource: OpenSource };

/** The Stewardship tab (spec company-stewardship-page): goals, contacts and votes of one company. */
export function CompanyStewardship({ companyRef, companyId, mayAct, drafts, openSource }: Props) {
  const { page, meetings } = useStewardshipPage(companyId);
  const holding = useHolders(companyRef);
  const error = page.error ?? meetings.error;
  if (error) return <p className="error-text" role="alert">{error.message}</p>;
  if (!page.data || !meetings.data || holding.isPending) return <p className="muted" role="status">Loading…</p>;

  const { contacts, engagements, programmes } = page.data;
  const holders = holding.readable ? holding.holders : null;
  const colorOf = themeColors(page.data);
  const onSetObjective = (line: ThemeWithoutObjective) => openSource({
    title: "Set objective", detail: line.theme, pane: "Goal",
    node: (close) => <SetObjective key={line.theme} companyId={companyId} line={line} onClose={close} />,
  });
  const onLogMeeting = () => openSource({
    title: "Log questions and statement", pane: "Contact",
    node: (close) => <LogContact companyRef={companyRef} companyId={companyId} kind="shareholder_meeting" date={lastMeeting(meetings.data)?.meeting_date?.slice(0, 10)} drafts={drafts} onClose={close} />,
  });
  return (
    <div className="cs-page">
      <Programmes programmes={programmes} />
      <Facts contacts={contacts} meetings={meetings.data} holders={holders} />
      <StewardshipObjectives page={page.data} colorOf={colorOf} onSetObjective={mayAct ? onSetObjective : undefined} />
      <ThemeTimeline companyRef={companyRef} contacts={contacts} meetings={meetings.data} colorOf={colorOf} />
      <div className="st-columns">
        <Interactions companyRef={companyRef} contacts={contacts} colorOf={colorOf} />
        <div><People contacts={contacts} /><Holding holders={holders ?? []} /></div>
      </div>
      <ShareholderMeetings meetings={meetings.data} openSource={openSource} onLog={mayAct ? onLogMeeting : undefined} />
      <p className="muted">
        {[...engagements, ...contacts].some((row) => row.simulated) && <>Some entries are example data. </>}<a href={`#/issuerWarRoom/${encodeURIComponent(companyId)}`}>Open in Issuer 360</a>
      </p>
    </div>
  );
}
