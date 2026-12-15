import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import type { ReactNode } from "react";
import type { S } from "../../../types";
import { useCompanyGroups } from "./useCompanyGroups";
import { useCompanyRatings, useLedgerTab } from "./companyQueries";
import { SERIES_LABEL, valueText } from "./ledgerFormat";

type Row = S["ValueRow"];
const CLOSED = /closed|complete|done|withdrawn/i;

/** A line through a series' values, oldest to newest; nothing for fewer than two. */
function Sparkline({ values }: { values: number[] }) {
  if (values.length < 2) return null;
  const [lo, hi] = [Math.min(...values), Math.max(...values)];
  const points = values.map((v, i) => `${(i / (values.length - 1)) * 80},${hi === lo ? 8 : 16 - ((v - lo) / (hi - lo)) * 16}`).join(" ");
  return <svg className="wb-spark" width="80" height="16" viewBox="0 0 80 16" role="img" aria-label={`${values.length} years`}><polyline points={points} fill="none" stroke="currentColor" strokeWidth="1.5" /></svg>;
}

const Section = ({ title, children }: { title: string; children: ReactNode }) => <section className="wb-section"><h2>{title}</h2>{children}</section>;



/** Values: the Trends series, one row each with its latest value, fiscal year and a sparkline where the ledger has more than one year.
 * Where the ledger has no Trends (no provider figures, as in the demo pack), the numbers of the Transition tab stand in. */
