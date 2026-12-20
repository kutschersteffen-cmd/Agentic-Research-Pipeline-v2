import "../../styles/issuer360.css";
import { createContext, useContext, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { typedApi, unwrap } from "../../api/typedClient";
import type { components } from "../../api/schema.gen";
import { briefFileName, dayMonth, recommendationMark, tableMeeting, type MeetingItem } from "../../lib/issuer360";

type WarRoom = components["schemas"]["WarRoom"];

const NONE = <p className="muted">None yet.</p>;
/** "404: Not Found" -> "Not Found". */
const plain = (e: unknown) => (e as Error).message.replace(/^\d+: /, "");

/** The dossier on a company page (spec research-workbench, slice 3) has no name head, and its section titles are `h2`. */
const Bare = createContext(false);

function Section({ title, children }: { title: string; children: ReactNode }) {
  const id = `i360-${title.toLowerCase().replace(/\W+/g, "-")}`;
  const Heading = useContext(Bare) ? "h2" : "h3";
  return (
    <section aria-labelledby={id} className="i360-section">
      <Heading id={id}>{title}</Heading>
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
  const { data, error, response } = await typedApi.GET("/api/stewardship/issuers/{company_uuid}/brief", {
    params: { path: { company_uuid: cuuid } }, parseAs: "text",
  });
  if (!response.ok || error !== undefined) throw new Error(`${response.status}: brief failed`);
  const url = URL.createObjectURL(new Blob([data ?? ""], { type: "text/markdown" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = briefFileName(issuerName);
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** The votes of one company: its meetings, and the item table of the earliest one that still has open items. */
function Meetings({ cuuid }: { cuuid: string }) {
  const bare = useContext(Bare); // the company page has its own "Open in ProxyBeacon" link
  const meetings = useQuery({ queryKey: ["stewardiq", "meetings", "company", cuuid], retry: false, queryFn: () => api.listVotingMeetings({ status: "all", company_uuid: cuuid }) });
  // The route filters by company_uuid from slice 3 on; until then (and for rows without the field) only exact matches count.
  const list = (meetings.data ?? []).filter((m) => m.company_uuid === cuuid);
  const open = tableMeeting(list);
  const detail = useQuery({ queryKey: ["stewardiq", "meeting", open?.meeting_id], enabled: !!open, retry: false, queryFn: () => api.getVotingMeeting(open!.meeting_id) });
  return (
    <Section title="Meetings and recommendations">
      {meetings.isError && <p className="error-text" role="alert">The meetings could not be loaded: {plain(meetings.error)}</p>}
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
          <p><a href={`#/proxybeacon?meeting=${encodeURIComponent(open.meeting_id)}`}>{bare ? "Open this meeting in ProxyBeacon" : "Open in ProxyBeacon"}</a></p>
        </>
      )}
    </Section>
  );
}

function Commitments({ w }: { w: WarRoom }) {
  const n = w.watchdog.counts;
  return (
    <Section title="Commitments">
      <Table head={["Commitment", "Status", "Target date"]} rows={w.watchdog.commitments.map((c) => [c.text, c.status, c.target_date ?? "—"])} />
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

export function Dossier({ cuuid, bare = false }: { cuuid: string; bare?: boolean }) {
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
  if (room.isPending) return <p className="muted" role="status">Loading…</p>;
  if (room.isError) return <p className="error-text" role="alert">{plain(room.error)}</p>;
  const w = room.data;
  const timeline = [...(history.data?.items ?? [])].sort((a, b) => (b.occurred_at ?? "").localeCompare(a.occurred_at ?? ""));
  const identifiers = Object.entries(w.identifiers);
  const programmes = w.programmes.filter((p) => p.status !== "none");
  const briefing = <button type="button" onClick={() => { setBriefError(null); downloadBrief(cuuid, w.issuer_name).catch((e: Error) => setBriefError(e.message)); }}>Stage gap briefing</button>;
  return (
    <Bare.Provider value={bare}>
    <section aria-labelledby={bare ? undefined : "i360-issuer"} className="i360-dossier">
      {bare ? <div className="i360-actions">{briefing}</div> : (
        <div className="i360-head">
          <div>
            <h2 id="i360-issuer">{w.issuer_name}</h2>
            <p className="muted">{w.sector ?? "Unclassified"} · {w.country ?? "n/a"}</p>
          </div>
          <div className="i360-actions">
            {briefing}
            <a className="button-link secondary" href={`#/companies/${encodeURIComponent(cuuid)}`}>Open company ledger</a>
          </div>
        </div>
      )}
      {briefError && <p className="error-text" role="alert">{briefError}</p>}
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
          rows={w.voice_assessments.map((v) => [`L${v.influence_level}`, v.validation_status, v.assessment_date, v.assessed_by])} />
      </Section>
      <Section title="Sector barriers">
        <Table head={["Region", "Category", "Criterion", "Rating"]} rows={w.sector_barriers.barriers.map((b) => [b.region, b.category, b.criterion, b.rating])} />
      </Section>
      <Section title="Votes filed">
        <Table head={["Meeting", "Item", "Vote", "Against management"]}
          rows={w.votes.map((v) => [dayMonth(v.meeting_date), `${v.item_number ?? "—"} · ${v.description ?? ""}`, v.vote, v.against_management ? "Against management" : "—"])} />
      </Section>
      <Section title="Timeline">
        {history.isError && <p className="error-text" role="alert">{plain(history.error)}</p>}
        {history.isSuccess && timeline.length === 0 && NONE}
        <ol className="i360-timeline">
          {timeline.map((i) => <li key={`${i.kind}-${i.id}`}><span className="mono">{dayMonth(i.occurred_at)}</span><span>{i.summary}</span></li>)}
        </ol>
      </Section>
    </section>
    </Bare.Provider>
  );
}
