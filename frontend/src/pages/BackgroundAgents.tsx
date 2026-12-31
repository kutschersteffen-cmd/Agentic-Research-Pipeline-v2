import { when } from "../lib/runs";
import { useEffect, useState, type ReactNode } from "react";
import { EmptyCard } from "../components/EmptyCard";
import { Fold } from "../components/workbench/Fold";
import { api } from "../api/client";
import { RunProgress } from "../components/RunProgress";
import { ConfidenceBadge, VerdictBadge, YesNoBadge } from "../components/ConfidenceBadge";
import type {
  CalibrationScheduleConfig,
  DriftFlag,
  RunManifest,
  Taxonomy,
  TaxonomyResearcherScheduleConfig,
  TaxonomyResearchFinding,
} from "../types";
import { StatusPill } from "../components/StatusPill";
import { Select } from "../components/ui/Select";
import { Switch } from "../components/ui/Switch";
import { Icon } from "../components/Icon";
import { LoadError } from "../components/LoadError";
import { apiMessage } from "../lib/apiError";

/** An interval below 1 hour would run the agent back to back; the API refuses it too. */
function intervalProblem(hours: number): string | null {
  return Number.isFinite(hours) && hours >= 1 ? null : "Interval must be at least 1 hour.";
}

/** "Past runs" reloads by itself every 3 s while one of them is still pending or running. */
function useRefreshWhileRunning(runs: RunManifest[], reload: () => void) {
  const unfinished = runs.some((r) => r.status === "pending" || r.status === "running");
  useEffect(() => {
    if (!unfinished) return;
    const t = setTimeout(reload, 3000);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runs, unfinished]);
}

const EVERY: { value: string; label: string }[] = [
  { value: "1", label: "Every hour" }, { value: "6", label: "Every 6 hours" }, { value: "12", label: "Every 12 hours" },
  { value: "24", label: "Every day" }, { value: "168", label: "Every week" },
];

/** The switch and the interval of one agent's schedule; a stored interval that is not in the list stands in it as it is. */
function ScheduleFields({ enabled, hours, error, onEnabled, onHours }: {
  enabled: boolean; hours: number; error: string | null; onEnabled: (on: boolean) => void; onHours: (hours: number) => void;
}) {
  const options = EVERY.some((o) => o.value === String(hours)) ? EVERY : [{ value: String(hours), label: `Every ${hours} hours` }, ...EVERY];
  return (
    <>
      <div className="ba-field"><span>Runs by itself</span><Switch on={enabled} label="Runs by itself" onChange={onEnabled} /></div>
      <div className="ba-field"><span>How often</span><Select name="How often" value={String(hours)} options={options} onChange={(v) => onHours(Number(v))} /></div>
      {error && <p className="error-text">{error}</p>}
    </>
  );
}

/** Two standing agents, one card each side by side: what it does, whether it runs by itself and how often, a scan on request. Below both, the scans so far. */
export function BackgroundAgents() {
  const [changed, setChanged] = useState(0); // a card started or read a scan: the list below reads again
  const again = () => setChanged((n) => n + 1);
  return (
    <div className="page scr-page scr-flat ba-page">
      <p className="help-text">Two agents that run by themselves. Both only suggest: what they find waits for a person to decide.</p>
      <div className="ba-cards">
        <section className="card ba-card" data-box="card" aria-label="Taxonomy Researcher"><TaxonomyResearcherPanel onScan={again} /></section>
        <section className="card ba-card" data-box="card" aria-label="Calibration Agent"><CalibrationPanel onScan={again} /></section>
      </div>
      <PastScans changed={changed} />
    </div>
  );
}