function Values({ company }: { company: string }) {
  const trends = useLedgerTab(company, "trends");
  const transition = useLedgerTab(company, "transition", !trends.isPending);
  const series = (trends.data?.content as Partial<S["TrendsContent"]> | undefined)?.series ?? {};
  let rows = Object.entries(series).flatMap(([key, list]) => {
    const found = (Array.isArray(list) ? list : []).filter((r): r is Row => !!r && typeof r.value === "number");
    return found.length ? [{ key, label: SERIES_LABEL[key] ?? key, latest: found[found.length - 1], values: found.map((r) => r.value as number) }] : [];
  });
  if (rows.length === 0) {
    const byField = new Map<string, Row[]>(); // the transition rows come newest period first
    for (const r of (transition.data?.content as Partial<S["TransitionContent"]> | undefined)?.rows ?? []) {
      if (typeof r.value === "number") byField.set(r.field_id, [...(byField.get(r.field_id) ?? []), r]);
    }
    rows = [...byField.entries()].map(([key, list]) => ({ key, label: list[0].label, latest: list[0], values: list.map((r) => r.value as number).reverse() }));
  }
  const error = trends.error ?? transition.error;
  if (error) return <p className="error-text" role="alert">{error.message}</p>;
  if (rows.length === 0) return <p className="muted">{trends.isPending || transition.isPending ? "Loading…" : "No values yet."}</p>;
  return (
    <table className="co-table company-values">
      <caption className="visually-hidden">Values</caption>
      <thead><tr><th scope="col">Value</th><th scope="col">Latest</th><th scope="col">Year</th><th scope="col">Trend</th><th scope="col">Source and status</th></tr></thead>
      <tbody>
        {rows.map(({ key, label, latest, values }) => (
          <tr key={key}>
            <td><a href={`#/companies/${encodeURIComponent(company)}/history?field=${encodeURIComponent(latest.field_id)}&fact=${latest.fact_id}`}>{label}</a></td>
            <td className="mono">{valueText(latest.value, latest.unit)}</td>
            <td className="mono">{latest.fy != null ? `FY${latest.fy}` : "—"}</td>
            <td><Sparkline values={values} /></td>
            <td>{latest.source_label || latest.source_kind || "Source unavailable"} · {latest.status || "Status unknown"}<br />{latest.period_end} {latest.basis}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Connections: the groups that hold the company, the holders the ledger names, and its open engagements. */
function Connections({ head }: { head: S["LedgerHead"] }) {
  const groups = useCompanyGroups();
  const holdings = useLedgerTab(head.id, "holdings");
  const stewardship = useLedgerTab(head.id, "stewardship");
  const inGroups = groups.all.filter((g) => g.members?.includes(head.id));
  const votes = (stewardship.data?.content as Partial<S["StewardshipContent"]> | undefined)?.votes ?? [];
  const holders = (holdings.data?.content as Partial<S["HoldingsContent"]> | undefined)?.holders ?? [];
  const open = ((stewardship.data?.content as Partial<S["StewardshipContent"]> | undefined)?.engagements ?? []).filter((e) => !CLOSED.test(e.status ?? ""));
  if (holdings.isError || stewardship.isError || (groups.settled && !groups.loaded)) return <p role="alert">Connection data incomplete.</p>;
  if (holdings.isPending || stewardship.isPending || !groups.settled) return <p role="status">Loading connections…</p>;
  if (!votes.length && !inGroups.length && !holders.length && !open.length) return <p className="muted">No connections yet.</p>;
  return (
    <ul className="wb-lines">
      {inGroups.map((g) => <li key={g.group_id ?? g.name}><span>Group</span><a href={g.kind === "companies" ? `#/companies?group=${encodeURIComponent(g.group_id ?? "")}` : "#/portfolios"}>{g.name}</a></li>)}
      {holders.map((h) => <li key={`${h.kind}:${h.holder_id}`}><span>Held by</span><span className="mono">{h.holder_id}</span><span className="muted">{h.kind}{h.weight_pct != null ? ` · ${h.weight_pct.toFixed(2)}%` : ""}</span></li>)}
      {votes.map(v => <li key={v.meeting_id}><span>Vote</span><a href={`#/proxybeacon?meeting=${encodeURIComponent(v.meeting_id)}`}>{v.meeting_type || "Meeting"} · {v.meeting_date || v.meeting_id}</a></li>)}
      {open.map((e) => <li key={e.engagement_id}><span>Engagement</span><a href={`#/engagements?company=${encodeURIComponent(head.id)}&issue=${encodeURIComponent(e.engagement_id)}`}>{e.theme ?? e.engagement_id}</a><span className="muted">{e.status ?? "—"}</span></li>)}
    </ul>
  );
}

/** The Overview tab: Values, Ratings, Notes and Connections. */
export function CompanyOverview({ head }: { head: S["LedgerHead"] }) {
  const ratings = useCompanyRatings(head);
  const notes = useQuery({ queryKey: ["steward-notes", head.id], queryFn: () => api.getNotes(head.id) });
  return (
    <>
      <Section title="Values"><Values company={head.id} /></Section>
      <Section title="Ratings">
        {ratings.isError ? <p role="alert">Ratings unavailable. <button onClick={() => void ratings.refetch()}>Retry ratings</button></p> : ratings.data?.length ? (
          <ul className="wb-lines">
            {ratings.data.map((r) => (
              <li key={r.rating_id}><a href={`#/argus/ratings/${encodeURIComponent(r.rating_id)}`}>{r.name}</a><span className="mono">{r.letter}</span><span className="muted">version {r.version}{r.provisional ? " · provisional" : ""}</span></li>
            ))}
          </ul>
        ) : <p className="muted">{ratings.isPending ? "Loading…" : "No ratified rating covers this company."}</p>}
      </Section>
      <Section title="Notes">
        {notes.isPending && <p role="status">Loading notes…</p>}
        {notes.isError && <p role="alert">Notes unavailable. <button onClick={() => void notes.refetch()}>Retry notes</button></p>}
        {notes.isSuccess && notes.data?.notes?.length === 0 && <p>No stewardship notes for this company ID.</p>}
        {notes.data?.notes?.map(note => <article key={note.note_id}><p>{note.text}</p><small>{note.by} · {note.at} · {note.scope}</small></article>)}
      </Section>
      <Section title="Connections"><Connections head={head} /></Section>
    </>
  );
}
