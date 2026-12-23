import { useEffect, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { queryKeys } from "../../../lib/queryClient";
import { errorDetail, IN_FLIGHT, voteKeys, votesApi, type MeetingDetail } from "./votes";

/** "Find missing facts": the search of the meeting's other filings, and what the last one gave. */
export function GapSearch({ meeting, canWrite, label, unread }: { meeting: MeetingDetail; canWrite: boolean; label: (factKey: string) => string; unread: string }) {
  const qc = useQueryClient();
  const id = meeting.meeting_id;
  const log = useQuery({
    queryKey: voteKeys.gaps(id), queryFn: () => votesApi.gaps(id),
    refetchInterval: (q) => (q.state.data && IN_FLIGHT.includes(q.state.data.status ?? "") ? 2000 : false),
  });
  const start = useMutation({ mutationFn: () => votesApi.findGaps(id), onSuccess: () => qc.invalidateQueries({ queryKey: voteKeys.gaps(id) }) });
  const status = log.data?.status ?? null;
  const last = useRef(status);
  useEffect(() => {  // a search that ends has evaluated the meeting again: show the new recommendations
    if (last.current != null && IN_FLIGHT.includes(last.current) && status != null && !IN_FLIGHT.includes(status)) {
      void qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] });
      void qc.invalidateQueries({ queryKey: queryKeys.waiting });
    }
    last.current = status;
  }, [status, qc]);
  const frozen = meeting.frozen_at != null;
  const going = status != null && IN_FLIGHT.includes(status);
  if (frozen && status == null) return null;
  const results = log.data?.results ?? [];
  const keys = (s: string) => results.filter((r) => r.status === s).map((r) => (r.director ? `${label(r.fact_key)} (${r.director})` : label(r.fact_key)));
  const lines = [["found", "Found"], ["not_found", "Not disclosed"], ["error", unread]] as const;
  const counts = lines.flatMap(([s, label]) => (keys(s).length ? [`${keys(s).length} ${label.toLowerCase()}`] : []));
  return (
    <div className="pb-bar2" aria-label="Missing facts">
      {canWrite && !frozen && <button type="button" className="secondary" disabled={going || start.isPending} aria-busy={going || start.isPending} onClick={() => start.mutate()}>Find missing facts</button>}
      {going && <span role="status" className="muted loading">Searching the other filings …</span>}
      {status === "failed" && <span role="alert" className="error-text">Search failed: {log.data?.error ?? "unknown reason"}</span>}
      {status === "done" && (
        <details>
          <summary role="status" className="muted">{["Search done", ...counts].join(" · ")}</summary>
          <ul className="muted">
            {lines.filter(([s]) => keys(s).length).map(([s, label]) => <li key={s}>{label}: {keys(s).join(", ")}</li>)}
          </ul>
        </details>
      )}
      {start.isError && <p className="error-text" role="alert">{errorDetail(start.error)}</p>}
    </div>
  );
}
