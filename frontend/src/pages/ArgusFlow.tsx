import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { CompanyFields, CompanyPicker, type OneCompany } from "../components/CompanyPicker";
import { AskArpCard } from "../components/argus/AskArpCard";
import type { UnsavedRules } from "../components/argus/FlowRules";
import { FlowCheck } from "../components/argus/FlowCheck";
import { FlowCompanies } from "../components/argus/FlowCompanies";
import { LoadError } from "../components/LoadError";
import { ScreenHead } from "../components/argus/ScreenHead";
import { canStart, checkHref, companiesConfirmed, companiesLocked, continueFilesLabel, documentsText, extractedBeforeText, flowHref, flowStepOf, identifierList, identityPolls, identityStatus, lastRunText, matchedText, priorDay, setupTarget, typedCompany, withoutCompany } from "../lib/argusFlow";
import { companiesSummary } from "../lib/argusStart";
import { cloneStudyIntoFlow, savedStudyLabel } from "../lib/argusStudyDraft";
import { errorDetail } from "../lib/barrier";
import { SETUP_PAGES } from "../components/workbench/flowSteps";
import { useStableCallback } from "../lib/useStableCallback";
import { queueRemoval, removalsSettled, removalsWaiting } from "../lib/flowRemovals";
import { useMe } from "../lib/reviewer";
import { useRowFocus } from "../lib/rowFocus";
import { ArgusDocuments } from "./ArgusDocuments";
import { ArgusSource } from "./ArgusSource";
import "../styles/argusSetup.css";
import { ArgusSchema } from "./ArgusSchema";
import type { ArgusDraft, ArgusFlow as Flow, ArgusProfileOverrides, DataPointSchema, RunManifest } from "../types";
import { Icon } from "../components/Icon";
import { failedLine } from "../lib/storing";
import { GAP } from "../lib/gap";

/** Rows of the companies table in the page at first; more load when it is scrolled to its end (spec new-screens, Many companies). */
const ROWS_AT_FIRST = 200;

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
            <button type="submit" aria-disabled={busy} aria-busy={busy}><Icon name="Save" />Save</button>
            <button type="button" className="link-button" onClick={onCancel}>Cancel</button>
          </fieldset>
        </form>
      </td>
    </tr>
  );
}

/** #/argus/<flow_id>/<step>: one extraction being set up: step 1 Companies, step 3 Extraction Profile (the schema and the settings),
 * `check` (an overview of both, and Start). The flow lives on the server, so a reload or a teammate's link shows the same step and data.
 * The retired steps 2, 4 and 5 and /review send you to where the flow is now (step 1, the run, Review). */
