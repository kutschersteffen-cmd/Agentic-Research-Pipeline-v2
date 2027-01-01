import { Fold } from "../../../components/workbench/Fold";
import { useListSearch } from "../../../lib/useListSearch";
import type { OpenSource } from "./CompanyPage";
import { dateText, isUpcoming, lastMeeting, meetingName, sourceNote, voteSummary, type Meeting, type MeetingItem } from "./companyStewardship";
import { Details } from "./Details";
import { GAP } from "../../../lib/gap";

const MAX_SQUARES = 40;

const voteText = (i: MeetingItem) => i.vote?.toLowerCase().replace(/_/g, " ") ?? "—";
const byShareholder = (i: MeetingItem) => i.proponent?.toLowerCase() === "shareholder";

/** One vote with everything stored about it, for the right panel. */
function Vote({ item, meeting }: { item: MeetingItem; meeting: Meeting }) {
  return (
    <>
      <Details rows={[
        ["Meeting", `${dateText(meeting.meeting_date)}, ${meetingName(meeting)}${sourceNote(meeting)}`],
        ["Item", item.item_number],
        ["Management", item.management_recommendation?.toLowerCase() ?? "—"],
        [sourceNote(meeting) ? "Vote" : "Our vote", voteText(item)],
        [sourceNote(meeting) ? "Reason" : "Our reason", item.rationale ?? "No reason stored"],
        ["Proposed by", byShareholder(item) ? "A shareholder" : null],
      ]} />
      <p className="muted">ARP shows votes only. They are cast in the voting system.</p>
    </>
  );
}

type ItemsProps = { title: string; items: MeetingItem[]; meeting: Meeting; onOpen: (item: MeetingItem) => void; reasons?: boolean };

function Items({ title, items, meeting, onOpen, reasons = false }: ItemsProps) {
  const { shown, search } = useListSearch(items, (i) => `${i.item_number ?? ""} ${i.description ?? ""} ${i.rationale ?? ""}`, "Search resolutions");
  if (!items.length) return null;
  const ours = !sourceNote(meeting);
  return (
    <>
      <h3>{title}, {items.length}</h3>
      {search}
      <div className="scroll-box">
        <table className="co-table cs-items">
          <thead><tr><th scope="col">Item</th><th scope="col">Resolution</th>{reasons && <th scope="col" className="cs-reason">{ours ? "Our reason" : "Reason"}</th>}<th scope="col">Management</th><th scope="col">{ours ? "Our vote" : "Vote"}</th></tr></thead>
          <tbody>
            {shown.map((i, n) => (
              <tr key={n} onClick={() => onOpen(i)}>
                <td className="mono">{i.item_number ?? "—"}</td>
                <td><button type="button" className="link-button">{i.description ?? "—"}</button>{byShareholder(i) && <span className="muted">{GAP}shareholder proposal</span>}</td>
                {reasons && <td className="cs-reason">{i.rationale ?? <span className="muted">No reason stored</span>}</td>}
                <td>{i.management_recommendation?.toLowerCase() ?? "—"}</td>
                <td>{i.against_management ? <b>{voteText(i)}</b> : voteText(i)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function Result({ meeting }: { meeting: Meeting }) {
  if (isUpcoming(meeting)) return "upcoming";
  const { items } = meeting;
  return (
    <span className="cs-result">
      {items.length <= MAX_SQUARES && <span className="cs-squares" aria-hidden="true">{items.map((i, n) => <i key={n} data-against={i.against_management || undefined} />)}</span>}
      {voteSummary(meeting)}
    </span>
  );
}

function MeetingFold({ meeting, open, openSource }: { meeting: Meeting; open: boolean; openSource: OpenSource }) {
  const against = meeting.items.filter((i) => i.against_management);
  const others = meeting.items.filter((i) => !i.against_management);
  const onOpen = (item: MeetingItem) => openSource({ title: item.description ?? "Resolution", detail: dateText(meeting.meeting_date), pane: "Vote", node: () => <Vote item={item} meeting={meeting} /> });
  return (
    <Fold title={dateText(meeting.meeting_date)} summary={meetingName(meeting) + sourceNote(meeting)} end={<Result meeting={meeting} />} open={open}>
      {meeting.items.length === 0 && <p className="muted">No items stored.</p>}
      <Items title={sourceNote(meeting) ? "Votes against management" : "We voted against management"} items={against} meeting={meeting} onOpen={onOpen} reasons />
      <Items title={against.length ? "Other items" : "All items"} items={others} meeting={meeting} onOpen={onOpen} />
    </Fold>
  );
}

/** Folded: every meeting with our votes, the newest open. */
export function ShareholderMeetings({ meetings, openSource, onLog }: { meetings: Meeting[]; openSource: OpenSource; onLog?: () => void }) {
  const last = lastMeeting(meetings);
  return (
    <Fold title="All votes per shareholder meeting" end={meetings.length || undefined}>
      <div className="cs-meetings">
        {onLog && <p><button type="button" className="secondary" onClick={onLog}>Log questions and statement</button></p>}
        {meetings.length === 0 && <p className="muted">None yet.</p>}
        {meetings.map((m) => <MeetingFold key={m.meeting_id} meeting={m} open={m === last} openSource={openSource} />)}
      </div>
    </Fold>
  );
}
