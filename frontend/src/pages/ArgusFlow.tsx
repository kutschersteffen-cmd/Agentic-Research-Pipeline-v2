import { useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import { CompanyFields, CompanyPicker, type OneCompany } from "../components/CompanyPicker";
import { AskArpCard } from "../components/argus/AskArpCard";
import { ScreenHead } from "../components/argus/ScreenHead";
import { FlowSetup } from "../components/argus/FlowSetup";
import { canStart, checkHref, companiesLocked, continueFilesLabel, documentsText, draftHint, extractedBeforeText, flowHref, identifierList, identityPolls, identityStatus, lastRunText, matchedText, setupTarget, typedCompany } from "../lib/argusFlow";
import { companiesSummary } from "../lib/argusStart";
import { cloneStudyIntoFlow, savedStudyLabel } from "../lib/argusStudyDraft";
import { errorDetail } from "../lib/barrier";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { useOpenPanel } from "../lib/useOpenPanel";
import { useStableCallback } from "../lib/useStableCallback";
import { useMe } from "../lib/reviewer";
import { neighbour, useRowFocus } from "../lib/rowFocus";
import { ArgusDocuments } from "./ArgusDocuments";
import { ArgusSource } from "./ArgusSource";
import "../styles/argusSetup.css";
import { ArgusSchema } from "./ArgusSchema";
import type { ArgusDraft, ArgusFlow as Flow, DataPointSchema, RunManifest } from "../types";

/** Step 1: one row's Name, Ticker, ISIN, LEI and CIK, open for a correction. Saving registers the row again. */
function EditCompanyRow({ company, busy, onSave, onCancel }: {
  company: Flow["companies"][number];
  busy: boolean;
  onSave: (company: OneCompany) => void;
  onCancel: () => void;
}) {
  const [form, setForm] = useState({ name: company.name, ticker: company.ticker ?? "", isin: company.isin ?? "", lei: company.lei ?? "", cik: company.cik ?? "" });
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => ref.current?.querySelector("input")?.focus(), []); // Edit was just removed from under the keyboard's focus
  return (
    <tr>
      <td colSpan={8}>
        <form
          ref={ref}
          className="argus-one"
          aria-label={`Edit ${company.name}`}
          onSubmit={(e) => {
            e.preventDefault();
            if (!busy) onSave(typedCompany(form));
          }}
        >
          <fieldset>
            <legend>Edit {company.name}</legend>
            <CompanyFields value={form} onChange={setForm} />
            {/* aria-disabled, not disabled: a disabled button loses the keyboard's focus, and a Save that fails never gets it back */}
            <button type="submit" aria-disabled={busy}>Save</button>
            <button type="button" className="link-button" onClick={onCancel}>Cancel</button>
          </fieldset>
        </form>
      </td>
    </tr>
  );
}

/** #/argus/<flow_id>/<step>: one extraction being set up: step 1 Companies and documents, step 3 Profile, `check`. The settings and the Start
 * are the panel's `Setup` tab. The flow lives on the server, so a reload or a teammate's link shows the same step and data.
 * The retired steps 2, 4 and 5 and /review send you to where the flow is now (step 1, the run, Review). */