/** One list of the scans of both agents, newest first; it reads again by itself while one is still running. */
function PastScans({ changed }: { changed: number }) {
  const [rows, setRows] = useState<{ agent: string; run: RunManifest; found: string }[] | null>(null);
  const [unread, setUnread] = useState<Error | null>(null);
  const load = () => Promise.all([api.listRuns("taxonomy_research"), api.listRuns("calibration")]).then(([t, c]) => {
    const of = (agent: string, found: string, list: unknown) => (list as { runs: RunManifest[] }).runs.map((run) => ({ agent, run, found }));
    setRows([...of("Taxonomy Researcher", "proposals", t), ...of("Calibration Agent", "flags", c)].sort((a, b) => (b.run.created_at ?? "").localeCompare(a.run.created_at ?? "")));
    setUnread(null);
  }, setUnread);
  useEffect(() => { void load(); }, [changed]); // eslint-disable-line react-hooks/exhaustive-deps
  useRefreshWhileRunning((rows ?? []).map((r) => r.run), () => void load());
  return (
    <section className="ba-past" aria-label="Past scans">
      <h2>Past scans</h2>
      {unread && <LoadError what="The past scans" error={unread} onRetry={() => void load()} />}
      {rows && rows.length === 0 && <EmptyCard title="No scans yet" text="A scan appears here when an agent has run, by itself or on request." />}
      {rows && rows.length > 0 && (
        <div className="table-wrap">
          <table className="data-table phone-rows">
            <thead><tr><th>Agent</th><th>State</th><th>Looked at</th><th>Found</th><th>Started</th></tr></thead>
            <tbody>
              {rows.map(({ agent, run, found }) => (
                <tr key={run.run_id}>
                  <td data-name>{agent}</td>
                  <td data-label="State"><StatusPill status={run.status} /></td>
                  <td data-label="Looked at">{run.completed_count} of {run.company_count}</td>
                  <td data-label="Found">{run.review_count} {run.review_count === 1 ? found.replace(/s$/, "") : found}</td>
                  <td className="mono" data-label="Started">{when(run.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** The head of a card: the agent, whether it runs by itself, and one line of what it does. */
function CardHead({ name, on, children }: { name: string; on: boolean | null; children: ReactNode }) {
  return (
    <>
      <header className="ba-head"><h2>{name}</h2>{on !== null && <span className="chip" data-on={on || undefined}>{on ? "On" : "Off"}</span>}</header>
      <p className="ba-what">{children}</p>
    </>
  );
}

/** The foot of a card: a scan on request, and when the last one was. */
function CardFoot({ label, busy, onScan, last, read }: { label: string; busy: boolean; onScan: () => void; last: RunManifest | undefined; read: boolean }) {
  return (
    <div className="ba-foot">
      <button type="button" className="secondary" onClick={onScan} disabled={busy} aria-busy={busy}><Icon name="Start" />{label}</button>
      <span className="muted">{last ? `Last scan ${when(last.created_at)}` : read ? "No scan yet" : ""}</span>
    </div>
  );
}

function TaxonomyResearcherPanel({ onScan }: { onScan: () => void }) {
  const [schedule, setSchedule] = useState<TaxonomyResearcherScheduleConfig | null>(null);
  const [taxonomies, setTaxonomies] = useState<Taxonomy[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [scopeAll, setScopeAll] = useState(true);
  const [pastRuns, setPastRuns] = useState<RunManifest[]>([]);
  const [runsRead, setRunsRead] = useState(false); // an empty list means "no runs" only after it was read
  const [runId, setRunId] = useState<string | null>(null);
  const [results, setResults] = useState<TaxonomyResearchFinding[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [unread, setUnread] = useState<Error | null>(null); // why the schedule and the runs could not be read
  const [saved, setSaved] = useState(false);
  const [intervalError, setIntervalError] = useState<string | null>(null);

  const load = () => refresh().then(() => setUnread(null), setUnread);
  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function refresh() {
    const s = (await api.getTaxonomyResearcherSchedule()) as TaxonomyResearcherScheduleConfig;
    setSchedule(s);
    setScopeAll(s.taxonomy_ids == null);
    setSelectedIds(s.taxonomy_ids ?? []);
    const t = (await api.listTaxonomies()) as { taxonomies: Taxonomy[] };
    setTaxonomies(t.taxonomies);
    await loadPastRuns();
  }

  async function loadPastRuns() {
    const r = (await api.listRuns("taxonomy_research")) as { runs: RunManifest[] };
    setPastRuns(r.runs);
    setRunsRead(true);
  }

  async function saveSchedule() {
    if (!schedule) return;
    setSaved(false);
    setIntervalError(intervalProblem(schedule.interval_hours));
    if (intervalProblem(schedule.interval_hours)) return;
    setBusy(true);
    setError(null);
    try {
      const stored = (await api.updateTaxonomyResearcherSchedule({
        ...schedule,
        taxonomy_ids: scopeAll ? null : selectedIds,
      })) as TaxonomyResearcherScheduleConfig;
      setSchedule(stored);
      setSaved(true);
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function runNow() {
    setBusy(true);
    setError(null);
    setResults([]);
    try {
      const res = await api.startTaxonomyResearcherRun({ taxonomy_ids: scopeAll ? null : selectedIds });
      setRunId(res.run_id);
      await loadPastRuns();
      onScan();
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function refreshResults() {
    if (!runId) return;
    const res = (await api.getTaxonomyResearcherResults(runId)) as { results: TaxonomyResearchFinding[] };
    setResults(res.results);
    const r = (await api.listRuns("taxonomy_research")) as { runs: RunManifest[] };
    setPastRuns(r.runs);
    setRunsRead(true);
    onScan();
  }

  function toggleId(id: string) {
    setSaved(false);
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  const scope = (
    <Fold title="What it scans" summary={scopeAll ? "All ratified taxonomies" : `${selectedIds.length} chosen`}>
      <label className="checkbox-label">
        <input type="checkbox" checked={scopeAll} onChange={(e) => { setScopeAll(e.target.checked); setSaved(false); }} />
        Scan all ratified taxonomies
      </label>
      {!scopeAll && (
        <div className="inline-fields">
          {taxonomies.filter((t) => t.status === "ratified").map((t) => (
            <label className="checkbox-label" key={t.taxonomy_id}>
              <input type="checkbox" checked={selectedIds.includes(t.taxonomy_id)} onChange={() => toggleId(t.taxonomy_id)} />
              {t.name}
            </label>
          ))}
          {taxonomies.filter((t) => t.status === "ratified").length === 0 && <p className="muted">No ratified taxonomies yet.</p>}
        </div>
      )}
    </Fold>
  );
  return (
    <div>
      <CardHead name="Taxonomy Researcher" on={schedule ? schedule.enabled : null}>
        Looks for new activities in each approved taxonomy and suggests a draft. It never approves one: check the suggestions in <a className="in-text" href="#/rdLab">Themes &amp; Radar</a>.
      </CardHead>
      {unread && <LoadError what="The schedule and the past scans" error={unread} onRetry={load} />}
      {error && <p className="error-text" role="alert">{error}</p>}

      {schedule && (
        <div className="ba-part">
          <ScheduleFields
            enabled={schedule.enabled} hours={schedule.interval_hours} error={intervalError}
            onEnabled={(enabled) => { setSchedule({ ...schedule, enabled }); setSaved(false); }}
            onHours={(interval_hours) => { setSchedule({ ...schedule, interval_hours }); setSaved(false); setIntervalError(null); }}
          />
          {scope}
          <div className="ba-save">
            <button className="secondary" onClick={saveSchedule} disabled={busy} aria-busy={busy}><Icon name="Save" />Save schedule</button>
            {saved && <span className="status-text" role="status">Saved.</span>}
          </div>
        </div>
      )}

      <div className="ba-part">
        <CardFoot label="Scan now" busy={busy} onScan={runNow} last={pastRuns[0]} read={runsRead && !unread} />
        {runId && (
          <>
            <RunProgress runId={runId} runType="taxonomy_research" quiet />
            <div className="toolbar">
              <button className="secondary" onClick={refreshResults}><Icon name="Refresh" />Refresh results</button>
            </div>
          </>
        )}
        {results.length > 0 && (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Taxonomy</th>
                  <th>Proposed</th>
                  <th>New version</th>
                  <th>Added activities</th>
                  <th>Reason</th>
                </tr>
              </thead>
              <tbody>
                {results.map((f, i) => (
                  <tr key={`${f.taxonomy_id}-${i}`}>
                    <td>{f.taxonomy_name}</td>
                    <td><YesNoBadge verdict={f.proposed ? "YES" : "NO"} /></td>
                    <td>{f.new_version ?? "--"}</td>
                    <td>{f.added_activity_names.join(", ") || "--"}</td>
                    <td>{f.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

function CalibrationPanel({ onScan }: { onScan: () => void }) {
  const [schedule, setSchedule] = useState<CalibrationScheduleConfig | null>(null);
  const [pastRuns, setPastRuns] = useState<RunManifest[]>([]);
  const [runsRead, setRunsRead] = useState(false); // an empty list means "no runs" only after it was read
  const [runId, setRunId] = useState<string | null>(null);
  const [results, setResults] = useState<DriftFlag[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [unread, setUnread] = useState<Error | null>(null); // why the schedule and the runs could not be read
  const [saved, setSaved] = useState(false);
  const [intervalError, setIntervalError] = useState<string | null>(null);

  const load = () => refresh().then(() => setUnread(null), setUnread);
  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function refresh() {
    const s = (await api.getCalibrationSchedule()) as CalibrationScheduleConfig;
    setSchedule(s);
    await loadPastRuns();
  }

  async function loadPastRuns() {
    const r = (await api.listRuns("calibration")) as { runs: RunManifest[] };
    setPastRuns(r.runs);
    setRunsRead(true);
  }

  async function saveSchedule() {
    if (!schedule) return;
    setSaved(false);
    setIntervalError(intervalProblem(schedule.interval_hours));
    if (intervalProblem(schedule.interval_hours)) return;
    setBusy(true);
    setError(null);
    try {
      const stored = (await api.updateCalibrationSchedule(schedule)) as CalibrationScheduleConfig;
      setSchedule(stored);
      setSaved(true);
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function runNow() {
    setBusy(true);
    setError(null);
    setResults([]);
    try {
      const res = await api.startCalibrationRun();
      setRunId(res.run_id);
      await loadPastRuns();
      onScan();
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function refreshResults() {
    if (!runId) return;
    const res = (await api.getCalibrationResults(runId)) as { results: DriftFlag[] };
    setResults(res.results);
    const r = (await api.listRuns("calibration")) as { runs: RunManifest[] };
    setPastRuns(r.runs);
    setRunsRead(true);
    onScan();
  }

  return (
    <div>
      <CardHead name="Calibration Agent" on={schedule ? schedule.enabled : null}>
        Marks an earlier theme verdict as possibly out of date when a newer document of that company exists. It never changes a verdict: a person decides.
      </CardHead>
      {unread && <LoadError what="The schedule and the past scans" error={unread} onRetry={load} />}
      {error && <p className="error-text" role="alert">{error}</p>}

      {schedule && (
        <div className="ba-part">
          <ScheduleFields
            enabled={schedule.enabled} hours={schedule.interval_hours} error={intervalError}
            onEnabled={(enabled) => { setSchedule({ ...schedule, enabled }); setSaved(false); }}
            onHours={(interval_hours) => { setSchedule({ ...schedule, interval_hours }); setSaved(false); setIntervalError(null); }}
          />
          <div className="ba-save">
            <button className="secondary" onClick={saveSchedule} disabled={busy} aria-busy={busy}><Icon name="Save" />Save schedule</button>
            {saved && <span className="status-text" role="status">Saved.</span>}
          </div>
        </div>
      )}

      <div className="ba-part">
        <CardFoot label="Check now" busy={busy} onScan={runNow} last={pastRuns[0]} read={runsRead && !unread} />
        {runId && (
          <>
            <RunProgress runId={runId} runType="calibration" quiet />
            <div className="toolbar">
              <button className="secondary" onClick={refreshResults}><Icon name="Refresh" />Refresh results</button>
            </div>
          </>
        )}
        {results.length > 0 && (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Source run</th>
                  <th>Company</th>
                  <th>Activity</th>
                  <th>Old verdict</th>
                  <th>Old confidence</th>
                  <th>Old generated at</th>
                  <th>Newest document at</th>
                  <th>Reason</th>
                </tr>
              </thead>
              <tbody>
                {results.map((f, i) => (
                  <tr key={`${f.company_id}-${f.activity_id}-${i}`}>
                    <td>{f.source_run_id}</td>
                    <td>{f.company_name ? <>{f.company_name} <span className="mono muted">{f.company_id}</span></> : f.company_id}</td>
                    <td>{f.activity_name ? <>{f.activity_name} <span className="mono muted">{f.activity_id}</span></> : f.activity_id}</td>
                    <td><VerdictBadge verdict={f.old_verdict} /></td>
                    <td><ConfidenceBadge value={f.old_confidence} /></td>
                    <td>{when(f.old_generated_at)}</td>
                    <td>{when(f.newest_document_at)}</td>
                    <td>{f.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
