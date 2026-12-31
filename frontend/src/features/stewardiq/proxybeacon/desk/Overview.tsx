import { useEffect, useRef } from "react";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Icon } from "../../../../components/Icon";
import { WorkButton } from "../../../../components/WorkButton";
import { useListSearch } from "../../../../lib/useListSearch";
import { deskApi, deskKeys, type FilingsLog } from "../deskApi";
import { reviewKeys, reviewsApi, type ResearchedMeeting } from "../reviews";
import { dateText, errorDetail, IN_FLIGHT } from "../votes";
import { CsvButtons } from "./CsvButtons";
import { billions, isAgainst, millions, pct, STEP } from "./format";
import { LoadFilings } from "./LoadFilings";
import { Metric } from "./Metric";
import { useViewed, useViewedJudgements, type Judged } from "./viewed";

/** `#/proxybeacon`: the four figures, loading of filings, and the meetings with finished research. */
export function Overview() {
  const meetings = useQuery({ queryKey: reviewKeys.meetings, queryFn: reviewsApi.meetings });
  const viewed = useViewed();
  const rows = meetings.data?.meetings ?? [];
  const { judged } = useViewedJudgements(viewed, rows.map((m) => m.meeting_id));
  const counts = rows.map((m) => countOf(m, judged));
  const total = (pick: (c: Counts) => number) => counts.reduce((n, c) => n + pick(c), 0);
  const open = total((c) => c.open);
  const known = (n: number) => (meetings.data ? String(n) : "—"); // a figure nobody received is unknown, never zero
  const ratings = rows.reduce((n, m) => n + m.rated, 0);
  // Only the house policy is confirmed, and a meeting that is over asks for no decision.
  const toConfirm = judged ? 0 : rows.reduce((n, m) => n + (m.held ? 0 : m.to_confirm ?? 0), 0);
  const noneAhead = rows.length > 0 && rows.every((m) => m.held);
  return (
    <div className="dk-page">
      <div className="dk-metrics">
        <Metric label="SEC filing sets" value={known(rows.length)} note="DEF 14A + 10-K + 10-Q" icon="Document" />
        <Metric label="Ballot items evaluated" value={known(total((c) => c.items))} note={`Policy: ${viewed.name}`} icon="Rule" />
        <Metric label="Against management" value={known(total((c) => c.against))} note="Recommendations against management" icon="Alert" />
        <Metric label="Open for analysts" value={known(open)} note={toConfirm > 0 ? `${toConfirm} more to confirm` : noneAhead ? "No meeting ahead" : meetings.data ? `${ratings} rating${ratings === 1 ? "" : "s"} by people` : "Waiting for a decision"} icon="Edit" warn={open > 0} />
      </div>
      <LoadFilings />
      <MeetingTable meetings={rows} counts={counts} pending={meetings.isPending} error={meetings.isError ? errorDetail(meetings.error) : null} onRetry={() => void meetings.refetch()} />
    </div>
  );
}

type Counts = { items: number; against: number; open: number };

/** The items of a meeting by the policy being viewed: the stored recommendations for the house policy, else the engine's answer. */
function countOf(m: ResearchedMeeting, judged: Map<string, Judged> | null): Counts {
  if (!judged) return { items: m.items, against: m.against_items + m.abstain_items, open: m.held ? 0 : m.refer_items };
  const mine = [...judged.values()].filter((j) => j.meeting_id === m.meeting_id);
  return { items: m.items, against: mine.filter((j) => isAgainst(j.direction)).length, open: m.held ? 0 : mine.filter((j) => j.direction === "refer").length };
}

