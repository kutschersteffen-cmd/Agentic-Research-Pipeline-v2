import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { Me } from "../../../lib/reviewKeys";
import { queryKeys } from "../../../lib/queryClient";
import { actionsFor, benchmarkText, decisionReason, entryKey, errorDetail, isCompanyNumber, notChecked, outsidePilot, positions, votesApi, type MeetingDetail, type MeetingItem, type Recommendation } from "./votes";

const DIRECTIONS = ["for", "against", "abstain", "withhold"];
const MIN_REASON = 20;
const OUTCOME_WORD: Record<string, string> = {
  fired: "Fired", passed: "Passed", missing: "Missing fact", skipped: "Skipped", not_applicable: "Not applicable", excepted: "Lifted by an exception", undisclosed: "Not disclosed",
};

/** An item's detail, in the panel's Item tab: the trace, the benchmarks of the facts it used, the audit line and the sign-off actions. */
export function ItemDetail({ item, meeting, me, frozen, pickedFact, onPickFact }: {
  item: MeetingItem;
  meeting: MeetingDetail;
  me: Me | null;
  frozen: boolean;
  pickedFact: string | null;
  onPickFact: (factId: string) => void;
}) {
  const rec = item.recommendation;
  if (!rec) return <div className="pb-detail"><p className="muted">Not evaluated yet. Evaluate the meeting to see the trace.</p><div className="pb-actions" data-box="decision"><p className="muted">Nothing to decide until the meeting is evaluated.</p></div></div>;
  const facts = new Map(meeting.facts.map((f) => [f.fact_id, f]));
  const used = [...new Set(positions(rec).flatMap((t) => t.fact_ids))].map((id) => facts.get(id)).filter((f) => f !== undefined);
  const benchmarked = used.filter((f) => isCompanyNumber(f) && f.grounded);
  const left = notChecked(rec);
  return (
    <div className="pb-detail">
      {rec.policy_version === 0 && <p className="pb-note">Guidelines version 0 is an illustrative draft, not an approved house policy.</p>}
      {outsidePilot(rec) && <p className="pb-note">Outside the pilot: a specialist decides (override, then approve).</p>}
      {frozen && <p className="pb-note">Frozen: policy result fixed</p>}
      <table className="pb-trace">
        <thead><tr><th>Position</th><th>Outcome</th><th>Why</th><th>Facts</th></tr></thead>
        <tbody>
          {positions(rec).filter((t) => t.outcome !== "not_checked").map((t) => (
            <tr key={entryKey(t)}>
              <td>{entryKey(t)}</td>
              <td className={t.outcome === "missing" ? "pb-amber" : undefined}>{OUTCOME_WORD[t.outcome] ?? t.outcome}</td>
              <td>{t.reason}</td>
              <td>
                {t.fact_ids.map((id) => facts.get(id)).filter((f) => f !== undefined).map((f) => (
                  <button key={f.fact_id} type="button" className="pb-fact" aria-pressed={pickedFact === f.fact_id} onClick={() => onPickFact(f.fact_id)}>
                    {f.fact_key}
                  </button>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {decisionReason(rec) && <p className="muted">Decision: {decisionReason(rec)}</p>}
      {left.length > 0 && <p className="muted">Not checked automatically: {left.join(", ")}</p>}
      {benchmarked.map((f) => (
        <p key={f.fact_id} className="pb-bench"><span className="pb-key">{f.fact_key}</span> {benchmarkText(f)}</p>
      ))}
      {rec.override_reason && <p className="muted">Override reason: {rec.override_reason}</p>}
      <p className="muted">{auditLine(rec)}</p>
      <Actions rec={rec} me={me} />
    </div>
  );
}

/** "Evaluated by <id> · Override by <id> · Approved by <id>". */
function auditLine(r: Recommendation): string {
  return [`Evaluated by ${r.evaluated_by}`, r.override_by && `Override by ${r.override_by}`, r.approved_by && `Approved by ${r.approved_by}`].filter(Boolean).join(" · ");
}

function Actions({ rec, me }: { rec: Recommendation; me: Me | null }) {
  const qc = useQueryClient();
  const can = actionsFor(rec, me);
  const [form, setForm] = useState(false);
  const [direction, setDirection] = useState("against");
  const [reason, setReason] = useState("");
  const done = () => {
    setForm(false);
    setReason("");
    void qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] });
    void qc.invalidateQueries({ queryKey: queryKeys.waiting });
  };
  const approve = useMutation({ mutationFn: () => votesApi.approve(rec.rec_id), onSuccess: done });
  const reject = useMutation({ mutationFn: () => votesApi.rejectOverride(rec.rec_id), onSuccess: done });
  const override = useMutation({ mutationFn: () => votesApi.override(rec.rec_id, direction, reason.trim()), onSuccess: done });
  const failed = approve.error ?? reject.error ?? override.error;
  const busy = approve.isPending || reject.isPending || override.isPending;
  const none = !can.approve && !can.reject && !can.override && !can.note;
  return (
    <div className="pb-actions" data-box="decision">
      {none && <p className="muted">No decision is open on this item for you.</p>}
      <div className="pb-buttons">
        {can.approve && <button type="button" disabled={busy} onClick={() => approve.mutate()}>Approve</button>}
        {can.reject && <button type="button" className="secondary" disabled={busy} onClick={() => reject.mutate()}>Reject override</button>}
        {can.override && <button type="button" className="secondary" aria-expanded={form} onClick={() => setForm(!form)}>Override</button>}
        {can.note && <span className="muted">{can.note}</span>}
      </div>
      {form && (
        <div className="pb-override">
          <label>Direction
            <select value={direction} onChange={(e) => setDirection(e.target.value)}>
              {DIRECTIONS.map((d) => <option key={d}>{d}</option>)}
            </select>
          </label>
          <label>Reason (at least {MIN_REASON} characters)
            <textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
          </label>
          <button type="button" disabled={busy || reason.trim().length < MIN_REASON} onClick={() => override.mutate()}>Request override</button>
        </div>
      )}
      {failed && <p className="error-text" role="alert">{errorDetail(failed)}</p>}
    </div>
  );
}
