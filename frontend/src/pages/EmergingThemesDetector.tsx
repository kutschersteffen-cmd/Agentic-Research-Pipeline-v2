import "../components/radar.css";
import "../styles/rdLabOverview.css";
import { useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import { RdLabHead } from "../components/RdLabHead";
import { RadarChart } from "../components/RadarChart";
import { RunProgress } from "../components/RunProgress";
import { ThemePanel } from "../components/ThemePanel";
import { UniversePicker } from "../components/UniversePicker";
import { activatable } from "../lib/activatable";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { Sparkline } from "../components/workbench/Sparkline";
import { countBy, filterThemes, FLAGS, flagLabel, flagLine, historyText, one, sourceMixText, statusGroup, statusLabel, STATUSES, type StatusGroup } from "../lib/radar";
import { intervalError, SCHEDULE_SAVED } from "../lib/emergingThemes";
import { useRadar } from "../lib/useRadar";
import type { EmergingThemesScheduleConfig, RadarFlag, RadarTheme } from "../types";
import { Fold } from "../components/workbench/Fold";
import { Icon } from "../components/Icon";
import { LoadError } from "../components/LoadError";
import { apiMessage } from "../lib/apiError";

interface Props {
  /** `#/emergingThemes/<radar_id>` opens with that theme selected. */
  radarId?: string | null;
}

function toggled<T>(set: Set<T>, value: T): Set<T> {
  const next = new Set(set);
  if (!next.delete(value)) next.add(value);
  return next;
}

/** `#/emergingThemes`, the Theme Radar (spec theme-radar-screen): every theme of the last six scans with its flag. */
export function EmergingThemesDetector({ radarId = null }: Props = {}) {
  const [universePath, setUniversePath] = useState<string | null>(null);
  const [companyCount, setCompanyCount] = useState(0);
  const [runId, setRunId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [scheduleError, setScheduleError] = useState<Error | null>(null);
  const [schedule, setSchedule] = useState<EmergingThemesScheduleConfig | null>(null);
  const [scanOpen, setScanOpen] = useState(false);
  const [find, setFind] = useState("");
  const [sort, setSort] = useState<"jump" | "mentions">("jump");
  const [scheduleStatus, setScheduleStatus] = useState<{ ok: boolean; text: string } | null>(null);

  const radar = useRadar();
  const refetch = radar.refetch;
  const showPanel = useContext(PanelShowContext);
  const [selectedId, setSelected] = useState<string | null>(radarId);
  const setSelectedId = (id: string | null) => { setSelected(id); if (id) showPanel(); };
  const [flags, setFlags] = useState<Set<RadarFlag>>(new Set());
  const [statuses, setStatuses] = useState<Set<StatusGroup>>(new Set());
  const themes = radar.data?.themes ?? [];
  const words = find.toLowerCase().split(/\s+/).filter(Boolean);
  const mentions = (t: RadarTheme) => t.history[t.history.length - 1]?.mention_count ?? 0;
  const shown = filterThemes(themes, flags, statuses)
    .filter((t) => words.every((w) => t.label.toLowerCase().includes(w)))
    .sort((a, b) => (sort === "jump" ? b.burst - a.burst : mentions(b) - mentions(a)));
  const other = themes.some((t) => (t.source_mix.research ?? 0) + (t.source_mix.jobs ?? 0) > 0); // a column only once a scan has counted these
  const flagCounts = countBy(themes, (t) => t.flag);
  const statusCounts = countBy(themes, (t) => statusGroup(t.status));
  const selected = themes.find((t) => t.radar_id === selectedId) ?? null;

  // The selected theme's details are the panel's Theme tab (spec research-workbench, slice 6).
  const panel = useMemo<PanelSelection | null>(() => selected && {
    title: selected.label,
    detail: flagLine(selected),
    tabs: {},
    clearOnEscape: () => setSelected(null),
    panes: [{ id: "theme", label: "Theme", content: <ThemePanel key={selected.radar_id} theme={selected} onDecided={() => void refetch()} /> }],
  }, [selected, refetch]);
  useContextSelection(panel);

  // `#/emergingThemes/<radar_id>` selects that theme, also when the address changes while the page stays open.
  useEffect(() => setSelected(radarId), [radarId]);

  const loadSchedule = useCallback(() => api.getEmergingThemesSchedule().then(setSchedule, setScheduleError), []);
  useEffect(() => void loadSchedule(), [loadSchedule]);

  async function runNow() {
    if (!universePath) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.startEmergingThemesRun({ universe_path: universePath });
      setRunId(res.run_id);
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function saveSchedule() {
    if (!schedule) return;
    const invalid = intervalError(schedule.interval_hours);
    if (invalid) return setScheduleStatus({ ok: false, text: invalid });
    setBusy(true);
    setScheduleStatus(null);
    try {
      const saved = await api.updateEmergingThemesSchedule(schedule);
      setSchedule(saved);
      setScheduleStatus({ ok: true, text: SCHEDULE_SAVED });
    } catch (err) {
      setScheduleStatus({ ok: false, text: apiMessage(err) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page scr-page">
      <RdLabHead title="Theme Radar" purpose="Topics that news, regulators and filings suddenly write about more often. A theme keeps one id from scan to scan; its trend compares its share of mentions with its own last four scans."
        actions={<><a className="button-link secondary" href="#/drivers"><Icon name="Policy" />Drivers</a><button type="button" className="secondary" onClick={() => { setScanOpen(true); setTimeout(() => document.getElementById("radar-scan")?.scrollIntoView?.({ block: "start" }), 0); }}><Icon name="Refresh" />Scan now</button></>} />

      <div className="radar-layout" aria-busy={radar.isPending}>
        <section className="radar-card">
          <div className="radar-head">
            <h2>How often, and how sudden</h2>
            <button className="secondary" onClick={() => radar.refetch()} disabled={radar.isFetching} aria-busy={radar.isFetching}><Icon name="Refresh" />Refresh</button>
          </div>
          {radar.isError ? (
            <LoadError what="The radar" error={radar.error} />
          ) : radar.isPending ? (
            <p className="muted loading" role="status">Loading the radar…</p>
          ) : themes.length === 0 ? (
            <p className="muted">No themes yet. Run a scan below, or turn on the automatic schedule.</p>
          ) : (
            <>
              {shown.length > 0 && <RadarChart themes={shown} selectedId={selectedId} onSelect={setSelectedId} />}
              <div className="radar-bar">
                <input type="search" aria-label="Search theme" placeholder="Search theme" value={find} onChange={(e) => setFind(e.target.value)} />
                <div className="chips" role="group" aria-label="Trend">
                  {FLAGS.filter((f) => flagCounts[f.id] || flags.has(f.id)).map((f) => (
                    <button key={f.id} data-flag={f.id} aria-pressed={flags.has(f.id)} onClick={() => setFlags(toggled(flags, f.id))}>
                      {f.label} <span className="radar-count">{flagCounts[f.id]}</span>
                    </button>
                  ))}
                </div>
                <div className="chips" role="group" aria-label="Status">
                  {STATUSES.filter((s) => statusCounts[s.id] || statuses.has(s.id)).map((s) => (
                    <button key={s.id} data-status={s.id} aria-pressed={statuses.has(s.id)} onClick={() => setStatuses(toggled(statuses, s.id))}>
                      {s.label} <span className="radar-count">{statusCounts[s.id]}</span>
                    </button>
                  ))}
                </div>
                <span className="radar-sort"><span className="muted">Sort by</span>
                  <span className="seg" role="group" aria-label="Sort by">
                    <button type="button" aria-pressed={sort === "jump"} onClick={() => setSort("jump")}>Jump</button>
                    <button type="button" aria-pressed={sort === "mentions"} onClick={() => setSort("mentions")}>Mentions</button>
                  </span>
                </span>
              </div>
              {shown.length === 0 ? (
                <p className="muted">No theme matches these filters.</p>
              ) : (
                <div className="radar-table-wrap">
                  <table className="data-table radar-table phone-rows" aria-label="Themes on the radar">
                    <thead>
                      <tr><th>Theme</th><th>Trend</th><th className="r">Jump</th><th className="r">News</th><th className="r">Regulators</th><th className="r">Filings</th>{other && <th className="r">Other</th>}<th>Status</th><th className="r">Companies</th><th>Last 6 scans</th></tr>
                    </thead>
                    <tbody>
                      {shown.map((t) => (
                        <tr key={t.radar_id} data-radar-id={t.radar_id} data-selected={t.radar_id === selectedId || undefined} className="clickable-row" {...activatable(() => setSelectedId(t.radar_id))}>
                          <td data-name>{t.label}</td>
                          <td data-label="Trend"><span className="radar-flag" data-tone={t.flag}>{flagLabel(t.flag)}</span></td>
                          <td data-label="Jump" className="mono r">{one(t.burst)}</td>
                          <td data-label="News" className="mono r">{t.source_mix.news || "—"}</td>
                          <td data-label="Regulators" className="mono r">{t.source_mix.regulators || "—"}</td>
                          <td data-label="Filings" className="mono r">{t.source_mix.filings || "—"}</td>
                          {other && <td data-label="Other" className="r">{sourceMixText({ research: t.source_mix.research ?? 0, jobs: t.source_mix.jobs ?? 0 }) || "—"}</td>}
                          <td data-label="Status" className={statusGroup(t.status) === "review" ? "radar-review" : "muted"}>{statusLabel(t.status)}</td>
                          <td data-label="Companies" className="mono r">{t.company_count}</td>
                          <td data-wide className="mono radar-history"><Sparkline counts={t.history.map((h) => h.mention_count)} /><span className="visually-hidden">{historyText(t)}</span></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </section>
      </div>

      <Fold id="radar-scan" title="Run a scan now" summary="Read the news, regulators and filings for your companies" open={scanOpen} onToggle={setScanOpen}>
        <UniversePicker
          onResolved={(path, count) => {
            setUniversePath(path);
            setCompanyCount(count);
          }}
        />
        <button onClick={runNow} disabled={busy || !universePath} aria-busy={busy}>
          Scan for emerging themes across {companyCount ? `${companyCount} companies` : "your companies (upload them first)"}
        </button>
        {error && <p className="error-text" role="alert">{error}</p>}
        {runId && <RunProgress runId={runId} runType="emerging_themes" onFinish={() => radar.refetch()} />}
      </Fold>

      {scheduleError && !schedule && (
        <Fold title="Automatic schedule" open><LoadError what="The schedule" error={scheduleError} onRetry={loadSchedule} /></Fold>
      )}
      {schedule && (
        <Fold title="Automatic schedule" summary={schedule.enabled ? `Every ${schedule.interval_hours} hours` : "Off"}>
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={schedule.enabled}
              onChange={(e) => setSchedule({ ...schedule, enabled: e.target.checked })}
            />
            Enabled
          </label>
          <label className="field-label">
            Interval (hours)
            <input
              type="number"
              min={1}
              aria-invalid={scheduleStatus?.ok === false || undefined}
              aria-describedby={scheduleStatus ? "et-schedule-status" : undefined}
              value={schedule.interval_hours}
              onChange={(e) => setSchedule({ ...schedule, interval_hours: Number(e.target.value) })}
            />
          </label>
          <label className="field-label">
            Universe path (server-side, from an upload above)
            <input
              value={schedule.universe_path ?? ""}
              onChange={(e) => setSchedule({ ...schedule, universe_path: e.target.value })}
              placeholder={universePath ?? "runs/_universes/your_file.csv"}
            />
          </label>
          <button onClick={saveSchedule} disabled={busy} aria-busy={busy}><Icon name="Save" />
            Save schedule
          </button>
          {scheduleStatus && (
            <p id="et-schedule-status" className={scheduleStatus.ok ? "status-text" : "error-text"} role={scheduleStatus.ok ? "status" : "alert"}>
              {scheduleStatus.text}
            </p>
          )}
          {schedule.last_run_id && <p className="muted">Last scheduled run: {schedule.last_run_id}</p>}
        </Fold>
      )}
    </div>
  );
}
