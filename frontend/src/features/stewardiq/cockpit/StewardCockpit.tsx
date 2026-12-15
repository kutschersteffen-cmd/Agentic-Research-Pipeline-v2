import "../../../styles/stewardCockpit.css";
import { useMemo, useState } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import { DotStepper } from "../../../components/workbench/DotStepper";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { ScreenHead } from "../../../components/ScreenHead";
import { engagementKeys } from "../engagements/api";
import { dateText, errorDetail, voteKeys, votesApi } from "../proxybeacon/votes";

// All meetings, not only the open ones: the votes decided this year and the meetings nobody has touched yet count too.
const allMeetings = () => typedApi.GET("/api/stewardship/voting/meetings", { params: { query: { status: "all", limit: 1000 } } }).then((r) => unwrap(r));
const DETAIL_CAP = 100; // one request per meeting: the For and Abstain counts read the latest 100 of this year
import { openIssues } from "../../../lib/engagements";
import { inWindow, keyFigures, pipeline, SEGMENTS, statistics, upcomingEngagements, votingThisYear, windowOf, type Segment } from "../../../lib/stewardCockpit";
import type { EngagementRecord } from "../../../types";

/** `#/stewardiq` (spec research-workbench, slice 7): upcoming votes and engagements, statistics, this year's votes and the pipeline. */
export function StewardCockpit() {
  const [segment, setSegment] = useState<Segment>("Region");
  const now = new Date();
  const win = windowOf(now);
  const meetings = useQuery({ queryKey: ["stewardiq", "cockpit", "meetings"], queryFn: allMeetings });
  const records = useQuery({ queryKey: engagementKeys.records, queryFn: async () => ((await api.listEngagementRecords()) as { records: EngagementRecord[] }).records });
  const issuers = useQuery({ queryKey: ["stewardiq", "issuers"], queryFn: async () => unwrap(await typedApi.GET("/api/stewardship/issuers")).issuers });
  const year = now.getFullYear();
  const thisYear = (meetings.data ?? []).filter((m) => m.meeting_date?.startsWith(String(year)));
  const latest = [...thisYear].sort((a, b) => (b.meeting_date ?? "").localeCompare(a.meeting_date ?? "")).slice(0, DETAIL_CAP);
  const details = useQueries({ queries: latest.map((m) => ({ queryKey: voteKeys.meeting(m.meeting_id), queryFn: () => votesApi.meeting(m.meeting_id) })) });

  const recs = records.data ?? [];
  const votes = (meetings.data ?? []).filter((m) => inWindow(m.meeting_date, win)).sort((a, b) => (a.meeting_date ?? "").localeCompare(b.meeting_date ?? ""));
  const actions = upcomingEngagements(recs, win);
  const where = useMemo(() => {
    const list = issuers.data ?? [];
    return (id: string | null | undefined, name: string | null | undefined) => {
      const i = list.find((x) => x.company_uuid === id) ?? list.find((x) => x.name === name);
      return { sector: i?.sector ?? null, country: i?.country ?? null };
    };
  }, [issuers.data]);
  const stats = statistics(segment, recs, where, thisYear);
  const voting = votingThisYear(details.flatMap((d) => (d.data ? [d.data] : [])), year);
  const againstAll = thisYear.reduce((n, m) => n + m.against_items, 0); // from the meeting rows, like Statistics: all of this year, not the latest 100
  const figures = keyFigures(recs, thisYear);
  const steps = pipeline(openIssues(recs).map((r) => r.issue));
  const failed = meetings.error ?? records.error;

  return (
    <div className="page scr-page sc-page">
      <ScreenHead workspace={["StewardIQ", "#/stewardiq"]} crumbs={[["Overview"]]} title="StewardIQ" lead="Votes and engagements coming up, and where the pipeline stands." />
      {failed && <p className="error-text" role="alert">{errorDetail(failed)}</p>}
      <KeyFigures figures={[
        { label: "Companies engaged", value: String(figures.companies) },
        { label: `Meetings voted ${year}`, value: String(figures.voted) },
        { label: "Share against", value: figures.againstShare === null ? "" : `${figures.againstShare}%` },
      ]} />

      <section aria-labelledby="sc-votes">
        <h2 id="sc-votes">Upcoming votes</h2>
        {meetings.isSuccess && votes.length === 0 ? <p className="muted">No meeting in the next 30 days.</p> : (
          <table className="data-table">
            <thead><tr><th>Company</th><th>Meeting</th><th>Items</th><th>Open</th><th>Against</th></tr></thead>
            <tbody>
              {votes.map((m) => (
                <tr key={m.meeting_id}>
                  <td><a href={`#/proxybeacon?meeting=${encodeURIComponent(m.meeting_id)}`}>{m.company_name ?? m.meeting_id}</a></td>
                  <td>{m.meeting_date ? dateText(m.meeting_date) : "–"}</td><td>{m.items}</td><td>{m.open_items}</td><td>{m.against_items}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section aria-labelledby="sc-eng">
        <h2 id="sc-eng">Upcoming engagements</h2>
        {records.isSuccess && actions.length === 0 ? <p className="muted">No next action due in the next 30 days.</p> : (
          <table className="data-table">
            <thead><tr><th>Company</th><th>Theme</th><th>Next action</th><th>Due</th></tr></thead>
            <tbody>
              {actions.map((a) => (
                <tr key={a.key}><td><a href="#/engagements">{a.company}</a></td><td>{a.theme.replace(/_/g, " ")}</td><td>{a.action}</td><td>{dateText(a.due)}</td></tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section aria-labelledby="sc-stats">
        <h2 id="sc-stats">Statistics</h2>
        <div className="sc-segment" role="group" aria-label="Group by">
          {SEGMENTS.map((s) => <button key={s} type="button" className={s === segment ? "nav-tab active" : "nav-tab"} aria-pressed={s === segment} onClick={() => setSegment(s)}>{s}</button>)}
        </div>
        <table className="data-table">
          <thead><tr><th>{segment}</th><th>Engagements</th><th>Votes against</th></tr></thead>
          <tbody>
            {stats.map((r) => <tr key={r.group}><td>{r.group}</td><td>{r.engagements}</td><td>{r.against ?? "—"}</td></tr>)}
            {stats.length === 0 && <tr><td colSpan={3} className="muted">Nothing to count yet.</td></tr>}
          </tbody>
        </table>
      </section>

      <section aria-labelledby="sc-voting">
        <h2 id="sc-voting">Voting</h2>
        {thisYear.length > DETAIL_CAP && <p className="muted">For and Abstain count the latest {DETAIL_CAP} of {thisYear.length} meetings this year.</p>}
        <KeyFigures figures={[{ label: "For", value: String(voting.for) }, { label: "Against", value: String(againstAll) }, { label: "Abstain", value: String(voting.abstain) }]} />
      </section>

      <section aria-labelledby="sc-pipe">
        <h2 id="sc-pipe">Pipeline</h2>
        <DotStepper horizontal steps={steps.map((s) => ({ label: `${s.label} · ${s.count}`, state: s.count > 0 ? "done" : "idle" }))} />
      </section>
    </div>
  );
}
