import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileLink } from "../../components/FileLink";
import { assessApi, companyScreenHref, type HandoffResult, type RunCompany, type SavedAssessment } from "../../lib/frameworkAssess";
import { frameworksApi } from "../../lib/frameworks";
import { useMe } from "../../lib/reviewer";

/** The saved runs of a framework on Plan assessment (spec one-verdict-engine, slice 3): the run to look at, its companies
 * with their grades and overrides, and what an analyst or approver can do with them. */
export function SavedRuns({ frameworkId }: { frameworkId: string }) {
  const me = useMe();
  const client = useQueryClient();
  const runs = useQuery({ queryKey: ["framework-runs", frameworkId], queryFn: () => assessApi.runs(frameworkId) });
  const [picked, setPicked] = useState<string | null>(null);
  const list = Array.isArray(runs.data) ? runs.data : [];
  const runId = picked ?? list[0]?.assessment_id ?? null;
  const run = useQuery({ queryKey: ["framework-run", frameworkId, runId], enabled: !!runId, queryFn: () => assessApi.saved(frameworkId, runId!) });
  const [sent, setSent] = useState<HandoffResult | null>(null);
  const [pushed, setPushed] = useState<string | null>(null);
  const saveRun = (a: SavedAssessment) => {
    client.setQueryData(["framework-run", frameworkId, a.assessment_id], a);
    void client.invalidateQueries({ queryKey: ["framework-runs", frameworkId] });
  };
  const start = useMutation({ mutationFn: () => assessApi.run(frameworkId), onSuccess: (a) => { saveRun(a); setPicked(a.assessment_id); setSent(null); setPushed(null); } });
  const send = useMutation({ mutationFn: (id: string) => assessApi.handoff(frameworkId, id), onSuccess: setSent });
  const canRun = me?.role === "analyst" || me?.role === "approver";
  const error = start.error ?? send.error;
  useEffect(() => { setSent(null); setPushed(null); }, [runId]);
  return (
    <div className="pa-run">
      {list.length > 0 && (
        <label className="field-label">Saved run
          <select value={runId ?? ""} onChange={(e) => setPicked(e.target.value)}>
            {list.map((r) => <option key={r.assessment_id} value={r.assessment_id}>{r.created_at} · v{r.version} · {r.created_by}</option>)}
          </select>
        </label>
      )}
      {canRun && (
        <div className="toolbar">
          <button type="button" className="primary" disabled={start.isPending} onClick={() => start.mutate()}>Run assessment</button>
          {runId && (
            <>
              {start.data?.assessment_id === runId && <span role="status">Assessment {runId} saved.</span>}
              <FileLink className="button-link" url={assessApi.csvUrl(frameworkId, runId)} name={`${runId}.csv`}>Export CSV</FileLink>
              <button type="button" disabled={send.isPending} onClick={() => send.mutate(runId)}>Send grades to StewardIQ</button>
            </>
          )}
        </div>
      )}
      {sent && <p role="status">{Object.keys(sent.sent).length} grades sent to StewardIQ, {sent.skipped.length} skipped.</p>}
      {error && <p className="error-text" role="alert">{(error as Error).message}</p>}
      {runId && Array.isArray(run.data?.companies) && <RunCompanies key={runId} frameworkId={frameworkId} run={run.data!} onChange={saveRun} canAct={canRun} pushed={pushed} onPushed={setPushed} />}
    </div>
  );
}

