import { useEffect, useRef, useState } from "react";
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { errorDetail } from "../lib/barrier";
import { cellText } from "../lib/argusLedger";
import { SETTING_ROWS, projectApi, projectHref, projectKeys, projectResultsQuery, settingText, type DryCell, type DryRow, type DryRun, type DryRunVariantBody, type Project } from "../lib/argusProjects";
import { useMe } from "../lib/reviewer";
import type { ArgusProfileOverrides } from "../types";
import { SettingControl } from "./ArgusProjectSettings";

const MIN = 3;
const MAX = 5;
const NO_CHANGE = {} as ArgusProfileOverrides;

const routeText = (route: string | null) => (route ? route.replace(/_/g, " ") : "no value");

/** One variant's cell of a dry-run row: the value, where it would route, the checks it fails, and the reference when there is one. */
function DryValue({ cell, matches }: { cell: DryCell; matches: boolean | null }) {
  if (cell.value === null && cell.route === null) return <span className="aprj-none">–</span>;
  return (
    <>
      <span className="mono">{cellText(cell.value)}</span>
      <small className="aprj-route" data-route={cell.route ?? undefined}>{routeText(cell.route)}</small>
      {cell.failed_checks.length > 0 && <small className="aprj-route">fails {cell.failed_checks.join(", ")}</small>}
      {matches !== null && <small className="aprj-route">{matches ? "matches the reference" : "misses the reference"}</small>}
    </>
  );
}

