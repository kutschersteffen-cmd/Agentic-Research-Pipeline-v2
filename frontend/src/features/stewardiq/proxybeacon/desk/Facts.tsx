import { useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { policiesApi } from "../policies";
import { DIRECTION, factName, factText, mainReason, reviewKeys, reviewsApi, type Reviews } from "../reviews";
import { errorDetail, votesApi, type MeetingDetail, type MeetingFact, type MeetingItem } from "../votes";
import { VoteWord } from "../VoteWord";

// The tabs of `Details` (right panel): the facts behind an item and the table of what each source says.

const FEW = 4; // missing facts shown before "Show … more"

export function FactTable({ meetingId, facts, missing, checked, picked, canWrite, onPick, onWrong, onReport }: {
  meetingId: string; facts: MeetingFact[]; missing: string[]; checked: Reviews["fact_checks"]; picked: string | null; canWrite: boolean;
  onPick: (id: string) => void; onWrong: (fact: MeetingFact) => void; onReport: ((key: string) => void) | null;
}) {
  const qc = useQueryClient();
  const [all, setAll] = useState(false);
  const check = useMutation({
    mutationFn: ({ id, verdict }: { id: string; verdict: "right" | "wrong" | null }) => reviewsApi.checkFact(id, verdict),
    onSuccess: () => qc.invalidateQueries({ queryKey: reviewKeys.reviews(meetingId) }),
  });
  const judge = (f: MeetingFact, verdict: "right" | "wrong") => {
    const now = checked[f.fact_id]?.verdict === verdict ? null : verdict;
    onPick(f.fact_id);
    check.mutate({ id: f.fact_id, verdict: now });
    if (now === "wrong") onWrong(f);
  };
  if (facts.length + missing.length === 0) return <p className="pd-quiet">Argus has no facts for this item, and no rule asked for one.</p>;
  return (
    <>
      <table className="pd-table">
        <thead><tr><th>Fact</th><th>Value</th><th className="pd-n">Page</th>{canWrite && <th>Check</th>}</tr></thead>
        <tbody>
          {facts.map((f) => (
            <tr key={f.fact_id} data-row aria-selected={f.fact_id === picked} onClick={() => onPick(f.fact_id)}>
              <td><button type="button" className="pd-pick">{factName(f.fact_key)}</button></td>
              <td>{factText(f)}{!f.grounded && <span className="pd-quiet"> {checked[f.fact_id]?.verdict === "wrong" ? "Not used: marked as wrong" : "Not used: the quote was not confirmed"}</span>}</td>
              <td className="pd-n">{f.page ?? "–"}</td>
              {canWrite && (
                <td className="pd-verdict" onClick={(e) => e.stopPropagation()}>
                  <button type="button" className="secondary" aria-pressed={checked[f.fact_id]?.verdict === "right"} disabled={check.isPending} aria-busy={check.isPending} onClick={() => judge(f, "right")}>Right</button>
                  <button type="button" className="secondary" aria-pressed={checked[f.fact_id]?.verdict === "wrong"} disabled={check.isPending} aria-busy={check.isPending} onClick={() => judge(f, "wrong")}>Wrong</button>
                </td>
              )}
            </tr>
          ))}
          {missing.slice(0, all ? undefined : FEW).map((key) => (
            <tr key={key}>
              <td>{factName(key)}</td>
              <td className="pd-need">Missing</td>
              <td className="pd-n">–</td>
              {canWrite && <td className="pd-verdict">{onReport && <button type="button" className="secondary" aria-label={`Report ${factName(key)}`} onClick={() => onReport(key)}>Report</button>}</td>}
            </tr>
          ))}
        </tbody>
      </table>
      {check.isError && <p className="error-text" role="alert">{errorDetail(check.error)}</p>}
      {missing.length > FEW && !all && <button type="button" className="link-button" onClick={() => setAll(true)}>Show {missing.length - FEW} more missing facts</button>}
    </>
  );
}

export function Sources({ meeting, item, others, hidden, canWrite }: { meeting: MeetingDetail; item: MeetingItem; others: Reviews["others"][string] | undefined; hidden: boolean; canWrite: boolean }) {
  const rec = item.recommendation;
  if (hidden) return <p className="pd-note">Hidden, so that you rate independently. It appears as soon as you save your own rating.</p>;
  if (!rec) return <NotEvaluated meetingId={meeting.meeting_id} canWrite={canWrite} />;
  const reason = mainReason(rec);
  const earlier = Object.entries(others?.earlier ?? {}).sort(([a], [b]) => b.localeCompare(a)).map(([year, vote]) => `${year}: ${DIRECTION[vote] ?? vote}`).join(", ");
  const providers = Object.entries(others?.providers ?? {});
  return (
    <>
      <p className="pd-note">What each source says on this item.{reason && ` Reason: ${reason}.`}</p>
      <table className="pd-table">
        <thead><tr><th>Source</th><th>Recommendation</th><th>Note</th></tr></thead>
        <tbody>
          <tr><td>House policy (active)</td><td><VoteWord direction={rec.policy_direction} /></td><td className="pd-quiet">Version {rec.policy_version}, used for the recommendation</td></tr>
          {providers.map(([name, vote]) => <tr key={name}><td>Voting provider</td><td><VoteWord direction={vote} /></td><td className="pd-quiet">{name}</td></tr>)}
          {providers.length === 0 && <tr><td>Voting provider</td><td className="pd-quiet">No recommendation loaded</td><td>{canWrite && <LoadProvider />}</td></tr>}
          <tr><td>Our vote</td><td><VoteWord direction={others?.own} /></td><td className="pd-quiet">{others?.own ? "Cast in the voting platform." : "No own vote on this item."} {earlier}</td></tr>
        </tbody>
      </table>
          </>
  );
}

/** Loads a voting provider's file; its recommendations then stand on every item they match. */
function LoadProvider() {
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const load = useMutation({ mutationFn: policiesApi.loadProvider, onSuccess: () => qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] }) });
  return (
    <>
      <input
        ref={input} type="file" accept=".csv" className="visually-hidden" aria-label="Provider file" tabIndex={-1}
        onChange={(e) => { const file = e.target.files?.[0]; if (file) load.mutate(file); e.target.value = ""; }}
      />
      <button type="button" className="secondary" disabled={load.isPending} aria-busy={load.isPending} onClick={() => input.current?.click()}>Load provider file</button>
      {load.isSuccess && <span className="pd-quiet pd-line" role="status">{load.data}. This item is not in the file.</span>}
      {load.isError && <span className="error-text pd-line" role="alert">{errorDetail(load.error)}</span>}
    </>
  );
}

/** Facts without a recommendation: the house policy has not looked at the meeting yet. */
export function NotEvaluated({ meetingId, canWrite }: { meetingId: string; canWrite: boolean }) {
  const qc = useQueryClient();
  const evaluate = useMutation({ mutationFn: () => votesApi.evaluate(meetingId), onSuccess: () => qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] }) });
  return (
    <>
      <p className="pd-note">The house policy has not looked at this meeting yet.</p>
      {canWrite && <button type="button" className="secondary" disabled={evaluate.isPending} aria-busy={evaluate.isPending} onClick={() => evaluate.mutate()}>Evaluate the meeting</button>}
      {evaluate.isError && <p className="error-text" role="alert">{errorDetail(evaluate.error)}</p>}
    </>
  );
}
