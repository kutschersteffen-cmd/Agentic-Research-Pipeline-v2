import { useState, type ReactNode } from "react";
import { dayMonth } from "../../../lib/issuer360";
import { useListSearch } from "../../../lib/useListSearch";
import { stageText } from "../../stewardiq/desk/engagements";
import { EXPECTED_WORDS, FILTERS, timelineOf, voteCounts, voteWord, type Data360, type Filter, type Icon, type TimelineEvent, type Vote } from "./company360";
import { meetingTypeName } from "./companyStewardship";
import { Details } from "./Details";
import { contactPath, kindText, type Page } from "./stewardshipPage";

// The Lucide drawings of the app's one icon set, 24 × 24: phone, users, mail, trending-up, vote, calendar.
const ICONS: Record<Icon, ReactNode> = {
  call: <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z" />,
  meeting: <><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" /><circle cx="9" cy="7" r="4" /><path d="M22 21v-2a4 4 0 0 0-3-3.87" /><path d="M16 3.13a4 4 0 0 1 0 7.75" /></>,
  letter: <><rect width="20" height="16" x="2" y="4" rx="2" /><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7" /></>,
  escalation: <><path d="M16 7h6v6" /><path d="m22 7-8.5 8.5-5-5L2 17" /></>,
  vote: <><path d="m9 12 2 2 4-4" /><path d="M5 7c0-1.1.9-2 2-2h10a2 2 0 0 1 2 2v12H5V7z" /><path d="M22 19H2" /></>,
  planned: <><rect width="18" height="18" x="3" y="4" rx="2" /><path d="M16 2v4M8 2v4M3 10h18" /></>,
};
const Glyph = ({ icon }: { icon: Icon }) => (
  <svg className="c3-icon" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">{ICONS[icon]}</svg>
);

/** `24 Sep`: the year stands in the heading above. */
const dayText = (date: string | null): string => (date ? dayMonth(date).replace(/ \d{4}$/, "") : "");

type Acknowledge = { label: string; onAcknowledge: (vote: Vote) => void };

function EventDetails({ event, companyRef, acknowledge }: { event: TimelineEvent; companyRef: string; acknowledge?: Acknowledge }) {
  const d = event.detail;
  switch (d.kind) {
    case "contact": return (
      <>
        <Details rows={[["Kind", [kindText(d.contact), d.contact.with_whom && `with ${d.contact.with_whom}`].filter(Boolean).join(" ")], ["Promised", d.promises.join("; ")], ["Summary", d.contact.summary], ["Notes", d.contact.notes]]} />
        <p><a href={contactPath(companyRef, d.contact.contact_id)}>Open contact</a></p>
      </>
    );
    case "escalation": return <Details rows={[["Stage", stageText(d.entry.step)], ["Topic", d.theme], ["Reason", d.entry.reason ?? "No reason stored"], ["Owner", d.entry.owner], ["Agreed with", d.entry.agreed_with], ["Meeting", d.entry.meeting && `${meetingTypeName(d.entry.meeting.meeting_type)}${d.entry.meeting.date ? `, ${dayMonth(d.entry.meeting.date)}` : ""}`]]} />;
    case "vote": return (
      <>
      <Details rows={[
        ["Item", d.vote.item_number], ["Meeting", `${dayMonth(d.vote.date)}, ${meetingTypeName(d.vote.meeting_type)}`], ["Our vote", voteWord(d.vote.vote)], ["Reason", d.vote.rationale ?? "No reason stored"],
        ["Linked topics", d.topics.join(", ")], ["Gap", d.vote.link === "gap" && d.vote.gap_reason], ["Reviewed", d.vote.reviewed && `Reviewed on ${dayMonth(d.vote.reviewed.on)}: ${d.vote.reviewed.reason}`],
      ]} />
      {acknowledge && d.vote.link === "gap" && <p><button type="button" className="secondary" onClick={() => acknowledge.onAcknowledge(d.vote)}>{acknowledge.label}</button></p>}
      </>
    );
    case "votes": return <ul className="c3-plain">{d.votes.map((v) => <li key={v.item_id}>{v.item_number && <span className="muted">{v.item_number} · </span>}{v.description ?? "No description"} · {voteWord(v.vote)}</li>)}</ul>;
    case "coming": return (
      <ul className="c3-plain">
        {d.meeting.items.map((i) => <li key={i.item_id}>{i.item_number && <span className="muted">{i.item_number} · </span>}{i.description ?? "No description"} · {i.expected ? EXPECTED_WORDS[i.expected] : "Not evaluated yet"}</li>)}
      </ul>
    );
    case "planned": return <Details rows={[["Planned", d.plan.text], ["With", d.plan.with_whom]]} />;
  }
}

