import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { useContextSelection, useShowPanel, type PanelSelection } from "../../../lib/contextPanel";
import { useMe } from "../../../lib/reviewer";
import { useListSearch } from "../../../lib/useListSearch";
import { LoadResearch } from "./LoadResearch";
import { MeetingReview } from "./MeetingReview";
import { nItems, reviewKeys, reviewsApi, type ResearchedMeeting } from "./reviews";
import { dateText, errorDetail } from "./votes";
import { WorkButton } from "../../../components/WorkButton";

const path = (meeting: string, item?: string) => `/proxybeacon?meeting=${encodeURIComponent(meeting)}${item ? `&item=${encodeURIComponent(item)}` : ""}`;

/** `#/proxybeacon`: the meetings whose research is finished, or the one the address names. */
export function VerifyResearch({ meetingId, itemId }: { meetingId: string | null; itemId: string | null }) {
  const navigate = useNavigate();
  if (!meetingId) return <MeetingList onOpen={(id) => navigate(path(id))} />;
  return (
    <MeetingReview
      key={meetingId} meetingId={meetingId} itemId={itemId}
      onItem={(id) => navigate(path(meetingId, id), { replace: true })} onClose={() => navigate("/proxybeacon")}
    />
  );
}

function MeetingList({ onOpen }: { onOpen: (meeting: string) => void }) {
  const list = useQuery({ queryKey: reviewKeys.meetings, queryFn: reviewsApi.meetings });
  const me = useMe();
  const showPanel = useShowPanel();
  const [loading, setLoading] = useState(false);
  const selection = useMemo<PanelSelection | null>(
    () => (loading ? { title: "Load research", panes: [{ id: "load", label: "Meeting", content: <LoadResearch /> }], tabs: {} } : null),
    [loading],
  );
  useContextSelection(selection);
  const { shown, search } = useListSearch(list.data?.meetings ?? [], (m) => `${m.company_name ?? m.meeting_id} ${m.meeting_date ? dateText(m.meeting_date) : ""}`, "Search meetings");
  const load = me != null && me.role !== "viewer" && <button type="button" className="secondary" onClick={() => { setLoading(true); showPanel(); }}>Load research for a meeting</button>;
  if (list.isPending) return <p className="pd-state loading">Loading meetings…</p>;
  if (list.isError) {
    return (
      <div className="pd-state" role="alert">
        <p>The meetings could not be loaded.</p>
        <p className="pd-quiet">{errorDetail(list.error)}</p>
        <WorkButton className="secondary" onClick={() => list.refetch()}>Try again</WorkButton>
      </div>
    );
  }
  const { meetings, total_meetings } = list.data;
  if (meetings.length === 0) {
    return (
      <>
        <p className="pd-say">No finished research yet.</p>
        <p className="pd-lead">When Argus finishes the proxy research for a meeting, the meeting appears here with its agenda, the facts, the recommendation and the source documents.</p>
        <div className="pd-dockrow">{load}<a className="button-link secondary" href="#/argus">Open Argus</a></div>
      </>
    );
  }
  const items = meetings.reduce((n, m) => n + m.items, 0);
  const open = meetings.reduce((n, m) => n + m.refer_items, 0);
  const evaluated = meetings.reduce((n, m) => n + decided(m) + m.refer_items, 0);
  return (
    <>
      <p className="pd-say">{open.toLocaleString("en-US")} of {nItems(evaluated)} {open === 1 ? "needs" : "need"} an analyst.</p>
      {items > evaluated && <p className="pd-lead">{(items - evaluated).toLocaleString("en-US")} more {items - evaluated === 1 ? "item has" : "items have"} no recommendation yet.</p>}
      <div className="pd-leadrow">
        <p className="pd-lead">Check the research against the source, then confirm or correct the recommendation. ARP sends no votes; a correction only improves the research and the policy.</p>
        {load}
      </div>
      {search}
      <div className="pd-scroll scroll-box" tabIndex={0} role="region" aria-label="Meetings with finished research">
        <table className="pd-table pd-big phone-rows">
          <thead><tr><th>Company</th><th>Meeting</th><th className="pd-n">Items</th><th className="pd-n">For</th><th className="pd-n">Against</th><th className="pd-n">Analyst decides</th><th className="pd-n">Checked</th><th><span className="visually-hidden">Open</span></th></tr></thead>
          <tbody>
            {shown.map((m) => (
              <tr key={m.meeting_id} data-row onClick={() => onOpen(m.meeting_id)}>
                <td><strong>{m.company_name ?? m.meeting_id}</strong></td>
                <td>{m.meeting_date ? dateText(m.meeting_date) : "No date"}</td>
                <td className="pd-n" data-wide>{m.items}</td>
                <td className="pd-n" data-label="For">{m.for_items}</td>
                <td className="pd-n" data-label="Against">{m.against_items}</td>
                <td className={m.refer_items ? "pd-n pd-need" : "pd-n"} data-label="Analyst decides">{m.refer_items}</td>
                <td className="pd-n" data-label="Checked">{m.rated} of {m.items}</td>
                <td className="pd-n" data-do><button type="button" className="secondary" aria-label={`${m.rated === m.items ? "Open" : "Check"} ${m.company_name ?? m.meeting_id}`} onClick={(e) => { e.stopPropagation(); onOpen(m.meeting_id); }}>{m.rated === m.items ? "Open" : "Check"}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {total_meetings > 0 && <p className="pd-under">We voted at {total_meetings.toLocaleString("en-US")} meetings. Finished research exists for the meetings listed here.</p>}
    </>
  );
}

const decided = (m: ResearchedMeeting) => m.for_items + m.against_items + m.abstain_items;
