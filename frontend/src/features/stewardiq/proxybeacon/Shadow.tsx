import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMe } from "../../../lib/reviewer";
import { CLASSES, dateTimeText, errorDetail, openText, pct, saveText, voteKeys, votesApi, type CheckResult, type Disagreement } from "./votes";

const className = (id: string | null) => CLASSES.find(([k]) => k === id)?.[1] ?? "";
const thousands = (n: number) => n.toLocaleString("en-US");

/** `#/proxybeacon/shadow`: the frozen recommendations against the filed votes (N-PX) and provider files, then the audit trail. */
export function Shadow({ meeting }: { meeting: string | null }) {
  const npx = useQuery({ queryKey: voteKeys.check(meeting, "npx"), queryFn: () => votesApi.check(meeting) });
  const providers = useQuery({ queryKey: voteKeys.providers, queryFn: votesApi.providers });
  const coverage = useQuery({ queryKey: voteKeys.npx, queryFn: votesApi.npxCoverage });
  const c = npx.data;
  return (
    <div className="pb-shadow">
      <Exports meeting={meeting} />
      {npx.isError && <p className="error-text" role="alert">The comparison could not be loaded: {errorDetail(npx.error)}</p>}
      {c && (
        <>
          <p>Frozen meetings: {c.frozen_meetings} · reopened after a freeze: {c.reopened_meetings}</p>
          {c.frozen_meetings === 0 && <p className="muted">Only frozen meetings are compared. Freeze a meeting in Ballots and grounding first.</p>}
          <Section title="Against filed votes (N-PX)" source="npx" check={c} column="Filed" />
          {coverage.data && <p className="muted">N-PX rows {thousands(coverage.data.rows)} · accepted {thousands(coverage.data.accepted)} · quarantined {thousands(coverage.data.quarantined)}</p>}
        </>
      )}
      {providers.data?.length === 0 && <p className="muted">No provider file loaded.</p>}
      {providers.data?.map((p) => <ProviderSection key={p} provider={p} meeting={meeting} />)}
      <Audit />
    </div>
  );
}

function Exports({ meeting }: { meeting: string | null }) {
  const [error, setError] = useState<string | null>(null);
  const run = (job: () => Promise<void>) => job().then(() => setError(null), (e: Error) => setError(e.message));
  return (
    <div className="pb-bar2">
      <button type="button" className="secondary" onClick={() => run(async () => openText(await votesApi.exportText("significant-votes.json"), "application/json"))}>Significant votes (JSON)</button>
      {meeting && <button type="button" className="secondary" onClick={() => run(async () => saveText(await votesApi.exportText("export.csv", meeting), "text/csv", `decisions-${meeting}.csv`))}>Export decisions (CSV)</button>}
      {error && <span className="error-text" role="alert">{error}</span>}
    </div>
  );
}

function ProviderSection({ provider, meeting }: { provider: string; meeting: string | null }) {
  const q = useQuery({ queryKey: voteKeys.check(meeting, provider), queryFn: () => votesApi.check(meeting, provider) });
  return q.data ? <Section title={`Against ${provider} recommendations`} source={provider} check={q.data} column={provider} /> : null;
}