function Event({ event, open, onToggle, companyRef, acknowledge }: { event: TimelineEvent; open: boolean; onToggle: () => void; companyRef: string; acknowledge?: Acknowledge }) {
  return (
    <li className="c3-event" data-large={event.large || undefined}>
      <button type="button" aria-expanded={open} onClick={onToggle}>
        <span className="c3-date">{dayText(event.date)}</span>
        <Glyph icon={event.icon} />
        <span className="c3-body">
          <span className="c3-headline"><b>{event.headline}</b>{event.words.map((w) => <span key={w.text} className={w.amber ? "st-late" : "c3-word"}>{w.text}</span>)}</span>
          <span className="muted c3-sub">{event.sub}</span>
          {event.large && event.first && <span className="c3-first">{event.first}</span>}
        </span>
      </button>
      {open && <div className="c3-detail"><EventDetails event={event} companyRef={companyRef} acknowledge={acknowledge} /></div>}
    </li>
  );
}

const countLine = (n: number, one: string, many: string): ReactNode => <span>{n} {n === 1 ? one : many}</span>;

type Props = { page: Page; data: Data360; companyRef: string; onAcknowledge?: (vote: Vote) => void };

/** Contacts, escalations, our votes and what is coming, on one list. */
export function TimelineView({ page, data, companyRef, onAcknowledge }: Props) {
  const [filter, setFilter] = useState<Filter>("all");
  const [openId, setOpenId] = useState<string | null>(null);
  const sections = timelineOf(page, data);
  const all = sections.flatMap((s) => s.events);
  const counts = voteCounts(data.votes);
  // Searched before it is filtered, so that the search field stays where it is when the filter leaves few rows.
  const { shown: found, search } = useListSearch(all, (e) => `${e.headline} ${e.sub} ${e.first ?? ""} ${e.text}`, "Search the timeline", true);
  const ids = new Set(found.filter((e) => filter === "all" || e.tags.includes(filter)).map((e) => e.id));
  const visible = sections.map((s) => ({ ...s, events: s.events.filter((e) => ids.has(e.id)) })).filter((s) => s.events.length > 0);
  const next = data.next_meeting;
  const acknowledge = onAcknowledge && { onAcknowledge, label: next && next.items.length > 0 ? `Acknowledge & link to ${next.date.slice(0, 4)} AGM` : "Acknowledge" };
  const label = (id: Filter, text: string) => (id === "gaps" ? `${text} (${counts.gaps})` : text);
  return (
    <section aria-label="Engagement & voting timeline">
      <p className="c3-counts">
        {countLine(counts.aligned, "linked & aligned vote", "linked & aligned votes")}
        {countLine(counts.gaps, "engagement–vote gap", "engagement–vote gaps")}
        {countLine(counts.standalone, "standalone vote", "standalone votes")}
      </p>
      <div className="st-filter" role="group" aria-label="Show">
        {FILTERS.map(([id, text]) => <button key={id} type="button" aria-pressed={filter === id} onClick={() => setFilter(id)}>{label(id, text)}</button>)}
      </div>
      {search}
      {all.length === 0 ? <p className="muted">None yet.</p> : visible.length === 0 ? <p className="muted">Nothing matches.</p> : (
        <div className="scroll-box c3-window" tabIndex={0} role="region" aria-label="Timeline">
          {visible.map((s) => (
            <div key={s.heading}>
              <h3>{s.heading}</h3>
              <ol className="c3-events">{s.events.map((e) => <Event key={e.id} event={e} open={openId === e.id} onToggle={() => setOpenId(openId === e.id ? null : e.id)} companyRef={companyRef} acknowledge={acknowledge} />)}</ol>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
