import { useEffect, useRef, useState } from "react";
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { RulesList } from "../components/RulesList";
import { errorDetail } from "../lib/barrier";
import { cellText } from "../lib/argusLedger";
import { effectiveSettings } from "../lib/argusProfiles";
import { useAppSettings } from "../lib/appSettings";
import { CHECK_KEYS, SETTING_ROWS, latestCalibrationQuery, projectApi, projectHref, projectKeys, projectResultsQuery, rulesChange, settingText, type DryCell, type DryRow, type DryRun, type DryRunStart, type DryRunVariantBody, type ProposalChange } from "../lib/argusProjects";
import { useMe } from "../lib/reviewer";
import type { ArgusProfileOverrides, DataPointSchema, Project, Proposal } from "../types";
import { FieldsTable } from "./ArgusProjectRules";
import { SettingControl } from "./ArgusProjectSettings";

const MIN = 3;
const MAX = 5;
const NO_CHANGE: Partial<ArgusProfileOverrides> = {};

/** The form and the dry run it started, kept for the tab: leaving the page and coming back must not lose a running comparison. */
interface Saved { wid: string | null; chosen: string[]; change: Partial<ArgusProfileOverrides>; samplePct: string; always: string[]; draft: DataPointSchema | null; proposal?: string | null }
const storeKey = (id: string) => `arp.workbench.${id}`;
function readSaved(id: string): Saved | null {
  try {
    const raw = sessionStorage.getItem(storeKey(id));
    return raw ? (JSON.parse(raw) as Saved) : null;
  } catch {
    return null; // storage blocked or not JSON: the form starts empty
  }
}
function writeSaved(id: string, saved: Saved | null) {
  try {
    if (saved) sessionStorage.setItem(storeKey(id), JSON.stringify(saved));
    else sessionStorage.removeItem(storeKey(id));
  } catch {
    /* storage blocked: the comparison lasts until the page is left */
  }
}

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

/** What a proposal would change, one line per changed key or review rule. */
function changeLines(p: Proposal, nameOf: (fieldId: string) => string): string[] {
  const change = p.change as ProposalChange;
  const rules = Object.entries(change.rules?.fields ?? {}).flatMap(([fid, c]) =>
    Object.entries(c.check_config ?? {}).map(([key, v]) => `${nameOf(fid)}: ${CHECK_KEYS.find((k) => k.key === key)?.label ?? key} ${v === null ? "empty" : String(v)}`));
  const review = change.review;
  return review ? [...rules, `Sample of automatically accepted values ${review.sample_pct} %`, `Always reviewed: ${review.always_review_fields.map(nameOf).join(", ") || "no field"}`] : rules;
}

/** The candidate of a dry run that starts from a proposal of the calibration analysis, in place of the candidate's own controls. */
function ProposalCandidate({ proposal, nameOf, projectId }: { proposal: Proposal; nameOf: (fieldId: string) => string; projectId: string }) {
  return (
    <section aria-labelledby="aprj-wb-candidate">
      <h2 id="aprj-wb-candidate" className="aprj-sub">Candidate</h2>
      <p>From the analysis: <strong>{nameOf(proposal.field_id)}: {proposal.sentence}</strong></p>
      <ul className="aprj-prop-change">
        {proposal.evidence.map((line, n) => <li key={n} className="muted">{line}</li>)}
        {changeLines(proposal, nameOf).map((line) => <li key={line}>{line}</li>)}
      </ul>
      <a className="aprj-prop-own" href={projectHref(projectId, "workbench")}>Use my own changes instead</a>
    </section>
  );
}

