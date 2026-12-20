import { useMemo, useState } from "react";
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContextSelection, useRowPick, type PanelSelection } from "../../../lib/contextPanel";
import { useMe } from "../../../lib/reviewer";
import { CLASSES, dateTimeText, errorDetail, openText, pct, saveText, voteKeys, votesApi, type CheckResult, type Disagreement } from "./votes";

const className = (id: string | null) => CLASSES.find(([k]) => k === id)?.[1] ?? "";
const thousands = (n: number) => n.toLocaleString("en-US");

type Compared = { source: string; title: string; column: string; check: CheckResult };

/** `#/proxybeacon/shadow`: the frozen recommendations against the filed votes (N-PX) and provider files, then the audit trail.
 * A disagreement opens in the panel's Disagreement tab: the comparison, the class and the hash audit. */
export function Shadow({ meeting }: { meeting: string | null }) {
  const npx = useQuery({ queryKey: voteKeys.check(meeting, "npx"), queryFn: () => votesApi.check(meeting) });
  const providers = useQuery({ queryKey: voteKeys.providers, queryFn: votesApi.providers });
  const coverage = useQuery({ queryKey: voteKeys.npx, queryFn: votesApi.npxCoverage });
  const provided = useQueries({ queries: (providers.data ?? []).map((p) => ({ queryKey: voteKeys.check(meeting, p), queryFn: () => votesApi.check(meeting, p) })) });
  const [picked, setPicked] = useState<{ source: string; itemId: string } | null>(null);
  const pick = useRowPick();
  const c = npx.data;
  const compared: Compared[] = [
    ...(c ? [{ source: "npx", title: "Against filed votes (N-PX)", column: "Filed", check: c }] : []),
    ...(providers.data ?? []).flatMap((p, i) => (provided[i]?.data ? [{ source: p, title: `Against ${p} recommendations`, column: p, check: provided[i].data! }] : [])),
  ];
  const chosen = compared.find((x) => x.source === picked?.source)?.check.disagreements.find((d) => d.item_id === picked?.itemId) ?? null;
  const column = compared.find((x) => x.source === picked?.source)?.column ?? "";
  const selection = useMemo<PanelSelection | null>(
    () => (chosen && picked ? {
      title: `${chosen.company_name} · item ${chosen.item_number}`,
      detail: picked.source === "npx" ? "Against the filed vote (N-PX)" : `Against ${picked.source}`,
      panes: [{ id: "disagreement", label: "Disagreement", content: <DisagreementPane key={`${picked.source}/${chosen.item_id}`} d={chosen} source={picked.source} column={column} /> }],
      tabs: {},
    } : { title: "Shadow and audit", panes: [{ id: "disagreement", label: "Disagreement", content: <><p className="muted">Pick a disagreement to see the comparison and decide its class.</p><AuditVerify /></> }], tabs: {} }),
    [chosen, picked, column],
  );
  useContextSelection(selection);
  return (
    <div className="pb-shadow">
      <Exports meeting={meeting} />
      {npx.isError && <p className="error-text" role="alert">The comparison could not be loaded: {errorDetail(npx.error)}</p>}
      {c && (
        <>
          <p>Frozen meetings: {c.frozen_meetings} · reopened after a freeze: {c.reopened_meetings}</p>
          {c.frozen_meetings === 0 && <p className="muted">Only frozen meetings are compared. Freeze a meeting in Ballots and grounding first.</p>}
        </>
      )}
      {compared.map((x, i) => (
        <Section key={x.source} title={x.title} source={x.source} check={x.check} column={x.column} picked={picked?.source === x.source ? picked.itemId : null} onPick={(itemId) => pick(picked?.source === x.source && picked.itemId === itemId, () => setPicked({ source: x.source, itemId }), () => setPicked(null))}
          note={i === 0 && x.source === "npx" && coverage.data ? `N-PX rows ${thousands(coverage.data.rows)} · accepted ${thousands(coverage.data.accepted)} · quarantined ${thousands(coverage.data.quarantined)}` : null} />
      ))}
      {providers.data?.length === 0 && <p className="muted">No provider file loaded.</p>}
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

/** Agreement, the class summary and one row per disagreement of one compared source. */
function Section({ title, source, check, column, picked, onPick, note }: { title: string; source: string; check: CheckResult; column: string; picked: string | null; onPick: (itemId: string) => void; note: string | null }) {
  const b = check.by_class as Record<string, number>;
  return (
    <section aria-label={title}>
      <h2>{title}</h2>
      <p>{check.checked === 0 ? "Agreement –, nothing checked yet" : `Agreement ${pct(check.agreement_pct ?? 0)} %`} · Not checkable: {check.not_checkable}</p>
      {source === "npx" && check.policy_versions.includes(0) && <p className="muted">Compared under guidelines version 0, an illustrative draft.</p>}
      <p className="muted">{CLASSES.map(([k, label]) => `${label} ${b[k] ?? 0}`).join(" · ")} · Open {b.open ?? 0}</p>
      {note && <p className="muted">{note}</p>}
      {check.disagreements.length > 0 && (
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Disagreements, scrolls sideways">
          <table className="pb-table">
            <thead><tr><th>Company</th><th>Item</th><th>{column}</th><th>Policy</th><th>Positions</th><th>Class</th></tr></thead>
            <tbody>
              {check.disagreements.map((d) => (
                <tr key={d.item_id} data-row aria-selected={picked === d.item_id} onClick={() => onPick(d.item_id)}>
                  <td>{d.company_name}</td><td>{d.item_number}</td><td>{d.filed}</td><td>{d.policy}</td><td className="pb-key">{d.issue_ids.join(", ")}</td>
                  <td className="pb-class">
                    {d.class_status === "decided" ? <span>{className(d.class)} · decided by {d.decided_by}</span> : <span className="pb-amber">{d.class_status === "proposed" ? `Proposed: ${className(d.proposed_class)} by ${d.proposed_by}` : "Open"}</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** One disagreement in the panel: the comparison, the class form while it is open (analysts propose a class, an approver other than the proposer decides), and the hash audit. */
function DisagreementPane({ d, source, column }: { d: Disagreement; source: string; column: string }) {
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
      <dl className="pb-compare">
        <div><dt>{column}</dt><dd>{d.filed}</dd></div>
        <div><dt>Policy</dt><dd>{d.policy}</dd></div>
        <div><dt>Positions</dt><dd className="pb-key">{d.issue_ids.join(", ")}</dd></div>
      </dl>
      <div data-box="decision">
        <p>{decided ? `${className(d.class)} · decided by ${d.decided_by}` : pending ? `Proposed: ${className(d.proposed_class)} by ${d.proposed_by}` : "Open: no class yet"}</p>
        {action && !form && !decided && <button type="button" className="secondary" onClick={() => setForm(true)}>{action}</button>}
        {form && !decided && (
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
        )}
      </div>
      <AuditVerify />
    </>
  );
}

/** The hash audit: verify the chain from the panel. */
function AuditVerify() {
  const verify = useMutation({ mutationFn: votesApi.verifyAudit });
  const v = verify.data;
  return (
    <section aria-label="Hash audit">
      <h3>Hash audit</h3>
      <div className="pb-bar2">
        <button type="button" className="secondary" disabled={verify.isPending} onClick={() => verify.mutate()}>Verify chain</button>
        {v && (v.valid ? <span>Valid · {v.events} events · no broken links</span> : <span className="pb-amber">Broken at event {v.broken_event_ids.join(", ")}</span>)}
        {verify.error && <span className="error-text" role="alert">{errorDetail(verify.error)}</span>}
      </div>
    </section>
  );
}

/** The hash-chained audit trail, newest first, and the button that verifies the chain. */
function Audit() {
  const events = useQuery({ queryKey: voteKeys.audit, queryFn: votesApi.auditEvents });
  return (
    <section aria-label="Audit trail">
      <h2>Audit trail, hash-chained</h2>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Audit events, scrolls sideways">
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
