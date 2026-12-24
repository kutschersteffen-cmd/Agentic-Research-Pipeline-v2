import "../../styles/issuer360.css";
import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { typedApi, unwrap } from "../../api/typedClient";
import type { components } from "../../api/schema.gen";
import { useListSearch } from "../../lib/useListSearch";
import { briefFileName, dayMonth, recommendationMark, tableMeeting, type MeetingItem } from "../../lib/issuer360";
import { LoadError } from "../../components/LoadError";
import { dateText } from "../../lib/runs";

/** A day without a time, read in local time so that it never moves. */
const dayText = (day: string) => dateText(`${day.slice(0, 10)}T00:00`);

type WarRoom = components["schemas"]["WarRoom"];

const NONE = <p className="muted">None yet.</p>;
/** "404: Not Found" -> "Not Found". */
const plain = (e: unknown) => (e as Error).message.replace(/^\d+: /, "");

function Section({ title, children }: { title: string; children: ReactNode }) {
  const id = `i360-${title.toLowerCase().replace(/\W+/g, "-")}`;
  return (
    <section aria-labelledby={id} className="i360-section">
      <h3 id={id}>{title}</h3>
      {children}
    </section>
  );
}

function Table({ head, rows }: { head: string[]; rows: ReactNode[][] }) {
  if (rows.length === 0) return NONE;
  return (
    <div className="table-wrap" tabIndex={0} role="region" aria-label="Table, scrolls sideways"><table className="data-table">
      <thead><tr>{head.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
    </table></div>
  );
}

/** A direction as ProxyBeacon shows it: ink for settled ones, amber where a person must act. */
function Direction({ item }: { item: MeetingItem }) {
  const mark = recommendationMark(item.recommendation);
  return <span className={`i360-mark i360-mark-${mark.kind}`}><i aria-hidden="true" /><span>{mark.word}</span></span>;
}

async function downloadBrief(cuuid: string, issuerName: string) {
  const text = unwrap(await typedApi.GET("/api/stewardship/issuers/{company_uuid}/brief", {
    params: { path: { company_uuid: cuuid } }, parseAs: "text",
  }));
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = briefFileName(issuerName);
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** The votes of one company: its meetings, and the item table of the earliest one that still has open items. */
function Meetings({ cuuid }: { cuuid: string }) {
  const meetings = useQuery({ queryKey: ["stewardiq", "meetings", "company", cuuid], retry: false, queryFn: () => api.listVotingMeetings({ status: "all", company_uuid: cuuid }) });
  // The route filters by company_uuid from slice 3 on; until then (and for rows without the field) only exact matches count.
  const list = (meetings.data ?? []).filter((m) => m.company_uuid === cuuid);
  const open = tableMeeting(list);
  const detail = useQuery({ queryKey: ["stewardiq", "meeting", open?.meeting_id], enabled: !!open, retry: false, queryFn: () => api.getVotingMeeting(open!.meeting_id) });
  return (
    <Section title="Meetings and recommendations">
      {meetings.isError && <LoadError what="The meetings" error={meetings.error} />}
      {meetings.isSuccess && list.length === 0 && NONE}
      {list.length > 0 && (
        <ul className="i360-meetings">
          {list.map((m) => (
            <li key={m.meeting_id}>
              <span className="mono">{dayMonth(m.meeting_date)}</span>
              <span>{m.items} ballot items, {m.against_items} against</span>
            </li>
          ))}
        </ul>
      )}
      {open && detail.isError && <p className="error-text" role="alert">{plain(detail.error)}</p>}
      {open && detail.data && (
        <>
          <Table head={["Item", "Resolution", "Mgmt", "House rec"]}
            rows={detail.data.items.map((i) => [i.item_number ?? "—", i.description ?? "—", i.management_recommendation ?? "—", <Direction key={i.item_id} item={i} />])} />
          <p><a href={`#/proxybeacon?meeting=${encodeURIComponent(open.meeting_id)}`}>Open in Proxy Desk</a></p>
        </>
      )}
    </Section>
  );
}

function Commitments({ w }: { w: WarRoom }) {
  const n = w.watchdog.counts;
  return (
    <Section title="Commitments">
      <Table head={["Commitment", "Status", "Target date"]} rows={w.watchdog.commitments.map((c) => [c.text, c.status, c.target_date ? dayText(c.target_date) : "—"])} />
      <p className="muted">{n.open} open · {n.fulfilled} fulfilled · {n.broken} broken</p>
    </Section>
  );
}

function Objectives({ w }: { w: WarRoom }) {
  return (
    <Section title="Engagement objectives">
      {w.objectives.length === 0 ? NONE : (
        <ol className="i360-objectives">
          {w.objectives.map((o) => (
            <li key={o.objective_id}>
              <div><b>{o.description ?? "—"}</b><span>{o.programme_id ?? "—"} · {o.milestone_progress_pct} % of milestones</span></div>
              <span>{o.objective_status ?? "—"}</span>
            </li>
          ))}
        </ol>
      )}
    </Section>
  );
}

function Votes({ votes }: { votes: WarRoom["votes"] }) {
  const { shown, search } = useListSearch(votes, (v) => `${dayMonth(v.meeting_date)} ${v.item_number ?? ""} ${v.description ?? ""} ${v.vote} ${v.against_management ? "against management" : ""}`, "Search votes");
  return (
    <Section title="Votes filed">
      {search}
      {search && shown.length === 0 ? <div className="table-wrap" /> : (
        <Table head={["Meeting", "Item", "Vote", "Against management"]}
          rows={shown.map((v) => [dayMonth(v.meeting_date), `${v.item_number ?? "—"} · ${v.description ?? ""}`, v.vote, v.against_management ? "Against management" : "—"])} />
      )}
    </Section>
  );
}

function Timeline({ items }: { items: components["schemas"]["WarRoomHistoryItem"][] }) {
  const { shown, search } = useListSearch(items, (i) => `${dayMonth(i.occurred_at)} ${i.summary}`, "Search the timeline");
  return (
    <>
      {search}
      <ol className="i360-timeline">
        {shown.map((i) => <li key={`${i.kind}-${i.id}`}><span className="mono">{dayMonth(i.occurred_at)}</span><span>{i.summary}</span></li>)}
      </ol>
    </>
  );
}

export function Dossier({ cuuid }: { cuuid: string }) {
  const [briefError, setBriefError] = useState<string | null>(null);
  const path = { params: { path: { company_uuid: cuuid } } };
  const room = useQuery({
    queryKey: ["stewardiq", "warroom", cuuid], retry: false,
    queryFn: async () => unwrap(await typedApi.GET("/api/stewardship/issuers/{company_uuid}/warroom", path)),
  });
  const history = useQuery({
    queryKey: ["stewardiq", "warroom-history", cuuid], retry: false, enabled: room.isSuccess,
    queryFn: async () => unwrap(await typedApi.GET("/api/stewardship/issuers/{company_uuid}/history", path)),
  });
  if (room.isPending) return <p className="muted loading" role="status">Loading…</p>;
  if (room.isError) return <p className="error-text" role="alert">{plain(room.error)}</p>;
  const w = room.data;
  const timeline = [...(history.data?.items ?? [])].sort((a, b) => (b.occurred_at ?? "").localeCompare(a.occurred_at ?? ""));
  const identifiers = Object.entries(w.identifiers);
  const programmes = w.programmes.filter((p) => p.status !== "none");
  return (
    <section aria-labelledby="i360-issuer" className="i360-dossier">
      <div className="i360-head">
        <div>
          <h2 id="i360-issuer">{w.issuer_name}</h2>
          <p className="muted">{w.sector ?? "Unclassified"} · {w.country ?? "n/a"}</p>
        </div>
        <div className="i360-actions">
          <button type="button" onClick={() => { setBriefError(null); downloadBrief(cuuid, w.issuer_name).catch((e: Error) => setBriefError(plain(e))); }}>Stage gap briefing</button>
          <a className="button-link secondary" href={`#/companies/${encodeURIComponent(cuuid)}`}>Open company ledger</a>
        </div>
      </div>
      {briefError && <p className="error-text" role="alert">The briefing could not be made: {briefError}</p>}
      <div className="i360-two">
        <Section title="Identifiers">
          {identifiers.length === 0 ? NONE : <dl className="i360-ids">{identifiers.map(([k, v]) => <div key={k}><dt>{k}</dt><dd className="mono">{v}</dd></div>)}</dl>}
        </Section>
        <Section title="Programmes">
          {programmes.length === 0 ? NONE : <ul className="i360-plain">{programmes.map((p) => <li key={p.programme_id}>{p.label} · {p.status}</li>)}</ul>}
        </Section>
      </div>
      <Meetings cuuid={cuuid} />
      <Section title="Engagements">
        <Table head={["Theme", "Status", "Interaction", "Coalition role", "VOICE cap"]}
          rows={w.engagements.map((e) => [e.theme ?? "—", e.status ?? "—", e.interaction_class, e.coalition_role, `VOICE cap L${e.max_allowed_influence}`])} />
      </Section>
      <Objectives w={w} />
      <Commitments w={w} />
      <Section title="VOICE assessments">
        <Table head={["Level", "Validation", "Date", "Assessed by"]}
          rows={w.voice_assessments.map((v) => [`L${v.influence_level}`, v.validation_status, dayText(v.assessment_date), v.assessed_by])} />
      </Section>
      <Section title="Sector barriers">
        <Table head={["Region", "Category", "Criterion", "Rating"]} rows={w.sector_barriers.barriers.map((b) => [b.region, b.category, b.criterion, b.rating])} />
      </Section>
      <Votes votes={w.votes} />
      <Section title="Timeline">
        {history.isError && <p className="error-text" role="alert">{plain(history.error)}</p>}
        {history.isSuccess && timeline.length === 0 && NONE}
        <Timeline items={timeline} />
      </Section>
    </section>
  );
}
