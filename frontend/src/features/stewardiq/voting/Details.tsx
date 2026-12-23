import type { ReactNode } from "react";
import type { Line } from "./api";
import { meetingsOf, type MeetingVotes } from "./company";
import type { Votes } from "./cube";
import { DataTable, VoteDot, type Column, type Row } from "./DataTable";
import { useDetails, useOpenPage, type Detail } from "./openDetails";
import { dateText, voteText, type NameOf } from "./names";
import { useVotesOf } from "./useVotesOf";

/** One vote, one meeting or one reason in the right panel. The other votes of the company come from the same request as its page. */

type Props = { votes: Votes; names: NameOf };
type Facts = [string, ReactNode][];

/** `company`: whose votes stand beside this one. `elsewhere`: the panel is open on another page than that of the company. */
export function DetailsPanel({ detail, company, elsewhere, votes, names }: Props & { detail: Detail; elsewhere: boolean; company: Parameters<typeof useVotesOf>[0] }) {
  const { lines, error } = useVotesOf(company);
  const meetings = meetingsOf(lines ?? []);
  if (error) return <p className="error-text" role="alert">{error.message}</p>;
  if (detail.kind === "vote") return <VoteDetails line={detail.line} meetings={meetings} elsewhere={elsewhere} votes={votes} names={names} />;
  if (!lines) return <p className="wg-note" role="status">Loading votes…</p>;
  if (detail.kind === "reason") return <ReasonDetails {...detail} meetings={meetings} names={names} />;
  const meeting = meetings.find((m) => m.id === detail.id);
  return meeting ? <MeetingDetails meeting={meeting} votes={votes} names={names} /> : <p className="wg-note">This meeting is not in the data.</p>;
}

