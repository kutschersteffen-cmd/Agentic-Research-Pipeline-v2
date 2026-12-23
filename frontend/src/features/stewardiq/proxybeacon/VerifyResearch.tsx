import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { MeetingReview } from "./MeetingReview";
import { nItems, reviewKeys, reviewsApi, type ResearchedMeeting } from "./reviews";
import { dateText, errorDetail } from "./votes";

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
  if (list.isPending) return <p className="pd-state">Loading meetings…</p>;
  if (list.isError) {
    return (
      <div className="pd-state" role="alert">
        <p>The meetings could not be loaded.</p>
        <p className="pd-quiet">{errorDetail(list.error)}</p>
        <button type="button" className="secondary" onClick={() => void list.refetch()}>Try again</button>
      </div>
    );
  }
  const { meetings, total_meetings } = list.data;
  if (meetings.length === 0) {
    return (
      <>
        <p className="pd-say">No finished research yet.</p>
        <p className="pd-lead">When Argus finishes the proxy research for a meeting, the meeting appears here with its agenda, the facts, the recommendation and the source documents.</p>
        <a className="button-link secondary" href="#/argus">Open Argus</a>
      </>
    );
  }
  const items = meetings.reduce((n, m) => n + m.items, 0);
  const open = meetings.reduce((n, m) => n + m.refer_items, 0);
  const evaluated = meetings.reduce((n, m) => n + decided(m) + m.refer_items, 0);
  return (
    <>
      <p className="pd-say">Argus finished the research for {meetings.length} {meetings.length === 1 ? "meeting" : "meetings"} with {nItems(items)}. The house policy decides {evaluated - open}, {open} {open === 1 ? "needs" : "need"} an analyst.</p>
      <p className="pd-lead">Check the research against the source, then confirm or correct the recommendation. ARP sends no votes; a correction only improves the research and the policy.</p>
      <div className="pd-scroll" tabIndex={0} role="region" aria-label="Meetings with finished research">
        <table className="pd-table pd-big">
          <thead><tr><th>Company</th><th>Meeting</th><th className="pd-n">Items</th><th className="pd-n">For</th><th className="pd-n">Against</th><th className="pd-n">Analyst decides</th><th className="pd-n">Checked</th><th><span className="visually-hidden">Open</span></th></tr></thead>
          <tbody>
            {meetings.map((m) => (
              <tr key={m.meeting_id} data-row onClick={() => onOpen(m.meeting_id)}>
                <td><strong>{m.company_name ?? m.meeting_id}</strong></td>
                <td>{m.meeting_date ? dateText(m.meeting_date) : "No date"}</td>
                <td className="pd-n">{m.items}</td>
                <td className="pd-n">{m.for_items}</td>
                <td className="pd-n">{m.against_items}</td>
                <td className={m.refer_items ? "pd-n pd-need" : "pd-n"}>{m.refer_items}</td>
                <td className="pd-n">{m.rated} of {m.items}</td>
                <td className="pd-n"><button type="button" className="secondary" aria-label={`${m.rated === m.items ? "Open" : "Check"} ${m.company_name ?? m.meeting_id}`} onClick={(e) => { e.stopPropagation(); onOpen(m.meeting_id); }}>{m.rated === m.items ? "Open" : "Check"}</button></td>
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
