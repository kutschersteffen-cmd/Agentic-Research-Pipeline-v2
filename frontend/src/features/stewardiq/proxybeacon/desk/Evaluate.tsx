import { useMutation, useQueryClient } from "@tanstack/react-query";
import { errorDetail, votesApi, type MeetingItem } from "../votes";

// What stands above the ballot when a person has to evaluate the meeting (again).

function useEvaluate(meetingId: string) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: () => votesApi.evaluate(meetingId), onSuccess: () => qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] }) });
}

/** The open recommendations an earlier version of the house policy gave: they stay until a person evaluates the meeting again. */
export function EarlierVersion({ items, version, meetingId, canWrite }: { items: MeetingItem[]; version: number; meetingId: string; canWrite: boolean }) {
  const evaluate = useEvaluate(meetingId);
  const old = items.filter(({ recommendation: r }) => r && (r.status === "evaluated" || r.status === "refer") && r.policy_version !== version).length;
  if (old === 0) return null;
  return (
    <div className="pd-note" role="status">
      <p>{old === 1 ? "1 recommendation comes" : `${old} recommendations come`} from an earlier version of the house policy.</p>
      {canWrite && <button type="button" className="secondary" disabled={evaluate.isPending} aria-busy={evaluate.isPending} onClick={() => evaluate.mutate()}>Evaluate again</button>}
      {evaluate.isError && <p className="error-text" role="alert">{errorDetail(evaluate.error)}</p>}
    </div>
  );
}

/** The house policy looks at a whole meeting at once, so the button stands once above the items, not on each of them. */
export function Unevaluated({ open, all, meetingId, canWrite }: { open: number; all: number; meetingId: string; canWrite: boolean }) {
  const evaluate = useEvaluate(meetingId);
  if (open === 0) return null;
  return (
    <div className="pd-note" role="status">
      <p>{open === all ? "The house policy has not looked at this meeting yet." : `The house policy has not looked at ${open} of ${all} items yet.`}</p>
      {canWrite && <button type="button" className="secondary" disabled={evaluate.isPending} aria-busy={evaluate.isPending} onClick={() => evaluate.mutate()}>Evaluate the meeting</button>}
      {evaluate.isError && <p className="error-text" role="alert">{errorDetail(evaluate.error)}</p>}
    </div>
  );
}