export function ArgusFlow({ flowId, param, itemKey, view, run }: { flowId: string; param: string | undefined; itemKey?: string; view?: string; run?: string }) {
  const [flow, setFlow] = useState<Flow | null>(null);
  const [missing, setMissing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [reads, setReads] = useState(0); // `Try again` after the first read failed
  // The step 1 row being edited: its position and name, not its company_id, which an identity result can change
  // while the form is open. `opened` is the id it was opened under, the form's key, so what was typed stays.
  const [editing, setEditing] = useState<{ row: number; name: string; opened: string } | null>(null);
  const [companiesTable, focusRow] = useRowFocus();
  const documentsHead = useRef<HTMLHeadingElement>(null);
  const [schema, setSchema] = useState<DataPointSchema | null>(null);
  const [pastRuns, setPastRuns] = useState<RunManifest[] | null>(null);
  const [savedStudies, setSavedStudies] = useState<ArgusDraft[]>([]);
  const [studyPick, setStudyPick] = useState("");
  const [studyNotice, setStudyNotice] = useState("");
  const [rowLimit, setRowLimit] = useState(ROWS_AT_FIRST); // rows of the check table in the page
  const starting = useRef(false); // one run per click, even before `busy` re-renders the button
  const role = useMe()?.role;
  const target = flow ? setupTarget(param, flow, itemKey) : null;
  const step = target && "step" in target ? target.step : null;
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
    removalsSettled(flowId).then(() => api.getArgusFlow(flowId)).then( // a removal started on this page before it was left is through first
      (f) => { if (at === changes.current) { setFlow(f); setRemoving(removalsWaiting(flowId) > 0); } },
      (e: Error) => at === changes.current && (/not found/i.test(e.message) ? setMissing(true) : setError(errorDetail(e))),
    );
  }, [flowId, param, reads]);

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

  const unsavedRules: UnsavedRules = useRef(null);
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
  // The settings saved from Check (the cost limit) do not lock the page: a press on Start that comes while it is saved must not be lost.
  const settingsSave = useRef<Promise<unknown>>(Promise.resolve());
  const saveSettings = useStableCallback((profile: string, overrides: ArgusProfileOverrides): Promise<void> => {
    if (!flow) return Promise.resolve();
    changes.current++;
    const save = api.patchArgusFlow(flow.flow_id, { settings: { ...flow.settings, profile, overrides } }).then(setFlow).finally(() => { changes.current++; });
    settingsSave.current = save.catch(() => undefined); // Check says it beside the limit
    return save;
  });
  // A company leaves the list at once; the server follows one removal after the other (lib/flowRemovals.ts).
  const [removing, setRemoving] = useState(() => removalsWaiting(flowId) > 0);
  const refusedText = useRef("");
  const refused = useRef(0); // removals of the batch now on its way that the server refused, so that a Start that waited for them knows
  const [refocus, setRefocus] = useState<{ id: string } | null>(null); // a removal that failed: the keyboard goes back to its button, as the company is back in the list
  useEffect(() => {
    if (refocus) document.querySelector<HTMLElement>(`[data-in-extraction="${CSS.escape(refocus.id)}"] [data-remove]`)?.focus();
  }, [refocus]);
  const removeCompany = useStableCallback((companyId: string): Promise<boolean> => {
    if (!flow) return Promise.resolve(false);
    const id = flow.flow_id;
    const at = flow.rows.findIndex((r) => r.company_id === companyId);
    const name = flow.rows[at]?.name ?? "The company";
    const keepConfirmed = companiesConfirmed(flow); // the server clears the confirmation on every removal, and these pages have no way to confirm
    changes.current++;
    setError("");
    setFlow((f) => f && withoutCompany(f, companyId));
    setEditing((e) => (e && at >= 0 && at < e.row ? { ...e, row: e.row - 1 } : e && at === e.row ? null : e)); // a form open further down moves up with its row
    setRemoving(true);
    if (removalsWaiting(id) === 0) refused.current = 0; // a new batch
    void queueRemoval(id, async () => {
      const removed = await api.removeFlowCompany(id, companyId);
      return keepConfirmed ? api.patchArgusFlow(id, { companies_confirmed: true }) : removed;
    }).then(
      (last) => ({ last, failed: false }),
      async (e) => {
        refused.current++;
        refusedText.current = failedLine(e, (err) => `${name} could not be removed: ${errorDetail(err)}`);
        setError(refusedText.current);
        return { last: await api.getArgusFlow(id).catch(() => null), failed: true }; // what the server holds, since the list shows a removal that did not happen
      },
    ).then(({ last, failed }) => {
      changes.current++;
      if (removalsWaiting(id) === 0) {
        if (last) {
          setFlow(last); // an earlier answer would show a company again that a later removal takes out
          setEditing((e) => { const row = e ? last.rows.findIndex((r) => r.name === e.name) : -1; return e && row >= 0 ? { ...e, row } : null; });
        }
        setRemoving(false);
      }
      if (failed) setRefocus({ id: companyId });
    });
    return Promise.resolve(true);
  });
  const start = useStableCallback(() => {
    if (starting.current || !flow) return;
    starting.current = true;
    void act(async () => {
      try {
        await settingsSave.current; // a limit typed just before is stored first
        const waited = removalsWaiting(flow.flow_id) > 0;
        await removalsSettled(flow.flow_id); // and a company taken out just before is out on the server
        if (waited && refused.current > 0) { setError(refusedText.current); return; } // one was refused: the company is back, the page says why, and nothing starts that the person did not see
        // a company extracted before runs again unless the Check step says Skip; the server wants that said for each one
        if (!canStart(flow.repeat_rows, flow.repeat))
          await api.patchArgusFlow(flow.flow_id, { repeat: { ...Object.fromEntries(flow.repeat_rows.filter((r) => r.kind === "same").map((r) => [r.company_id, "run" as const])), ...flow.repeat } });
        const f = await api.startArgusFlow(flow.flow_id);
        window.location.hash = `#/argus/glasbox/${encodeURIComponent(f.run_id ?? "")}`; // Progress is the page after Check
        return f;
      } finally {
        starting.current = false;
      }
    });
  });
  const lastRun = choiceId && pastRuns ? lastRunText(pastRuns.filter((r) => r.params?.schema_id === choiceId)) : null;
  if (missing)
    return (
      <div className="page">
        <header className="page-bar"><h1>New extraction</h1></header>
        <p>This extraction does not exist.</p>
        <a href="#/argus">Back to Argus View</a>
      </div>
    );
  if (!flow)
    return (
      <div className="page">
        <ScreenHead title={SETUP_PAGES[flowStepOf(param)]} />
        {error ? <LoadError what="The extraction" error={error} onRetry={() => { setError(""); setReads((n) => n + 1); }} /> : <p className="muted loading" role="status">Loading…</p>}
      </div>
    );

  const unmatched = flow.rows.filter((r) => r.problem);
  const identity = identityStatus(flow.identity_run_id, flow.identity?.status ?? null, unmatched.length);
  const unmatchedCompanies = flow.companies.filter((c) => !c.entity_id);
  const n = flow.companies.length;
  const locked = companiesLocked(flow);
  const confirmed = locked || companiesConfirmed(flow);
  const working = busy || removing; // a removal is answered by the server one after the other: what else changes the list waits for it

  if (showSource) return <ArgusSource flow={flow} itemKey={itemKey!} run={run} />;
  if (step === null) return <div className="page"><header className="page-bar" /><p className="muted loading" role="status">Loading…</p></div>;

  const files = continueFilesLabel(flow.files);
  const moveTo = (to: number | "check", href: string) =>
    act(async () => {
      if (unsavedRules.current) setFlow(await unsavedRules.current()); // refused rules keep the person here, with the reason
      unsavedRules.current = null;
      const f = await api.patchArgusFlow(flow.flow_id, { step: to === "check" ? 3 : to });
      window.location.hash = href;
      return f;
    });

  // The button to the next page, or what this page still misses for it; Check lists what is open on any page.
  const next = step === 1
    ? { label: "Continue to extraction profile", to: 3, href: flowHref(flow.flow_id, 3), missing: removing ? "Saving the removals…" : n === 0 ? "Add a company first" : !confirmed ? "Confirm the companies first" : files.disabled ? "Keep at least one document first" : null }
    : step === 3
      ? { label: "Continue to check", to: "check" as const, href: checkHref(flow.flow_id), missing: !flow.schema_choice ? "Choose a schema first" : null }
      : null;

  return (
    <div className="page argus-flow">
      <ScreenHead title={SETUP_PAGES[step === "check" ? 2 : step === 3 ? 1 : 0]} what={<span title={flow.flow_id}>{n > 0 ? companiesSummary(flow.companies.map((c) => c.name)) : "New extraction"}</span>}>
        {next && (
          <>
            {next.missing && <span id="argus-next-missing" className="muted">{next.missing}</span>}
            <button type="button" disabled={working || !!next.missing} aria-busy={working} aria-describedby={next.missing ? "argus-next-missing" : undefined} onClick={() => void moveTo(next.to, next.href)}>{next.label}</button>
          </>
        )}
      </ScreenHead>
      {error && <p className="error-text" role="alert">{error}</p>}
      {step === "check" ? (
        <FlowCheck flow={flow} schema={schema} canRelease={role === "approver"} lastRun={lastRun} busy={busy} onSaved={setFlow} onStart={start} onRepeat={(cid, to) => void act(() => api.patchArgusFlow(flow.flow_id, { repeat: { ...flow.repeat, [cid]: to } }))}
          onRemove={removeCompany}
          onRemoveSchema={() => void act(() => api.patchArgusFlow(flow.flow_id, { schema_choice: null, repeat: {} }))}
          onSettings={saveSettings} />
      ) : step === 3 ? (
        <ArgusSchema flow={flow} busy={busy} act={act} unsavedRules={unsavedRules} />
      ) : (
        <>
        <div className="stp" data-confirmed={confirmed || undefined}>
          <div className="stp-top">
          <aside className="stp-rail" aria-label="Companies of this study">
            {!confirmed && (
            <>
              <CompanyPicker
                busy={working}
                added={new Set(flow.companies.flatMap((c) => c.entity_id ?? []))}
                onUpload={(file) => act(() => api.uploadFlowCompanies(flow.flow_id, file))}
                onUniverse={(path) => act(() => api.addFlowCompanies(flow.flow_id, { universe_path: path }))}
                onAddList={(list_id) => act(() => api.addFlowCompanies(flow.flow_id, { list_id }))}
                onAddHeld={(company_ids) => act(() => api.addFlowCompanies(flow.flow_id, { company_ids }))}
                earlier={savedStudies.length > 0 ? (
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
                        {[true, false].map((named) => savedStudies.some((d) => !!d.name === named) && (
                          <optgroup key={String(named)} label={named ? "Saved studies" : "Other extractions"}>
                            {savedStudies.filter((d) => !!d.name === named).map((d) => (
                              <option key={d.flow_id} value={d.flow_id}>{savedStudyLabel(d)}</option>
                            ))}
                          </optgroup>
                        ))}
                      </select>
                    </label>
                    <div className="row-actions">
                      <button
                        type="button"
                        className="secondary"
                        disabled={working || !studyPick} aria-busy={working}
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
                ) : null}
              />
              <AskArpCard
                flowId={flow.flow_id}
                step={1}
                watch={flow.rows.map((r) => `${r.company_id}:${r.problem ?? ""}`).join("|")}
                disabled={busy}
                onAction={(a) => {
                  const i = flow.rows.findIndex((r) => r.company_id === a.company_id);
                  if (i >= 0) setEditing({ row: i, name: flow.rows[i].name, opened: a.company_id ?? "" });
                }}
              />
              <div className="row-actions argus-flow-actions">
                {identity && (
                  <span role="status">
                    {identity.text} <a href="#/argus/runs">Open identity runs</a>
                  </span>
                )}
                {unmatched.length > 0 && (!identity || identity.again) && (
                  <button
                    type="button"
                    className="secondary"
                    disabled={working} aria-busy={working}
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
            </>
            )}
          </aside>
          <FlowCompanies
            confirmed={confirmed}
            rows={flow.rows}
            busy={busy}
            onRemove={removeCompany}
          />
          </div>
          <div className="stp-main">
            <div className="table-wrap" onScroll={(e) => { const b = e.currentTarget; if (b.scrollTop + b.clientHeight >= b.scrollHeight - 80) setRowLimit((m) => (m < n ? m + ROWS_AT_FIRST : m)); }}>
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
                    {!confirmed && <th scope="col"><span className="visually-hidden">Actions</span></th>}
                  </tr>
                </thead>
                <tbody>
                  {flow.rows.slice(0, Math.max(rowLimit, (editing?.row ?? 0) + 1)).map((r, i) => !confirmed && editing?.row === i && editing.name === r.name && flow.companies.some((c) => c.company_id === r.company_id) ? (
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
                          {r.central_id && <span className="xbrl-sub mono stp-central" title={r.central_id}>Central ID {r.central_id}</span>}
                          {/* shown in place of the Sector and Country columns where the table is narrow (argusSetup.css) */}
                          <span className="stp-where">{[r.sector, r.country].filter(Boolean).join(GAP)}</span>
                        </div>
                      </td>
                      <td data-label="Matched" className={r.problem ? "await-text" : undefined}>{matchedText(r.problem)}</td>
                      <td data-label="Identifiers" className="mono">
                        {/* one block, so the identifiers stack inside a phone's label/value row */}
                        {identifierList(r).length > 0 && <div>{identifierList(r).map((x) => <span key={x} className="xbrl-sub">{x}</span>)}</div>}
                      </td>
                      <td data-label="Sector">{r.sector ?? ""}</td>
                      <td data-label="Country">{r.country ?? ""}</td>
                      <td data-label="Extracted before" title={extractedBeforeText(r.extracted_before)}>{r.extracted_before ? priorDay(r.extracted_before) : "Never"}</td>
                      <td data-label="Documents on file">{documentsText(r.documents, r.document_types)}</td>
                      {!confirmed && (
                        <td>
                          <span className="row-actions">
                            <button type="button" className="link-button" aria-label={`Edit ${r.name}`} disabled={busy} onClick={() => setEditing({ row: i, name: r.name, opened: r.company_id })}>Edit</button>
                          </span>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="stp-confirm" role="group" aria-label="Confirm the companies">
              <span role="status">
                {locked ? "This extraction has started. Make a new one to change its companies."
                  : removing ? "Saving the removals…"
                  : n === 0 ? "No companies yet. Tick them in the list, upload a file or pick a saved universe."
                  : confirmed ? `✓ ${n} ${n === 1 ? "company" : "companies"} confirmed`
                  : "Check the table, then confirm it. The documents come next."}
              </span>
              {!locked && (confirmed ? (
                <button type="button" className="secondary" disabled={busy} aria-busy={busy} onClick={() => void act(() => api.patchArgusFlow(flow.flow_id, { companies_confirmed: false }))}>Change companies</button>
              ) : (
                <button
                  type="button" className="secondary"
                  disabled={working || n === 0 || editing !== null} aria-busy={working}
                  onClick={async () => {
                    if (await act(() => api.patchArgusFlow(flow.flow_id, { companies_confirmed: true }))) documentsHead.current?.focus();
                  }}
                >
                  {n === 0 ? "Confirm companies" : `Confirm ${n} ${n === 1 ? "company" : "companies"}`}
                </button>
              ))}
            </div>
          </div>
        </div>
        <h2 ref={documentsHead} tabIndex={-1} className="argus-docs-head">Documents</h2>
        {confirmed ? <ArgusDocuments flow={flow} busy={busy} act={act} refresh={refresh} /> : <p className="muted">Confirm the companies first. Then every company is listed here with its documents.</p>}
        </>
      )}
    </div>
  );
}