function RunCompanies({ frameworkId, run, onChange, canAct, pushed, onPushed }: {
  frameworkId: string; run: SavedAssessment; onChange: (a: SavedAssessment) => void; canAct: boolean; pushed: string | null; onPushed: (line: string) => void;
}) {
  const me = useMe();
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [name, setName] = useState("");
  const [proposing, setProposing] = useState<string | null>(null);
  const grades = useQuery({ queryKey: ["framework-grades", frameworkId, run.version], queryFn: () => frameworksApi.get(frameworkId, run.version) });
  const letters = (grades.data?.scoring.grades ?? []).map((g) => g.grade);
  const ratify = useMutation({ mutationFn: (overrideId: string) => assessApi.ratify(frameworkId, run.assessment_id, overrideId), onSuccess: onChange });
  const push = useMutation({
    mutationFn: () => assessApi.programme(frameworkId, run.assessment_id, [...ticked], name.trim()),
    onSuccess: (r) => onPushed(`${r.issuer_ids.length} ${r.issuer_ids.length === 1 ? "company" : "companies"} proposed for the StewardIQ programme ${name.trim()}.`),
  });
  const toggle = (ref: string) => setTicked((was) => { const next = new Set(was); if (!next.delete(ref)) next.add(ref); return next; });
  const isApprover = me?.role === "approver";
  return (
    <section aria-label="Companies of the saved run">
      <div className="table-wrap">
        <table className="data-table pa-table">
          <thead><tr>{canAct && <th><span className="sr-only">Select</span></th>}<th>Company</th><th>Grade</th><th>Override</th></tr></thead>
          <tbody>
            {run.companies.map((c) => (
              <RunRow key={c.issuer_ref} c={c} frameworkId={frameworkId} canAct={canAct} checked={ticked.has(c.issuer_ref)} onToggle={() => toggle(c.issuer_ref)}
                proposing={proposing === c.issuer_ref} onProposing={(open) => setProposing(open ? c.issuer_ref : null)} letters={letters}
                canRatify={isApprover && !!c.overrides?.find((o) => o.status === "proposed" && o.proposed_by !== me?.user_id)}
                onRatify={() => { const open = c.overrides?.find((o) => o.status === "proposed"); if (open) ratify.mutate(open.override_id); }}
                run={run} onChange={(a) => { setProposing(null); onChange(a); }} />
            ))}
          </tbody>
        </table>
      </div>
      {canAct && (
        <div className="toolbar">
          <label className="field-label">Programme name
            <input value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <button type="button" disabled={push.isPending || ticked.size === 0 || !name.trim()} onClick={() => push.mutate()}>Push selected to StewardIQ programme</button>
        </div>
      )}
      {pushed && <p role="status">{pushed}</p>}
      {(ratify.error ?? push.error) && <p className="error-text" role="alert">{((ratify.error ?? push.error) as Error).message}</p>}
    </section>
  );
}

function RunRow({ c, frameworkId, canAct, checked, onToggle, proposing, onProposing, letters, canRatify, onRatify, run, onChange }: {
  c: RunCompany; frameworkId: string; canAct: boolean; checked: boolean; onToggle: () => void; proposing: boolean; onProposing: (open: boolean) => void;
  letters: string[]; canRatify: boolean; onRatify: () => void; run: SavedAssessment; onChange: (a: SavedAssessment) => void;
}) {
  const status = c.override_status;
  const overridden = !!c.overrides?.some((o) => o.status === "ratified") && c.computed_grade !== c.grade;
  return (
    <>
      <tr>
        {canAct && <td><input type="checkbox" aria-label={`Select ${c.company}`} checked={checked} onChange={onToggle} /></td>}
        <td><a href={companyScreenHref(c.issuer_ref, frameworkId)} className="ti-company">{c.company}</a></td>
        <td>
          <span>{c.grade ?? "—"}</span>
          {overridden && <span className="pa-tag">computed {c.computed_grade ?? "—"}</span>}
          {status && <span className="pa-tag">{status}</span>}
        </td>
        <td>
          <div className="fw-row-actions">
            {canAct && <button type="button" className="secondary" aria-expanded={proposing} onClick={() => onProposing(!proposing)}>Propose override</button>}
            {canRatify && <button type="button" className="secondary" onClick={onRatify}>Ratify</button>}
          </div>
        </td>
      </tr>
      {proposing && <tr><td colSpan={canAct ? 4 : 3}><ProposeForm frameworkId={frameworkId} run={run} issuerRef={c.issuer_ref} letters={letters} onDone={onChange} /></td></tr>}
    </>
  );
}

function ProposeForm({ frameworkId, run, issuerRef, letters, onDone }: { frameworkId: string; run: SavedAssessment; issuerRef: string; letters: string[]; onDone: (a: SavedAssessment) => void }) {
  const [grade, setGrade] = useState("");
  const [rationale, setRationale] = useState("");
  const [evidence, setEvidence] = useState("");
  const submit = useMutation({
    mutationFn: () => assessApi.propose(frameworkId, run.assessment_id, { issuer_ref: issuerRef, grade: grade || letters[0], rationale: rationale.trim(), ...(evidence.trim() ? { evidence_url: evidence.trim() } : {}) }),
    onSuccess: onDone,
  });
  return (
    <form className="fw-rule-form" onSubmit={(e) => { e.preventDefault(); submit.mutate(); }}>
      <label className="field-label">Grade
        <select value={grade || letters[0] || ""} onChange={(e) => setGrade(e.target.value)}>{letters.map((g) => <option key={g} value={g}>{g}</option>)}</select>
      </label>
      <label className="field-label">Rationale
        <input required value={rationale} onChange={(e) => setRationale(e.target.value)} />
      </label>
      <label className="field-label">Evidence link
        <input type="url" value={evidence} onChange={(e) => setEvidence(e.target.value)} />
      </label>
      <button type="submit" className="primary" disabled={submit.isPending}>Submit override</button>
      {submit.error && <span className="error-text" role="alert">{(submit.error as Error).message}</span>}
    </form>
  );
}