/** `#/argus/projects/<id>/workbench`: try a changed setup on 3 to 5 companies next to the current one, then adopt it. `?proposal=<id>` starts from a proposal of the calibration analysis. */
export function ArgusProjectWorkbench({ project, search = "" }: { project: Project; search?: string }) {
  const queryClient = useQueryClient();
  const id = project.project_id;
  const canEdit = (useMe()?.role ?? "viewer") !== "viewer";
  const profiles = useQuery({ queryKey: ["argus", "profiles"], queryFn: () => api.listArgusProfiles(), staleTime: 60_000 });
  const profile = profiles.data?.find((p) => p.default) ?? profiles.data?.[0];
  const appSettings = useAppSettings(profile && effectiveSettings(profile.settings, project.settings));
  const fields = useQuery({ ...projectResultsQuery(id), enabled: !!project.schema_ref }).data?.fields ?? [];
  const proposalId = new URLSearchParams(search).get("proposal");
  const calibration = useQuery({ ...latestCalibrationQuery(id), enabled: !!proposalId });
  const proposal = calibration.data?.proposals.find((p) => p.proposal_id === proposalId) ?? null;
  const nameOf = (fieldId: string) => fields.find((f) => f.field_id === fieldId)?.name ?? fieldId;
  const names = useQueries({ queries: project.universe.map((c) => ({ queryKey: ["company", c], queryFn: () => api.getCompany(c), staleTime: Infinity })) });

  const [saved] = useState(() => readSaved(id));
  const [chosen, setChosen] = useState<string[]>(saved?.chosen ?? []);
  const [change, setChange] = useState<Partial<ArgusProfileOverrides>>(saved?.change ?? NO_CHANGE);
  const [samplePct, setSamplePct] = useState(saved?.samplePct ?? "");
  const [always, setAlways] = useState<string[]>(saved?.always ?? project.review.always_review_fields);
  // The candidate's copy of the project's own schema: edited like on the Rules page, sent as the changes against the stored one.
  const ref = project.schema_ref;
  const stored = useQuery({
    queryKey: ["argus", "projects", id, "schema", ref?.schema_id, ref?.version],
    queryFn: () => api.getSchema(ref!.schema_id, ref!.version),
    enabled: !!ref,
    staleTime: Infinity,
  }).data;
  const [draft, setDraft] = useState<DataPointSchema | null>(saved?.draft ?? null);
  // A draft of an older version (rules saved or adopted since) starts over from the stored one, so it never reverts them.
  const current = !!stored && !!draft && draft.version === stored.version;
  useEffect(() => { if (stored && !current) setDraft(stored); }, [stored, current]);
  const rules = current ? rulesChange(stored, draft) : {};
  const rulesChanged = Object.keys(rules).length > 0;
  const [wid, setWid] = useState<string | null>(saved?.wid ?? null);
  const [started, setStarted] = useState<string | null>(saved?.wid ? JSON.stringify({ ...saved, proposal: saved.proposal ?? null }) : null);
  const [onlyDiffs, setOnlyDiffs] = useState(false);
  const [adopted, setAdopted] = useState(false);

  // The always-reviewed fields start from the project's and follow it when it changes (adopting).
  useEffect(() => { if (!saved) setAlways(project.review.always_review_fields); }, [saved, project.review.always_review_fields]);

  const pct = samplePct.trim() === "" ? null : Number(samplePct);
  const pctBad = pct !== null && !(Number.isFinite(pct) && pct >= 0 && pct <= 100);
  const alwaysChanged = JSON.stringify([...always].sort()) !== JSON.stringify([...project.review.always_review_fields].sort());
  const reviewChanged = (pct !== null && pct !== project.review.sample_pct) || alwaysChanged;
  const settingsChanged = Object.values(change).some((v) => v != null);
  const variant: DryRunVariantBody = {
    settings: settingsChanged ? change : null,
    review: reviewChanged ? { sample_pct: pct ?? project.review.sample_pct, always_review_fields: always, require_ready: project.review.require_ready ?? false } : null, // the server keeps the stored switch
    // The cast: the generated body types `check_config` loosely and requires every key of a series rule; the server validates it as it does for the Rules page.
    rules: rulesChanged ? ({ fields: rules } as NonNullable<DryRunVariantBody>["rules"]) : null,
  };

  const start = useMutation({
    mutationFn: () => projectApi.startDryRun(id, chosen, (proposal ? { from_proposal: proposal.proposal_id } : variant) satisfies DryRunStart),
    onSuccess: (r) => {
      const snapshot: Saved = { wid: r.workbench_id, chosen, change, samplePct, always, draft, proposal: proposalId };
      writeSaved(id, snapshot);
      setStarted(JSON.stringify(snapshot));
      setWid(r.workbench_id);
      setAdopted(false);
    },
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
      writeSaved(id, null);
      setChange(NO_CHANGE);
      setSamplePct("");
      setDraft(null); // the adopted rules are the project's now: the next candidate starts from them
      setAdopted(true);
    },
  });

  // Adopt takes the candidate the dry run was started with; a form changed since then is a different candidate.
  const stale = started !== null && started !== JSON.stringify({ wid, chosen, change, samplePct, always, draft, proposal: proposalId });
  const status = dry.data?.status ?? (wid ? "running" : null);
  const working = start.isPending || status === "running";
  const countOk = chosen.length >= MIN && chosen.length <= MAX;
  const resultRef = useRef<HTMLElement>(null);
  useEffect(() => { if (status === "done") resultRef.current?.scrollIntoView?.({ block: "start" }); }, [status]);
  const toggle = (c: string) => setChosen((cur) => (cur.includes(c) ? cur.filter((x) => x !== c) : [...cur, c]));

  return (
    <div className="aprj-body">
      {!project.schema_ref && <p className="scr-empty"><a href={projectHref(project.project_id, "rules")}>This project has no schema yet. Copy one first.</a></p>}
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

      {proposalId && calibration.isError && <p className="error-text" role="alert">The proposal could not be loaded: {calibration.error.message}.</p>}
      {proposalId && calibration.isSuccess && !proposal && <p className="error-text" role="alert">This proposal is not in the latest analysis. <a href={projectHref(id, "calibration")}>Open the analysis</a> or <a href={projectHref(id, "workbench")}>use your own changes</a>.</p>}
      {proposalId && calibration.isPending && <p className="muted loading" role="status">Loading the proposal…</p>}
      {proposalId ? (proposal && <ProposalCandidate proposal={proposal} nameOf={nameOf} projectId={id} />) : (
        <>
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
                    const current = settingText(row, project.settings[row.key] ?? profile.settings[row.key], appSettings);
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

        {draft && (
          <section aria-labelledby="aprj-wb-rules">
            <h2 id="aprj-wb-rules" className="aprj-sub">Field rules</h2>
            <p className="muted">Change checks, thresholds or rules for the candidate only. The project keeps its own until you adopt.</p>
            {rulesChanged && <p role="status">Candidate changes rules for {Object.keys(rules).length} {Object.keys(rules).length === 1 ? "field" : "fields"}: {Object.keys(rules).map((fid) => draft.fields.find((f) => f.field_id === fid)?.name ?? fid).join(", ")}.</p>}
            <FieldsTable schema={draft} disabled={!canEdit || working}
              onField={(fid, next) => setDraft({ ...draft, fields: draft.fields.map((f) => (f.field_id === fid ? next(f) : f)) })} />
            <RulesList schema={draft} disabled={!canEdit || working} onChange={setDraft} />
          </section>
        )}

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
        </>
      )}

      <div className="row-actions aprj-save">
        <button type="button" className="primary-button" disabled={!canEdit || !project.schema_ref || !countOk || pctBad || working || (!!proposalId && !proposal)} aria-busy={working} onClick={() => start.mutate()}>Run dry run</button>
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
            <button type="button" className="primary-button" disabled={!canEdit || adopt.isPending || adopted || stale} aria-busy={adopt.isPending} onClick={() => adopt.mutate()}>Adopt candidate</button>
            {stale && !adopted && <span className="muted" role="status">The candidate changed since this dry run. Run it again to adopt it.</span>}
            {adopted && <span className="muted" role="status">Adopted. The project now uses the candidate. <a href={projectHref(id, "settings")}>See Settings</a>.</span>}
            {adopt.isError && <span className="error-text" role="alert">{errorDetail(adopt.error)}</span>}
          </div>
        </section>
      )}
    </div>
  );
}