function Facts({ facts }: { facts: Facts }) {
  return <dl className="va-facts">{facts.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>;
}

/** A small table of votes; a row opens the vote. */
function VoteTable({ label, lines, first, firstName, names }: { label: string; lines: Line[]; first: (line: Line) => string; firstName: string; names: NameOf }) {
  const open = useDetails();
  const columns: Column[] = [{ name: firstName }, { name: "Item", long: true }, { name: "Vote" }];
  const rows = lines.map((line): Row => ({ key: line.item_id, onOpen: () => open({ kind: "vote", line }), cells: [first(line), line.issue, <OurVote key="vote" line={line} names={names} />] }));
  return <DataTable label={label} columns={columns} rows={rows} />;
}

function OurVote({ line, names }: { line: Line; names: NameOf }) {
  return <span><VoteDot against={line.against_management} name={line.against_management ? "Against management" : undefined} />{line.vote ? names("vote", line.vote) : "–"}</span>;
}

const dateOf = (line: Line) => (line.meeting_date ? dateText(line.meeting_date) : "–");
/** The funds that voted at the meeting of a line. */
const fundsAt = (votes: Votes, source: string, date: string | null, company: string) => {
  const meeting = votes.meetings.find((m) => m.source === source && m.date === date && votes.companies[m.company].names.includes(company));
  return meeting?.funds.map((f) => votes.funds[f].name).join(", ") || "Not in the data";
};

function VoteDetails({ line, meetings, elsewhere, votes, names }: Props & { line: Line; meetings: MeetingVotes[]; elsewhere: boolean }) {
  const open = useDetails();
  const openPage = useOpenPage();
  const all = meetings.flatMap((m) => m.lines);
  const others = all.filter((l) => l.issue === line.issue && l.meeting_id !== line.meeting_id);
  const ids = line.guidelines.map((g) => g.id);
  const sameReason = line.against_management ? all.filter((l) => l.against_management && l.item_id !== line.item_id && l.guidelines.some((g) => ids.includes(g.id))) : [];
  const { sector } = votes.companies.find((c) => c.names.includes(line.company)) ?? {};
  return (
    <div className="va-details">
      <p className="va-say">{line.description || line.issue}</p>
      <Why line={line} names={names} />
      <Facts facts={[
        ["Our vote", <><VoteDot against={line.against_management} />{voteText(line, names)}</>],
        ["Management advised", line.management_recommendation ? names("vote", line.management_recommendation) : "Not in the data"],
        ["Company", line.company],
        ["Meeting", [dateOf(line), line.meeting_type].filter(Boolean).join(", ")],
        ["Market and sector", [names("country", line.country), sector].filter((x) => x && x !== "Unknown").join(", ") || "Not in the data"],
        ["Proposal category", line.categories.map((c) => names("category", c)).join(", ") || "Other"],
        ["E, S or G", names("pillar", line.pillar)],
        ["Proposed by", line.proponent === "shareholder" ? "Shareholder" : "Management"],
        ["Funds that voted", fundsAt(votes, line.source, line.meeting_date, line.company)],
      ]} />
      <section>
        <h3>The same item at other meetings</h3>
        {others.length ? <VoteTable label="The same item at other meetings" lines={others} first={dateOf} firstName="Meeting" names={names} /> : <p className="wg-note">No other meeting with this item is in the data.</p>}
      </section>
      {sameReason.length > 0 && <section><h3>Voted against for the same reason</h3><VoteTable label="Voted against for the same reason" lines={sameReason} first={dateOf} firstName="Meeting" names={names} /></section>}
      <div className="va-actions">
        <button type="button" className="va-button" onClick={() => open({ kind: "meeting", id: line.meeting_id })}>Open the meeting</button>
        {elsewhere && <button type="button" className="va-button" onClick={() => openPage("company", { company: [line.isin ?? line.company] })}>Open the company page</button>}
      </div>
    </div>
  );
}

/** The published reason word for word, and what our guideline expects. */
function Why({ line, names }: { line: Line; names: NameOf }) {
  if (!line.rationale && !line.against_management) return null;
  return (
    <>
      {(line.rationale || line.guidelines.length > 0) && <section><h3>Published reason</h3>{line.rationale ? <blockquote>{line.rationale}</blockquote> : <p className="wg-note">None. The guideline below follows from the type of item.</p>}</section>}
      {line.guidelines.length > 0 && (
        <section>
          <h3>Our guideline expects</h3>
          {line.guidelines.map((g) => <p key={`${g.id} ${g.section}`} className="va-expects"><b>{names("guideline", g.id)}</b>{g.section && <small>{`Section ${g.section}`}</small>}<span>{g.expects}</span></p>)}
        </section>
      )}
    </>
  );
}

function MeetingDetails({ meeting, votes, names }: Props & { meeting: MeetingVotes }) {
  const { lines, against, date, type } = meeting;
  const [{ company, country, source }] = lines;
  const shareholder = lines.filter((l) => l.proponent === "shareholder").length;
  return (
    <div className="va-details">
      <p className="va-say">{`${company}, ${dateText(date)}`}</p>
      <p className="wg-note">{`We voted against management on ${against} of ${lines.length} items.`}</p>
      <Facts facts={[
        ["Meeting type", type || "Not in the data"], ["Market", names("country", country)], ["Funds that voted", fundsAt(votes, source, date, company)],
        ["Management proposals", lines.length - shareholder], ["Shareholder proposals", shareholder],
      ]} />
      <section><h3>Agenda</h3><VoteTable label="Agenda" lines={lines} first={(l) => l.item_number ?? "–"} firstName="No." names={names} /></section>
    </div>
  );
}

function ReasonDetails({ guideline, meeting: id, meetings, names }: { guideline: string; meeting: string; meetings: MeetingVotes[]; names: NameOf }) {
  const under = (m: MeetingVotes) => m.lines.filter((l) => l.against_management && l.guidelines.some((g) => g.id === guideline));
  const meeting = meetings.find((m) => m.id === id);
  const lines = meeting ? under(meeting) : [];
  const expects = [...new Set(lines.flatMap((l) => l.guidelines.filter((g) => g.id === guideline).map((g) => g.expects)))];
  const published = lines.filter((l) => l.rationale);
  return (
    <div className="va-details">
      <p className="va-say">{names("guideline", guideline)}</p>
      <section><h3>Our guideline expects</h3>{expects.map((text) => <p key={text}>{text}</p>)}</section>
      <section><h3>{`Items on ${meeting ? dateText(meeting.date) : "this day"}`}</h3><VoteTable label="Items" lines={lines} first={(l) => l.item_number ?? "–"} firstName="No." names={names} /></section>
      {published.length > 0 && <section><h3>Published reasons</h3>{[...new Set(published.map((l) => l.rationale!))].map((text) => <blockquote key={text}>{text}</blockquote>)}</section>}
      <section>
        <h3>The same reason at each meeting</h3>
        <DataTable label="The same reason at each meeting" columns={[{ name: "Meeting" }, { name: "Items against", number: true }]} rows={[...meetings].reverse().map((m) => ({ key: m.id, cells: [dateText(m.date), under(m).length || "–"] }))} />
      </section>
    </div>
  );
}