function DryRunRows({ rows, onlyDiffs }: { rows: DryRow[]; onlyDiffs: boolean }) {
  const shown = onlyDiffs ? rows.filter((r) => r.differs) : rows;
  return (
    <div className="wb-scroll aprj-dry" role="region" aria-label="Dry run result" tabIndex={0}>
      <table className="plain-table">
        <thead>
          <tr><th scope="col">Company</th><th scope="col" className="aprj-field-col">Field</th><th scope="col">Current</th><th scope="col">Candidate</th></tr>
        </thead>
        <tbody>
          {shown.map((r) => (
            <tr key={`${r.company_id}:${r.field_id}`} data-differs={r.differs ? "true" : undefined}>
              <th scope="row">
                {r.company}
                <small className="aprj-field-inline">{r.field}</small>
                {r.differs && <span className="aprj-deviates">differs</span>}
              </th>
              <td className="aprj-field-col">{r.field}</td>
              <td className="aprj-dry-cell"><DryValue cell={r.a} matches={r.reference ? r.reference.a_matches : null} /></td>
              <td className="aprj-dry-cell"><DryValue cell={r.b} matches={r.reference ? r.reference.b_matches : null} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      {shown.length === 0 && <p className="scr-empty">{onlyDiffs ? "The candidate changes nothing on these companies." : "The dry run found no values."}</p>}
    </div>
  );
}

/** Cost and counts of the two variants. */
function VariantFigures({ variants }: { variants: DryRun["variants"] }) {
  return (
    <div className="wb-scroll" role="region" aria-label="Cost and counts" tabIndex={0}>
      <table className="plain-table aprj-variants">
        <thead>
          <tr><th scope="col">Variant</th><th scope="col">Cost</th><th scope="col">Values</th><th scope="col">To review</th><th scope="col">Failed</th></tr>
        </thead>
        <tbody>
          {(["A", "B"] as const).map((n) => (
            <tr key={n}>
              <th scope="row">{n === "A" ? "Current" : "Candidate"}</th>
              <td className="mono">${variants[n].cost_usd.toFixed(2)}</td>
              <td className="mono">{variants[n].counts?.values ?? 0}</td>
              <td className="mono">{variants[n].counts?.review ?? 0}</td>
              <td className="mono">{variants[n].counts?.failed ?? 0}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** `#/argus/projects/<id>/workbench`: try a changed setup on 3 to 5 companies next to the current one, then adopt it. */
export function ArgusProjectWorkbench({ project }: { project: Project }) {
  const queryClient = useQueryClient();
  const id = project.project_id;
  const canEdit = (useMe()?.role ?? "viewer") !== "viewer";
  const profiles = useQuery({ queryKey: ["argus", "profiles"], queryFn: () => api.listArgusProfiles(), staleTime: 60_000 });
  const profile = profiles.data?.find((p) => p.default) ?? profiles.data?.[0];
  const fields = useQuery({ ...projectResultsQuery(id), enabled: !!project.schema_ref }).data?.fields ?? [];
  const names = useQueries({ queries: project.universe.map((c) => ({ queryKey: ["company", c], queryFn: () => api.getCompany(c), staleTime: Infinity })) });

  const [chosen, setChosen] = useState<string[]>([]);
  const [change, setChange] = useState<ArgusProfileOverrides>(NO_CHANGE);
  const [samplePct, setSamplePct] = useState("");
  const [always, setAlways] = useState<string[]>(project.review.always_review_fields);
  const [wid, setWid] = useState<string | null>(null);
  const [onlyDiffs, setOnlyDiffs] = useState(false);
  const [adopted, setAdopted] = useState(false);

  // The always-reviewed fields start from the project's and follow it when it changes (adopting).
  useEffect(() => { setAlways(project.review.always_review_fields); }, [project.review.always_review_fields]);

  const pct = samplePct.trim() === "" ? null : Number(samplePct);
  const pctBad = pct !== null && !(Number.isFinite(pct) && pct >= 0 && pct <= 100);
  const alwaysChanged = JSON.stringify([...always].sort()) !== JSON.stringify([...project.review.always_review_fields].sort());
  const reviewChanged = (pct !== null && pct !== project.review.sample_pct) || alwaysChanged;
  const settingsChanged = Object.values(change).some((v) => v != null);
  const variant: DryRunVariantBody = {
    settings: settingsChanged ? change : null,
    review: reviewChanged ? { sample_pct: pct ?? project.review.sample_pct, always_review_fields: always } : null,
    rules: null,
  };

  const start = useMutation({
    mutationFn: () => projectApi.startDryRun(id, chosen, variant),
    onSuccess: (r) => { setWid(r.workbench_id); setAdopted(false); },
  });
  const dry = useQuery({
    queryKey: projectKeys.dryRun(id, wid ?? ""),
    queryFn: () => projectApi.dryRun(id, wid!),
    enabled: !!wid,
    staleTime: 0,
    refetchInterval: (q) => (q.state.data && q.state.data.status !== "running" ? false : 3000),
  });
  const adopt = useMutation({
    mutationFn: () => projectApi.adopt(id, wid!),
    onSuccess: (next) => {
      queryClient.setQueryData(projectKeys.one(id), next);
      void queryClient.invalidateQueries({ queryKey: projectKeys.all });
      setChange(NO_CHANGE);
      setSamplePct("");
      setAdopted(true);
    },
  });

  const status = dry.data?.status ?? (wid ? "running" : null);
  const working = start.isPending || status === "running";
  const countOk = chosen.length >= MIN && chosen.length <= MAX;
  const resultRef = useRef<HTMLElement>(null);
  useEffect(() => { if (status === "done") resultRef.current?.scrollIntoView?.({ block: "start" }); }, [status]);
  const toggle = (c: string) => setChosen((cur) => (cur.includes(c) ? cur.filter((x) => x !== c) : [...cur, c]));

  return (
    <div className="aprj-body">
      {!project.schema_ref && <p className="scr-empty">This project has no schema yet. Copy one first.</p>}
      <section aria-labelledby="aprj-wb-companies">
        <h2 id="aprj-wb-companies" className="aprj-sub">Companies for the dry run</h2>
        {project.universe.length === 0 && <p className="muted">No companies yet. Choose them in <a href={projectHref(id, "settings")}>Settings</a>.</p>}
        <div className="wb-chips" role="group" aria-label="Companies for the dry run">
          {project.universe.map((c, i) => (
            <button key={c} type="button" className="wb-chip-button" aria-pressed={chosen.includes(c)} disabled={!canEdit || working}
              onClick={() => toggle(c)}>{names[i]?.data?.name ?? c}</button>
          ))}
        </div>
        <p className="muted" role="status">{countOk ? `${chosen.length} chosen.` : `Choose ${MIN} to ${MAX} companies.`}</p>
      </section>

      <section aria-labelledby="aprj-wb-candidate">
        <h2 id="aprj-wb-candidate" className="aprj-sub">Candidate</h2>
        <p className="muted">Leave a setting empty to keep the project's value.</p>
        {profile && (
          <div className="wb-scroll" role="region" aria-label="Candidate settings" tabIndex={0}>
            <table className="plain-table aprj-settings">
              <thead>
                <tr><th scope="col">Setting</th><th scope="col" className="aprj-dim aprj-current-col">Current</th><th scope="col">Candidate</th></tr>
              </thead>
              <tbody>
                {SETTING_ROWS.map((row) => {
                  const current = settingText(row, project.settings[row.key] ?? profile.settings[row.key]);
                  return (
                    <tr key={row.key}>
                      <th scope="row">{row.label}</th>
                      <td className="aprj-dim mono aprj-current-col">{current}</td>
                      <td>
                        <SettingControl row={row} value={change[row.key]} profile={profile.settings} disabled={!canEdit || working}
                          label={`${row.label} for the candidate`} blank={`Current: ${current}`}
                          onChange={(v) => setChange({ ...change, [row.key]: v })} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section aria-labelledby="aprj-wb-review">
        <h2 id="aprj-wb-review" className="aprj-sub">Review rules</h2>
        <label className="field-label aprj-search">
          Sample of automatically accepted values (percent)
          <input type="number" min={0} max={100} step={1} value={samplePct} disabled={!canEdit || working} aria-invalid={pctBad || undefined}
            placeholder={`Current: ${project.review.sample_pct}`} onChange={(e) => setSamplePct(e.target.value)} />
        </label>
        {pctBad && <p className="error-text" role="alert">The sample is a percent from 0 to 100.</p>}
        <p className="muted aprj-gap">Fields that are always reviewed</p>
        <div className="wb-chips" role="group" aria-label="Fields that are always reviewed">
          {fields.map((f) => (
            <button key={f.field_id} type="button" className="wb-chip-button" aria-pressed={always.includes(f.field_id)} disabled={!canEdit || working}
              onClick={() => setAlways(always.includes(f.field_id) ? always.filter((x) => x !== f.field_id) : [...always, f.field_id])}>{f.name}</button>
          ))}
        </div>
      </section>

      <div className="row-actions aprj-save">
        <button type="button" className="primary-button" disabled={!canEdit || !project.schema_ref || !countOk || pctBad || working} onClick={() => start.mutate()}>Run dry run</button>
        {!canEdit && <span className="muted">Only analysts can run a dry run.</span>}
        {start.isError && <span className="error-text" role="alert">{errorDetail(start.error)}</span>}
      </div>

      {status === "running" && <p className="muted" role="status">The dry run is working on {chosen.length} companies. The two runs usually take a few minutes.</p>}
      {dry.isError && <p className="error-text" role="alert">The dry run could not be read: {dry.error.message}.</p>}
      {status === "failed" && <p className="error-text" role="alert">The dry run failed: a run stopped or every company errored. Change the setup or the companies and run it again.</p>}

      {dry.data && status === "done" && (
        <section ref={resultRef} aria-labelledby="aprj-wb-result">
          <h2 id="aprj-wb-result" className="aprj-sub">Result</h2>
          <VariantFigures variants={dry.data.variants} />
          <label className="aprj-only"><input type="checkbox" checked={onlyDiffs} onChange={(e) => setOnlyDiffs(e.target.checked)} /> Only rows that differ</label>
          <DryRunRows rows={dry.data.rows} onlyDiffs={onlyDiffs} />
          <div className="row-actions aprj-save">
            <button type="button" className="primary-button" disabled={!canEdit || adopt.isPending || adopted} onClick={() => adopt.mutate()}>Adopt candidate</button>
            {adopted && <span className="muted" role="status">Adopted. The project now uses the candidate. <a href={projectHref(id, "settings")}>See Settings</a>.</span>}
            {adopt.isError && <span className="error-text" role="alert">{errorDetail(adopt.error)}</span>}
          </div>
        </section>
      )}
    </div>
  );
}
