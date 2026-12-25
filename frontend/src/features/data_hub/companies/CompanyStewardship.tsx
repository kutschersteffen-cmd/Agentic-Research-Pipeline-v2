import { useSearchParams } from "react-router-dom";
import { Avatar } from "../../../components/ui/Avatar";
import { Fold } from "../../../components/workbench/Fold";
import type { OpenSource } from "./CompanyPage";
import { Facts, MissingInTracker, NextShareholderMeeting, PlannedEngagement } from "./Company360Head";
import { overdueCount, plural, topicsOf, voteCounts, type Vote } from "./company360";
import { useCompany360, useHolders, useStewardshipPage } from "./companyQueries";
import { dateText, lastMeeting } from "./companyStewardship";
import { weightText } from "./ledgerFormat";
import { AcknowledgeGap } from "./AcknowledgeGap";
import { DocumentEscalation } from "./DocumentEscalation";
import { LogContact } from "./LogContact";
import { SetObjective } from "./SetObjective";
import { ShareholderMeetings } from "./ShareholderMeetings";
import { people, type Contact, type Engagement, type Page, type ThemeWithoutObjective } from "./stewardshipPage";
import { TimelineView } from "./TimelineView";
import { TopicsView } from "./TopicsView";
import { apiMessage } from "../../../lib/apiError";
import "./companyStewardship.css";
import "./company360.css";

type Holder = ReturnType<typeof useHolders>["holders"][number];

function Programmes({ programmes }: { programmes: Page["programmes"] }) {
  return (
    <Fold title="Engagement Programme" end={programmes.length || undefined}>
      <p className="st-programmes">
        {programmes.length ? programmes.map((p) => <span key={p.programme_id} className="st-tag">{p.label}</span>) : <span className="muted">Not in a programme.</span>}
      </p>
    </Fold>
  );
}

function People({ contacts }: { contacts: Contact[] }) {
  const rows = people(contacts);
  if (!rows.length) return null;
  return (
    <Fold title="People" end={rows.length}>
      <div className="scroll-box">
        <table className="co-table st-plain">
          <thead><tr><th scope="col">With</th><th scope="col">Last contact</th></tr></thead>
          <tbody>{rows.map((r) => <tr key={r.who}><td><span className="st-person"><Avatar name={r.who} />{r.who}</span></td><td className="mono">{dateText(r.last)}</td></tr>)}</tbody>
        </table>
      </div>
    </Fold>
  );
}

function Holding({ holders }: { holders: Holder[] }) {
  if (!holders.length) return null;
  return (
    <Fold title="Holding per portfolio" end={holders.length}>
      <div className="scroll-box">
        <table className="co-table st-plain">
          <thead><tr><th scope="col">Portfolio</th><th scope="col">Weight</th></tr></thead>
          <tbody>{holders.map((h) => <tr key={h.holder_id}><td>{h.name}</td><td className="mono">{weightText(h.weight_pct)}</td></tr>)}</tbody>
        </table>
      </div>
    </Fold>
  );
}

type Props = { companyRef: string; companyId: string; mayAct: boolean; openSource: OpenSource };

/** The Stewardship tab (spec company-360): facts, the next engagement and meeting, then topics or the timeline. */
export function CompanyStewardship({ companyRef, companyId, mayAct, openSource }: Props) {
  const { page, meetings } = useStewardshipPage(companyId);
  const data = useCompany360(companyId);
  const holding = useHolders(companyRef);
  const [params, setParams] = useSearchParams();
  const error = page.error ?? meetings.error ?? data.error;
  if (error) return <p className="error-text" role="alert">{apiMessage(error)}</p>;
  if (!page.data || !meetings.data || !data.data || holding.isPending) return <p className="muted loading" role="status">Loading…</p>;

  const { contacts, engagements, programmes } = page.data;
  const timeline = params.get("view") === "timeline";
  const topics = topicsOf(page.data);
  const overdue = topics.reduce((n, e) => n + overdueCount(e), 0);
  const gaps = voteCounts(data.data.votes).gaps;
  const onSetObjective = (line: ThemeWithoutObjective) => openSource({
    title: "Set objective", detail: line.theme, pane: "Goal",
    node: (close) => <SetObjective key={line.theme} companyId={companyId} line={line} onClose={close} />,
  });
  const onLogMeeting = () => openSource({
    title: "Log questions and statement", pane: "Contact",
    node: (close) => <LogContact companyRef={companyRef} companyId={companyId} kind="shareholder_meeting" date={lastMeeting(meetings.data)?.meeting_date?.slice(0, 10)} onClose={close} />,
  });
  const onEscalate = (engagement: Engagement) => openSource({
    title: "Document escalation", detail: engagement.theme, pane: "Escalation",
    node: (close) => <DocumentEscalation key={engagement.engagement_id} companyId={companyId} engagement={engagement} meeting={data.data.next_meeting} onClose={close} />,
  });
  const onAcknowledge = (vote: Vote) => openSource({
    title: "Acknowledge gap", detail: vote.description ?? undefined, pane: "Gap",
    node: (close) => (
      <AcknowledgeGap key={vote.item_id} companyRef={companyRef} companyId={companyId} vote={vote} next={data.data.next_meeting} onClose={close}
        topics={vote.gap_engagement_ids.map((id) => ({ id, theme: engagements.find((e) => e.engagement_id === id)?.theme ?? id }))} />
    ),
  });
  const show = (view: "topics" | "timeline") => setParams(view === "timeline" ? { view } : {}, { replace: true });
  return (
    <div className="cs-page">
      <MissingInTracker tracker={data.data.tracker} />
      <Facts page={page.data} holders={holding} holding={data.data.holding} />
      <div className="c3-two">
        <PlannedEngagement page={page.data} topics={topics} planned={data.data.planned} tracker={data.data.tracker} />
        <NextShareholderMeeting meeting={data.data.next_meeting} />
      </div>
      <div className="tabs" role="tablist" aria-label="Stewardship views">
        <button type="button" role="tab" aria-selected={!timeline} onClick={() => show("topics")}>
          Topics, targets &amp; escalations ({topics.length}){overdue > 0 && <b className="st-late c3-count">{overdue} overdue</b>}
        </button>
        <button type="button" role="tab" aria-selected={timeline} onClick={() => show("timeline")}>
          Engagement &amp; voting timeline{gaps > 0 && <b className="st-late c3-count">{plural(gaps, "gap")}</b>}
        </button>
      </div>
      {timeline ? <TimelineView page={page.data} data={data.data} companyRef={companyRef} onAcknowledge={mayAct ? onAcknowledge : undefined} /> : <TopicsView page={page.data} companyRef={companyRef} onSetObjective={mayAct ? onSetObjective : undefined} onEscalate={mayAct ? onEscalate : undefined} />}
      <div className="c3-folds">
        <ShareholderMeetings meetings={meetings.data} openSource={openSource} onLog={mayAct ? onLogMeeting : undefined} />
        <People contacts={contacts} />
        {holding.readable && <Holding holders={holding.holders} />}
        <Programmes programmes={programmes} />
      </div>
      <p className="muted">
        {[...engagements, ...contacts].some((row) => row.simulated) && <>Some entries are example data. </>}<a href={`#/issuerWarRoom/${encodeURIComponent(companyId)}`}>Open in Issuer 360</a>
      </p>
    </div>
  );
}
