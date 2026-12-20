import "../../../styles/argusScreens.css";
import "../../../styles/stewardMeridian.css";
import "../../../styles/stewardCockpit.css";
import { useContext, useMemo, useRef, useState } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import { ScreenHead as ArgusScreenHead } from "../../../components/argus/ScreenHead";
import { DotStepper } from "../../../components/workbench/DotStepper";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../../../lib/contextPanel";
import { AskPanelContext } from "../../../lib/useAskChat";
import { engagementKeys } from "../engagements/api";
import { dateText, errorDetail, voteKeys, votesApi } from "../proxybeacon/votes";

// All meetings, not only the open ones: the votes decided this year and the meetings nobody has touched yet count too.
const allMeetings = () => typedApi.GET("/api/stewardship/voting/meetings", { params: { query: { status: "all", limit: 1000 } } }).then((r) => unwrap(r));
const DETAIL_CAP = 20; // cap per-meeting detail fetches; full multi-year analytics live in ProxyDesk
import { openIssues } from "../../../lib/engagements";
import { inWindow, keyFigures, pipeline, SEGMENTS, statistics, upcomingEngagements, votingThisYear, windowOf, type Segment } from "../../../lib/stewardCockpit";
import type { EngagementRecord } from "../../../types";

/** `#/stewardiq` (spec research-workbench, slice 7): upcoming votes and engagements, statistics, this year's votes and the pipeline.
 * Clicking a vote or engagement row opens its live governance summary in the Right Panel without leaving the page. */
