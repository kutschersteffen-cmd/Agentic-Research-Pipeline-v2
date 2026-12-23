import type { ReactNode } from "react";
import { Fold } from "../../../components/workbench/Fold";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import type { S } from "../../../types";
import { useStewardship } from "./companyQueries";
import {
  dateText, engagementRows, isUpcoming, lastActivity, lastMeeting, meetingName, meetingSentence, sourceNote, voteSummary, type EngagementRow, type Meeting, type MeetingItem,
} from "./companyStewardship";
import "./companyStewardship.css";

/** `high_risk` as `High risk`. */
const words = (s: string) => s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, " ");

const voteText = (i: MeetingItem) => i.vote?.toLowerCase().replace(/_/g, " ") ?? "—";

function Lines({ title, rows }: { title: string; rows: { key: string; text: ReactNode; end?: string | null }[] }) {
  if (!rows.length) return null;
  return <><h3>{title}</h3><ul className="wb-lines">{rows.map((r) => <li key={r.key}><span>{r.text}</span>{r.end && <span className="cs-end">{r.end}</span>}</li>)}</ul></>;
}

function Commitments({ rows }: { rows: S["WarRoomWatchdogCommitment"][] }) {
  if (!rows.length) return null;
  return (
    <>
      <h3>Commitments by the company</h3>
      <div className="scroll-box">
        <table className="co-table">
          <thead><tr><th scope="col">Commitment</th><th scope="col">Due</th><th scope="col">Status</th></tr></thead>
          <tbody>{rows.map((c) => <tr key={c.commitment_id}><td>{c.text}</td><td className="mono">{c.target_date ? dateText(c.target_date) : "—"}</td><td>{words(c.status)}</td></tr>)}</tbody>
        </table>
      </div>
    </>
  );
}

function Engagement({ row, room, open }: { row: EngagementRow; room: S["WarRoom"]; open: boolean }) {
  const own = <T extends { engagement_id: string }>(rows: T[]) => rows.filter((r) => r.engagement_id === row.engagement_id);
  const state = [row.stage && `Stage: ${words(row.stage)}`, row.priority && `Priority: ${words(row.priority)}`].filter(Boolean).join(" · ");
  return (
    <Fold title={words(row.status ?? "open")} summary={row.theme ?? "No theme"} end={row.started_at && `since ${dateText(row.started_at)}`} open={open}>
      {row.reason && <p>{row.reason}</p>}
      {state && <p className="muted">{state}</p>}
      <Lines title="Activity" rows={row.activities.map((a) => ({ key: a.id, text: <><span className="cs-date">{dateText(a.date)}</span>{a.summary}</> }))} />
      <Lines title="Objectives" rows={own(room.objectives).map((o) => ({ key: o.objective_id, text: o.description ?? "—", end: o.objective_status }))} />
      <Commitments rows={own(room.watchdog.commitments)} />
      <Lines title="Our influence (VOICE)" rows={own(room.voice_assessments).map((v) => ({ key: v.assessment_id, text: `Level ${v.influence_level}, ${dateText(v.assessment_date)}`, end: v.validation_status }))} />
    </Fold>
  );
}

function Items({ title, items, ours }: { title: string; items: MeetingItem[]; ours: boolean }) {
  if (!items.length) return null;
  return (
    <>
      <h3>{title} · {items.length}</h3>
      <div className="scroll-box">
        <table className="co-table cs-items">
          <thead><tr><th scope="col">Item</th><th scope="col">Resolution</th><th scope="col">Management</th><th scope="col">{ours ? "Our vote" : "Vote"}</th></tr></thead>
          <tbody>
            {items.map((i, n) => (
              <tr key={n} title={i.rationale ?? undefined}>
                <td className="mono">{i.item_number ?? "—"}</td>
                <td>{i.description ?? "—"}{i.proponent?.toLowerCase() === "shareholder" && <span className="muted"> · shareholder proposal</span>}</td>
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

function MeetingFold({ meeting, open }: { meeting: Meeting; open: boolean }) {
  const against = meeting.items.filter((i) => i.against_management);
  const others = meeting.items.filter((i) => !i.against_management);
  const ours = !sourceNote(meeting);
  return (
    <Fold title={dateText(meeting.meeting_date)} summary={meetingName(meeting) + sourceNote(meeting)} end={isUpcoming(meeting) ? "upcoming" : voteSummary(meeting)} open={open}>
      {meeting.items.length === 0 && <p className="muted">No items stored.</p>}
      <Items title={ours ? "We voted against management" : "Votes against management"} items={against} ours={ours} />
      <Items title={against.length ? "Other items" : "All items"} items={others} ours={ours} />
    </Fold>
  );
}

/** The Stewardship tab (spec company-page, slice 2): the last contact and the last meeting on top, one click opens an engagement or the single votes.
 * `opened` is the engagement just started here; it starts open, else the one with the newest activity does. */
export function CompanyStewardship({ companyId, opened }: { companyId: string; opened?: string }) {
  const { room, dialogue, meetings } = useStewardship(companyId);
  const error = [room, dialogue, meetings].find((q) => q.isError)?.error;
  if (error) return <p className="error-text" role="alert">{error.message}</p>;
  if (!room.data || !dialogue.data || !meetings.data) return <p className="muted loading" role="status">Loading…</p>;

  const engagements = engagementRows(room.data.engagements, dialogue.data);
  const activity = lastActivity(engagements);
  const held = lastMeeting(meetings.data);
  const programmes = room.data.programmes.filter((p) => p.status !== "none").map((p) => `${p.label} (${p.status})`);
  return (
    <div className="cs-page">
      <KeyFigures figures={[
        { label: "Last engagement activity", value: activity ? dateText(activity.date) : "None yet", note: activity?.summary },
        { label: "Last shareholder meeting", value: held ? dateText(held.meeting_date) : "None yet", note: held && meetingSentence(held) },
      ]} />
      <section className="wb-section">
        <h2>Engagements</h2>
        {engagements.length === 0 && <p className="muted">None yet.</p>}
        {engagements.map((row, i) => <Engagement key={row.engagement_id} row={row} room={room.data} open={opened ? row.engagement_id === opened : i === 0} />)}
      </section>
      <section className="wb-section cs-meetings">
        <div className="wb-title"><h2>Shareholder meetings</h2><a href="#/proxybeacon">Open in Proxy Desk</a></div>
        {meetings.data.length === 0 && <p className="muted">None yet.</p>}
        {meetings.data.map((m) => <MeetingFold key={m.meeting_id} meeting={m} open={m === held} />)}
      </section>
      <p className="muted">
        {programmes.length > 0 && <>Programmes: {programmes.join(", ")} · </>}<a href={`#/issuerWarRoom/${encodeURIComponent(companyId)}`}>Open in Issuer 360</a>
      </p>
    </div>
  );
}