export function ArgusFlow({ flowId, param, itemKey, view, run }: { flowId: string; param: string | undefined; itemKey?: string; view?: string; run?: string }) {
  const [flow, setFlow] = useState<Flow | null>(null);
  const [missing, setMissing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // The step 1 row being edited: its position and name, not its company_id, which an identity result can change
  // while the form is open. `opened` is the id it was opened under, the form's key, so what was typed stays.
  const [editing, setEditing] = useState<{ row: number; name: string; opened: string } | null>(null);
  const [companiesTable, focusRow] = useRowFocus();
  const [schema, setSchema] = useState<DataPointSchema | null>(null);
  const [pastRuns, setPastRuns] = useState<RunManifest[] | null>(null);
  const [savedStudies, setSavedStudies] = useState<ArgusDraft[]>([]);
  const [studyPick, setStudyPick] = useState("");
  const [studyNotice, setStudyNotice] = useState("");
  const starting = useRef(false); // one run per click, even before `busy` re-renders the button
  const role = useMe()?.role;
  const target = flow ? setupTarget(param, flow, itemKey) : null;
  const step = target && "step" in target ? target.step : null;
  useOpenPanel(step !== null, "setup"); // below 1101 px the panel starts closed, and its Setup tab holds the only Start
  // `#/argus/<flow>/5/<item>/source[/<run>]` is the one step-5 address that stays: the value's document on a page of its own.
  const sourceHash = param === "5" && view === "source" && !!itemKey;
  const showSource = sourceHash && !!flow?.run_id;
  // A retired step is read fresh (the flow shown may be older than its run) before it sends you on.
  const retired = (param === "4" || param === "5" || param === "review") && !sourceHash;
  useEffect(() => {
    if (!flow || retired || showSource || !target || !("to" in target)) return;
    window.location.replace(target.to);
  }, [flow, retired, showSource, target]);
  useEffect(() => {
    if (!retired) return;
    let live = true;
    api.getArgusFlow(flowId).then((f) => live && window.location.replace((setupTarget(param, f, itemKey) as { to: string }).to), () => {});
    return () => {
      live = false;
    };
  }, [retired, flowId, param, itemKey]);

  // the chosen schema: its name and whether it is released are part of what the Check step says will happen
  const choice = flow?.schema_choice;
  const choiceId = choice?.schema_id ?? null;
  const choiceVersion = choice?.version ?? null;
  useEffect(() => {
    setPastRuns(null);
    if (!choiceId) return;
    let live = true;
    api.listRuns("extraction").then((r) => live && setPastRuns((r as { runs: RunManifest[] }).runs), () => {});
    return () => {
      live = false;
    };
  }, [choiceId]);
  useEffect(() => {
    setSchema(null);
    if (!choiceId || !choiceVersion) return;
    let live = true;
    api.getSchema(choiceId, choiceVersion).then((s) => live && setSchema(s), () => {});
    return () => {
      live = false;
    };
  }, [choiceId, choiceVersion]);

  // bumped at the start and end of every change, so a background read that began before it is dropped
  const changes = useRef(0);
  // Read again on every step change: a run that finished on step 4 changes what step 3 must show (the repeat
  // warning), and a stale flow let Start through to a 400 that named a list not on screen.
  useEffect(() => {
    const at = changes.current;
    api.getArgusFlow(flowId).then(
      (f) => at === changes.current && setFlow(f),
      (e: Error) => at === changes.current && (/not found/i.test(e.message) ? setMissing(true) : setError(errorDetail(e))),
    );
  }, [flowId, param]);

  useEffect(() => {
    if (step !== 1) return;
    let live = true;
    api.listArgusFlows().then(
      (res) => {
        if (!live) return;
        const list = (res?.flows ?? []).filter(
          (d) => d.flow_id !== flowId && (d.companies.length > 0 || !!d.schema_choice || !!d.run_id),
        );
        setSavedStudies(list);
      },
      () => {},
    );
    return () => {
      live = false;
    };
  }, [flowId, step]);

  const act = useCallback(async (fn: () => Promise<Flow | void>) => {
    changes.current++;
    setBusy(true);
    setError("");
    try {
      const f = await fn();
      if (f) setFlow(f);
      return true;
    } catch (e) {
      setError(errorDetail(e as Error));
      return false;
    } finally {
      changes.current++;
      setBusy(false);
    }
  }, []);
  const refresh = useCallback(() => {
    const at = changes.current;
    api.getArgusFlow(flowId).then((f) => at === changes.current && setFlow(f), () => {}); // a failed poll just waits for the next
  }, [flowId]);
  // an identity run's result is applied on the server when the flow is read after the run has ended
  const identityRuns = identityPolls(flow?.identity?.status);
  useEffect(() => {
    if (step !== 1 || !identityRuns) return;
    const t = setInterval(refresh, 4000);
    return () => clearInterval(t);
  }, [step, identityRuns, refresh]);

  /** Starts the run and opens its page. */
  const start = useStableCallback(() => {
    if (starting.current || !flow) return;
    starting.current = true;
    void act(async () => {
      try {
        const f = await api.startArgusFlow(flow.flow_id);
        window.location.hash = `#/argus/run/${encodeURIComponent(f.run_id ?? "")}`;
        return f;
      } finally {
        starting.current = false;
      }
    });
  });
  const lastRun = choiceId && pastRuns ? lastRunText(pastRuns.filter((r) => r.params?.schema_id === choiceId)) : null;
  const canRelease = role === "approver";
  const plan = useMemo(() => (flow ? runPlan(flow, schema, canRelease, lastRun) : null), [flow, schema, canRelease, lastRun]);
  const selection = useMemo<PanelSelection | null>(() => flow && plan ? {
    title: "Setup",
    detail: flow.flow_id,
    tabs: {},
    panes: [{ id: "setup", label: "Setup", content: <FlowSetup flow={flow} busy={busy} ready={!!flow.schema_choice} act={act} summary={plan.lines} error={error} onStart={start} /> }],
  } : null, [flow, plan, busy, act, error, start]);
  useContextSelection(selection);

  if (missing)
    return (
      <div className="page">
        <h1>Argus View</h1>
        <p>This extraction does not exist.</p>
        <a href="#/argus">Back to Argus View</a>
      </div>
    );
  if (!flow) return <div className="page">{error ? <p className="error-text" role="alert">{error}</p> : <p className="muted" role="status">Loading…</p>}</div>;

  const unmatched = flow.rows.filter((r) => r.problem);
  const identity = identityStatus(flow.identity_run_id, flow.identity?.status ?? null, unmatched.length);
  const unmatchedCompanies = flow.companies.filter((c) => !c.entity_id);
  const n = flow.companies.length;
  const locked = companiesLocked(flow);

  if (showSource) return <ArgusSource flow={flow} itemKey={itemKey!} run={run} />;
  if (step === null) return <div className="page"><p className="muted" role="status">Loading…</p></div>;

  const files = continueFilesLabel(flow.files);
  const moveTo = (to: number | "check", href: string) =>
    act(async () => {
      const f = await api.patchArgusFlow(flow.flow_id, { step: to === "check" ? 3 : to });
      window.location.hash = href;
      return f;
    });

  return (
    <div className="page argus-flow">
      <ScreenHead screen="New extraction" crumbs={<><span className="mono scr-run">{flow.flow_id}</span>{n > 0 && <> · {companiesSummary(flow.companies.map((c) => c.name))}</>}</>}>
        {step === 1 && (
          <button type="button" disabled={busy || n === 0 || files.disabled} onClick={() => void moveTo(3, flowHref(flow.flow_id, 3))}>Continue to profile</button>
        )}
        {step === 3 && <button type="button" disabled={busy || !flow.schema_choice || n === 0 || !canStart(flow.repeat_rows, flow.repeat)} title={canStart(flow.repeat_rows, flow.repeat) ? undefined : "Choose Skip or Run again for every company extracted before"} onClick={() => void moveTo("check", checkHref(flow.flow_id))}>Continue to check</button>}
      </ScreenHead>
      {error && <p className="error-text" role="alert">{error}</p>}
      {step === "check" ? (
        <FlowCheck plan={plan!} />
      ) : step === 3 ? (
        <ArgusSchema flow={flow} busy={busy} act={act} onReleased={setSchema} />
      ) : (
        <>
        <div className="stp">
          <aside className="stp-rail" aria-label="Selected companies">
            <div className="stp-rail-head">
              <h2>Selected</h2>
              <span className="mono">{n}</span>
            </div>
            {!locked && savedStudies.length > 0 && (
              <div className="argus-study-loader">
                <label className="field-label" htmlFor="argus-saved-study">
                  Load saved study as draft
                  <select
                    id="argus-saved-study"
                    value={studyPick}
                    disabled={busy}
                    onChange={(e) => setStudyPick(e.target.value)}
                  >
                    <option value="">Choose a prior study…</option>
                    {savedStudies.map((d) => (
                      <option key={d.flow_id} value={d.flow_id}>{savedStudyLabel(d)}</option>
                    ))}
                  </select>
                </label>
                <div className="row-actions">
                  <button
                    type="button"
                    className="secondary"
                    disabled={busy || !studyPick}
                    onClick={() =>
                      void act(async () => {
                        const res = await cloneStudyIntoFlow(flow.flow_id, flow.companies, studyPick);
                        setStudyNotice(
                          `Loaded study settings${res.addedCompanies > 0 ? ` and ${res.addedCompanies} ${res.addedCompanies === 1 ? "company" : "companies"}` : ""} into this draft.`,
                        );
                        setStudyPick("");
                        return res.flow;
                      })
                    }
                  >
                    Load draft
                  </button>
                  {studyNotice && <span role="status" className="muted">{studyNotice}</span>}
                </div>
              </div>
            )}
            {!locked && <CompanyPicker
              busy={busy}
              onUpload={(file) => act(() => api.uploadFlowCompanies(flow.flow_id, file))}
              onUniverse={(path) => act(() => api.addFlowCompanies(flow.flow_id, { universe_path: path }))}
              onAddOne={(company) => act(() => api.addFlowCompanies(flow.flow_id, { company }))}
            />}
            {locked ? <p className="muted">This extraction has started. Make a new one to change its companies.</p> : <AskArpCard
              flowId={flow.flow_id}
              step={1}
              watch={flow.rows.map((r) => `${r.company_id}:${r.problem ?? ""}`).join("|")}
              disabled={busy}
              onAction={(a) => {
                const i = flow.rows.findIndex((r) => r.company_id === a.company_id);
                if (i >= 0) setEditing({ row: i, name: flow.rows[i].name, opened: a.company_id ?? "" });
              }}
            />}
            <div className="row-actions argus-flow-actions">
              {!locked && identity && (
                <span role="status">
                  {identity.text} <a href="#/argus/runs">Open identity runs</a>
                </span>
              )}
              {!locked && unmatched.length > 0 && (!identity || identity.again) && (
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() =>
                    act(async () => {
                      const run = await api.startIdentityRun({ companies: unmatchedCompanies });
                      return api.patchArgusFlow(flow.flow_id, { identity_run_id: run.run_id });
                    })
                  }
                >
                  Resolve identities
                </button>
              )}
            </div>
          </aside>
          <div className="stp-main">
            <div className="table-wrap">
              <table ref={companiesTable} tabIndex={-1} className="data-table stack-on-phone argus-companies" aria-label="Companies">
                <thead>
                  <tr>
                    <th scope="col">Company</th>
                    <th scope="col">Matched</th>
                    <th scope="col">Identifiers</th>
                    <th scope="col">Sector</th>
                    <th scope="col">Country</th>
                    <th scope="col">Extracted before</th>
                    <th scope="col">Documents on file</th>
                    {!locked && <th scope="col"><span className="visually-hidden">Actions</span></th>}
                  </tr>
                </thead>
                <tbody>
                  {flow.rows.map((r, i) => !locked && editing?.row === i && editing.name === r.name && flow.companies.some((c) => c.company_id === r.company_id) ? (
                    <EditCompanyRow
                      key={`edit:${editing.opened}`}
                      company={flow.companies.find((c) => c.company_id === r.company_id)!}
                      busy={busy}
                      onCancel={() => (setEditing(null), focusRow(r.company_id))}
                      onSave={async (company) => {
                        if (!(await act(() => api.updateFlowCompany(flow.flow_id, r.company_id, company)))) return;
                        setEditing(null);
                        focusRow(r.company_id); // a row whose key the edit changed is not found: the table takes focus
                      }}
                    />
                  ) : (
                    <tr key={r.company_id} data-row={r.company_id} className={r.problem ? "argus-row-await argus-row-issue" : undefined}>
                      <td data-label="Company">
                        <div>
                          <span className="xbrl-name">{r.name}</span>
                          {r.central_id && <span className="xbrl-sub mono">Central ID {r.central_id}</span>}
                          {/* shown in place of the Sector and Country columns where the table is narrow (argusSetup.css) */}
                          <span className="stp-where">{[r.sector, r.country].filter(Boolean).join(" · ")}</span>
                        </div>
                      </td>
                      <td data-label="Matched" className={r.problem ? "await-text" : undefined}>{matchedText(r.problem)}</td>
                      <td data-label="Identifiers" className="mono">
                        {/* one block, so the identifiers stack inside a phone's label/value row */}
                        {identifierList(r).length > 0 && <div>{identifierList(r).map((x) => <span key={x} className="xbrl-sub">{x}</span>)}</div>}
                      </td>
                      <td data-label="Sector">{r.sector ?? ""}</td>
                      <td data-label="Country">{r.country ?? ""}</td>
                      <td data-label="Extracted before">{extractedBeforeText(r.extracted_before)}</td>
                      <td data-label="Documents on file">{documentsText(r.documents, r.document_types)}</td>
                      {!locked && (
                        <td>
                          <span className="row-actions">
                            <button type="button" className="link-button" aria-label={`Edit ${r.name}`} disabled={busy} onClick={() => setEditing({ row: i, name: r.name, opened: r.company_id })}>Edit</button>
                            <button
                              type="button"
                              className="link-button"
                              aria-label={`Remove ${r.name}`}
                              aria-disabled={busy} // as Save: the button keeps the focus while, and after, a Remove fails
                              onClick={async () => {
                                if (busy || !(await act(() => api.removeFlowCompany(flow.flow_id, r.company_id)))) return;
                                setEditing((e) => (e && i < e.row ? { ...e, row: e.row - 1 } : e)); // a form open further down moves up with its row
                                focusRow(neighbour(flow.rows, i)?.company_id);
                              }}
                            >
                              Remove
                            </button>
                          </span>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {n === 0 && <p className="muted">No companies yet. Upload a list, pick a saved universe or add one company.</p>}
          </div>
        </div>
        <h2 className="argus-docs-head">Documents</h2>
        <ArgusDocuments flow={flow} busy={busy} act={act} refresh={refresh} />
        </>
      )}
    </div>
  );
}

/** What starting the flow will do, in lines (the panel's "What will happen") and the one note a draft schema adds. */
function runPlan(flow: Flow, schema: DataPointSchema | null, canRelease: boolean, lastRun: string | null) {
  const kept = flow.files.filter((f) => f.state === "kept" && f.content_key);
  const withFiles = new Set(kept.map((f) => f.company_id));
  const skipped = (id: string) => flow.repeat[id] === "skip" && flow.repeat_rows.some((r) => r.kind === "same" && r.company_id === id);
  const companies = flow.companies.filter((c) => withFiles.has(c.company_id) && !skipped(c.company_id));
  const settings = flow.settings;
  const note = schema ? draftHint(!!schema.release_flag, companies.length, canRelease) : null;
  const lines = [
    `${companies.length} ${companies.length === 1 ? "company" : "companies"} with ${kept.length} ${kept.length === 1 ? "document" : "documents"} are read.`,
    `Schema: ${schema ? `${schema.name}${flow.schema_choice?.version ? ` v${flow.schema_choice.version}` : ""}` : "not chosen yet"}.`,
    ...(lastRun ? [lastRun] : []),
    `Settings: ${settings.profile ?? "Standard"}, mode ${settings.overrides?.mode ?? settings.mode}.`,
    ...(note ? [note] : []),
    "The run starts at once and opens its own page.",
  ];
  return { lines, ready: !!flow.schema_choice && companies.length > 0 && canStart(flow.repeat_rows, flow.repeat) };
}

/** The Check step: the four things the run takes, before it starts. Starting is the panel's `Setup` tab. */
function FlowCheck({ plan }: { plan: { lines: string[]; ready: boolean } }) {
  const show = useContext(PanelShowContext);
  return (
    <section aria-label="Check" className="flow-check">
      <h2>Check</h2>
      <ul className="flow-summary">
        {plan.lines.map((line) => <li key={line}>{line}</li>)}
      </ul>
      {!plan.ready && <p className="muted">Something is still missing: choose what to extract, and keep a document for at least one company.</p>}
      <p>
        <button type="button" className="secondary" onClick={() => show("setup")}>Show the settings</button>
      </p>
    </section>
  );
}