export function StewardCockpit() {
  const [segment, setSegment] = useState<Segment>("Region");
  const [picked, setPicked] = useState<{ kind: "vote"; id: string } | { kind: "eng"; key: string } | null>(null);
  const showPanel = useContext(PanelShowContext);
  const ask = useContext(AskPanelContext);
  const askRef = useRef(ask);
  askRef.current = ask;
  const now = useMemo(() => new Date(), []);
  const win = useMemo(() => windowOf(now), [now]);
  const meetings = useQuery({ queryKey: ["stewardiq", "cockpit", "meetings"], queryFn: allMeetings });
  const records = useQuery({ queryKey: engagementKeys.records, queryFn: async () => ((await api.listEngagementRecords()) as { records: EngagementRecord[] }).records });
  const issuers = useQuery({ queryKey: ["stewardiq", "issuers"], queryFn: async () => unwrap(await typedApi.GET("/api/stewardship/issuers")).issuers });
  const year = now.getFullYear();
  const thisYear = (meetings.data ?? []).filter((m) => m.meeting_date?.startsWith(String(year)));
  const latest = [...thisYear].sort((a, b) => (b.meeting_date ?? "").localeCompare(a.meeting_date ?? "")).slice(0, DETAIL_CAP);
  const details = useQueries({ queries: latest.map((m) => ({ queryKey: voteKeys.meeting(m.meeting_id), queryFn: () => votesApi.meeting(m.meeting_id) })) });

  const recs = useMemo(() => records.data ?? [], [records.data]);
  const votes = useMemo(
    () => (meetings.data ?? []).filter((m) => inWindow(m.meeting_date, win)).sort((a, b) => (a.meeting_date ?? "").localeCompare(b.meeting_date ?? "")),
    [meetings.data, win],
  );
  const actions = useMemo(() => upcomingEngagements(recs, win), [recs, win]);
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

  const panelSelection = useMemo<PanelSelection | null>(() => {
    if (!picked) return null;
    if (picked.kind === "vote") {
      const m = votes.find((v) => v.meeting_id === picked.id);
      if (!m) return null;
      const issuer = m.company_name ?? m.meeting_id;
      return {
        title: issuer,
        detail: `AGM · ${m.meeting_date ? dateText(m.meeting_date) : "Date TBD"}`,
        clearOnEscape: () => setPicked(null),
        actions: (
          <>
            <a className="btn-primary" href={`#/proxybeacon?meeting=${encodeURIComponent(m.meeting_id)}`}>Open ballot in ProxyBeacon</a>
            <button
              type="button"
              className="secondary"
              onClick={() => askRef.current.about(
                { workspace: "stewardiq" },
                `Explain our proxy voting stance, historical votes, and rationale for ${issuer} (meeting ${m.meeting_id}).`,
                { skill: "voice-portfolio-stewardship", format: "vote_rationale" },
              )}
            >
              Ask Vote Rationale
            </button>
          </>
        ),
        tabs: {},
        panes: [{
          id: "meeting",
          label: "Ballot",
          content: (
            <dl className="run-facts">
              <dt>Agenda items</dt><dd className="mono">{m.items}</dd>
              <dt>Open items</dt><dd className="mono">{m.open_items}</dd>
              <dt>Against items</dt><dd className="mono">{m.against_items}</dd>
              <dt>Meeting ID</dt><dd className="mono">{m.meeting_id}</dd>
            </dl>
          ),
        }],
      };
    }
    const a = actions.find((x) => x.key === picked.key);
    if (!a) return null;
    return {
      title: a.company,
      detail: `${a.theme.replace(/_/g, " ")} · Due ${dateText(a.due)}`,
      clearOnEscape: () => setPicked(null),
      actions: (
        <>
          <a className="btn-primary" href="#/engagements">Open in Engagements</a>
          <button
            type="button"
            className="secondary"
            onClick={() => askRef.current.about(
              { workspace: "stewardiq" },
              `Summarize engagement history, VOICE classification, and milestone progress for ${a.company} on ${a.theme.replace(/_/g, " ")}.`,
              { skill: "voice-portfolio-stewardship", format: "issuer_dossier" },
            )}
          >
            Ask Engagement Dossier
          </button>
        </>
      ),
      tabs: {},
      panes: [{
        id: "engagement",
        label: "Action",
        content: (
          <dl className="run-facts">
            <dt>Theme</dt><dd>{a.theme.replace(/_/g, " ")}</dd>
            <dt>Next action</dt><dd>{a.action}</dd>
            <dt>Due</dt><dd className="mono">{dateText(a.due)}</dd>
          </dl>
        ),
      }],
    };
  }, [picked, votes, actions]);
  useContextSelection(panelSelection);

  return (
    <section className="page scr scr-page sc-page st-meridian">
      <ArgusScreenHead screen="StewardIQ" crumbs="Overview">
        <a className="st-ghost" href="#/proxybeacon/analytics">Open ProxyDesk</a>
      </ArgusScreenHead>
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
                <tr key={m.meeting_id} aria-selected={picked?.kind === "vote" && picked.id === m.meeting_id} onClick={() => { setPicked({ kind: "vote", id: m.meeting_id }); showPanel(); }}>
                  <td><a href={`#/proxybeacon?meeting=${encodeURIComponent(m.meeting_id)}`} onClick={(e) => e.stopPropagation()}>{m.company_name ?? m.meeting_id}</a></td>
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
                <tr key={a.key} aria-selected={picked?.kind === "eng" && picked.key === a.key} onClick={() => { setPicked({ kind: "eng", key: a.key }); showPanel(); }}>
                  <td><a href="#/engagements" onClick={(e) => e.stopPropagation()}>{a.company}</a></td><td>{a.theme.replace(/_/g, " ")}</td><td>{a.action}</td><td>{dateText(a.due)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section aria-labelledby="sc-stats">
        <h2 id="sc-stats">Statistics</h2>
        <div className="sc-segment st-seg" role="group" aria-label="Group by">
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
        {thisYear.length > DETAIL_CAP && (
          <p className="muted">
            For and Abstain count the latest {DETAIL_CAP} of {thisYear.length} meetings this year.{" "}
            <a href="#/proxybeacon/analytics">Open full multi-year analytics in ProxyDesk</a>
          </p>
        )}
        <KeyFigures figures={[{ label: "For", value: String(voting.for) }, { label: "Against", value: String(againstAll) }, { label: "Abstain", value: String(voting.abstain) }]} />
      </section>

      <section aria-labelledby="sc-pipe">
        <h2 id="sc-pipe">Pipeline</h2>
        <DotStepper horizontal steps={steps.map((s) => ({ label: `${s.label} · ${s.count}`, state: s.count > 0 ? "done" : "idle" }))} />
      </section>
    </section>
  );
}