/** Agreement, the class summary and one row per disagreement of one compared source. */
function Section({ title, source, check, column }: { title: string; source: string; check: CheckResult; column: string }) {
  const b = check.by_class as Record<string, number>;
  return (
    <section aria-label={title}>
      <h2>{title}</h2>
      <p>{check.checked === 0 ? "Agreement –, nothing checked yet" : `Agreement ${pct(check.agreement_pct ?? 0)} %`} · Not checkable: {check.not_checkable}</p>
      {source === "npx" && check.policy_versions.includes(0) && <p className="muted">Compared under guidelines version 0, an illustrative draft.</p>}
      <p className="muted">{CLASSES.map(([k, label]) => `${label} ${b[k] ?? 0}`).join(" · ")} · Open {b.open ?? 0}</p>
      {check.disagreements.length > 0 && (
        <div className="table-wrap">
          <table className="pb-table">
            <thead><tr><th>Company</th><th>Item</th><th>{column}</th><th>Policy</th><th>Positions</th><th>Class</th></tr></thead>
            <tbody>
              {check.disagreements.map((d) => <DisagreementRows key={d.item_id} d={d} source={source} />)}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** One disagreement: its row, and below it the class form while it is open. Analysts propose a class, an approver other than the proposer decides. */
function DisagreementRows({ d, source }: { d: Disagreement; source: string }) {
  const me = useMe();
  const qc = useQueryClient();
  const [form, setForm] = useState(false);
  const [cls, setCls] = useState(d.proposed_class ?? CLASSES[0][0]);
  const [reason, setReason] = useState("");
  const [evidence, setEvidence] = useState("");
  const detail = useQuery({ queryKey: voteKeys.meeting(d.meeting_id), queryFn: () => votesApi.meeting(d.meeting_id), enabled: form && d.class_status === "open" });
  const cited = new Set(detail.data?.items.find((i) => i.item_id === d.item_id)?.recommendation?.trace.flatMap((t) => t.fact_ids));
  const facts = (detail.data?.facts ?? []).filter((f) => cited.has(f.fact_id) && f.document_id && f.page != null);
  const done = () => { setForm(false); setReason(""); void qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] }); };
  const propose = useMutation({
    mutationFn: () => {
      const f = facts.find((x) => x.fact_id === evidence);
      return votesApi.proposeClass({ item_id: d.item_id, source, class: cls, reason, fact_id: f?.fact_id ?? null, document_id: f?.document_id ?? null, page: f?.page ?? null });
    },
    onSuccess: done,
  });
  const decide = useMutation({ mutationFn: () => votesApi.decideClass(d.item_id, { source, class: cls, reason }), onSuccess: done });
  const pending = d.class_status === "proposed";
  const mutation = pending ? decide : propose;
  const action = pending ? (me?.role === "approver" ? "Decide" : null) : me && me.role !== "viewer" ? "Propose class" : null;
  const decided = d.class_status === "decided";
  return (
    <>
      <tr>
        <td>{d.company_name}</td><td>{d.item_number}</td><td>{d.filed}</td><td>{d.policy}</td><td className="pb-key">{d.issue_ids.join(", ")}</td>
        <td className="pb-class">
          {decided ? <span>{className(d.class)} · decided by {d.decided_by}</span> : <span className="pb-amber">{pending ? `Proposed: ${className(d.proposed_class)} by ${d.proposed_by}` : "Open"}</span>}
          {action && !form && <button type="button" className="secondary" onClick={() => setForm(true)}>{action}</button>}
        </td>
      </tr>
      {form && !decided && (
        <tr>
          <td colSpan={6}>
            <div className="pb-classform">
              <label>Class<select value={cls} onChange={(e) => setCls(e.target.value)}>{CLASSES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
              <label>Reason<textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
              {!pending && (
                <label>Evidence<select value={evidence} onChange={(e) => setEvidence(e.target.value)}>
                  <option value="">Pick a fact</option>
                  {facts.map((f) => <option key={f.fact_id} value={f.fact_id}>{f.fact_key} · page {f.page}</option>)}
                </select></label>
              )}
              <div className="pb-buttons">
                <button type="button" disabled={reason.trim().length < 20 || (!pending && !evidence) || mutation.isPending} onClick={() => mutation.mutate()}>{pending ? "Decide" : "Propose"}</button>
                <button type="button" className="secondary" onClick={() => setForm(false)}>Cancel</button>
              </div>
              {mutation.error && <p className="error-text" role="alert">{errorDetail(mutation.error)}</p>}
            </div>
          </td>
        </tr>
      )}
    </>
  );
}

/** The hash-chained audit trail, newest first, and the button that verifies the chain. */
function Audit() {
  const events = useQuery({ queryKey: voteKeys.audit, queryFn: votesApi.auditEvents });
  const verify = useMutation({ mutationFn: votesApi.verifyAudit });
  const v = verify.data;
  return (
    <section aria-label="Audit trail">
      <h2>Audit trail, hash-chained</h2>
      <div className="pb-bar2">
        <button type="button" className="secondary" disabled={verify.isPending} onClick={() => verify.mutate()}>Verify chain</button>
        {v && (v.valid
          ? <span>Valid · {v.events} events · no broken links</span>
          : <span className="pb-amber">Broken at event {v.broken_event_ids.join(", ")}</span>)}
        {verify.error && <span className="error-text" role="alert">{errorDetail(verify.error)}</span>}
      </div>
      <div className="table-wrap">
        <table className="pb-table">
          <thead><tr><th>Event</th><th>Action</th><th>Actor</th><th>At</th><th>SHA-256</th></tr></thead>
          <tbody>
            {(events.data ?? []).map((e) => (
              <tr key={e.event_id}>
                <td>{e.event_id}</td><td>{e.action}</td><td>{e.actor}</td><td>{dateTimeText(e.at)}</td>
                <td className="pb-key">{e.hash.slice(0, 4)}…{e.hash.slice(-4)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