function MeetingTable({ meetings, counts, pending, error, onRetry }: { meetings: ResearchedMeeting[]; counts: Counts[]; pending: boolean; error: string | null; onRetry: () => void }) {
  const navigate = useNavigate();
  const active = useActiveLoads();
  const profiles = useQueries({ queries: meetings.map((m) => ({ queryKey: deskKeys.profile(m.meeting_id), queryFn: () => deskApi.profile(m.meeting_id), staleTime: 60_000 })) });
  const { shown, search } = useListSearch(meetings.map((m, i) => ({ m, i })), ({ m }) => `${m.company_name ?? m.meeting_id}`, "Search meetings");
  return (
    <section className="dk-list" aria-label="Annual meetings">
      <div className="dk-head">
        <h2><Icon name="Meeting" />Annual meetings {!pending && !error && <span className="dk-count">{meetings.length}</span>}</h2>
        <span className="pd-quiet">Select a row to open Research &amp; Ballot</span>
        <CsvButtons only="copy" />
      </div>
      {search}
      {error && <div className="pd-state" role="alert"><p>The meetings could not be loaded.</p><p className="pd-quiet">{error}</p><WorkButton className="secondary" onClick={async () => onRetry()}>Try again</WorkButton></div>}
      {pending && <p className="pd-state loading">Loading meetings…</p>}
      <div className="pd-scroll scroll-box" tabIndex={0} role="region" aria-label="Meetings with finished research">
        <table className="pd-table dk-table phone-rows">
          <thead><tr><th>Company</th><th>Meeting</th><th>Revenue / 1Y TSR</th><th>Board ind.</th><th>CEO pay</th><th>Status</th></tr></thead>
          <tbody>
            {active.map((l) => <LoadLine key={l.meeting_id} log={l} />)}
            {shown.map(({ m, i }) => {
              const p = profiles[i]?.data;
              const c = counts[i];
              const go = () => navigate(`/proxybeacon/research?meeting=${encodeURIComponent(m.meeting_id)}`);
              return (
                <tr key={m.meeting_id} data-row onClick={go}>
                  <td>
                    <a href={`#/proxybeacon/research?meeting=${encodeURIComponent(m.meeting_id)}`} onClick={(e) => e.stopPropagation()}><strong>{m.company_name ?? m.meeting_id}</strong></a>
                    {p?.ticker && <span className="dk-ticker">{p.ticker}</span>}
                  </td>
                  <td>{m.meeting_date ? dateText(m.meeting_date) : "No date"}</td>
                  <td data-label="Revenue / 1Y TSR">{billions(p?.figures?.revenue)}{p?.figures?.tsr_pct != null && <span className="dk-good"> {pct(p.figures.tsr_pct)} TSR</span>}</td>
                  <td data-label="Board ind.">{pct(p?.key_figures.independence_pct)}</td>
                  <td data-label="CEO pay">{millions(p?.key_figures.ceo_pay)}{p?.key_figures.ceo_pay_ratio != null && <span className="pd-quiet"> ({p.key_figures.ceo_pay_ratio}:1)</span>}</td>
                  <td data-label="Status">
                    <span className="dk-pill" data-against={c.against > 0 || undefined}>{c.against} / {c.items} against</span>
                    {m.held ? <span className="pd-quiet"> Meeting held</span> : c.open > 0 && <span className="pd-need dk-open"> {c.open} open</span>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {!pending && !error && meetings.length === 0 && active.length === 0 && <p className="pd-quiet">No finished research yet. Load the filings of a company above, or let Argus finish a meeting.</p>}
    </section>
  );
}

/** The loads that run or failed; while one runs the list is read again, and the meetings when it has ended. */
function useActiveLoads(): FilingsLog[] {
  const qc = useQueryClient();
  const active = useQuery({
    queryKey: deskKeys.filings, queryFn: deskApi.activeFilings,
    refetchInterval: (q) => (q.state.data?.some((l) => IN_FLIGHT.includes(l.status)) ? 3000 : false),
  });
  const running = (active.data ?? []).filter((l) => IN_FLIGHT.includes(l.status)).length;
  const before = useRef(0);
  useEffect(() => {
    if (running < before.current) void qc.invalidateQueries({ queryKey: reviewKeys.all });
    before.current = running;
  }, [running, qc]);
  return active.data ?? [];
}

function LoadLine({ log }: { log: FilingsLog }) {
  const qc = useQueryClient();
  const failed = log.status === "failed";
  const step = Object.entries(log.steps).find(([, s]) => s.status === "running")?.[0] ?? Object.entries(log.steps).find(([, s]) => s.status === "pending")?.[0];
  const message = log.error ?? Object.values(log.steps).find((s) => s.status === "failed")?.message ?? "The load failed.";
  const retry = async () => { await deskApi.loadFilings({ meeting_id: log.meeting_id }); await qc.invalidateQueries({ queryKey: deskKeys.filings }); };
  return (
    <tr className="dk-load-line" data-failed={failed || undefined}>
      <td><strong>{log.company ?? log.meeting_id}</strong></td>
      <td colSpan={4} className={failed ? "error-text" : "pd-quiet"}>{failed ? message : `${step ? STEP[step] ?? step : "Waiting to start"}…`}</td>
      <td>
        {failed ? <WorkButton className="secondary" onClick={retry}>Try again</WorkButton> : <span className="dk-pill dk-running"><Icon name="Running" />Reading</span>}
      </td>
    </tr>
  );
}
