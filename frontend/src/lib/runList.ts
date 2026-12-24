import { useEffect, useRef } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { projectKeys } from "./argusProjects";
import type { RunManifest } from "../types";
import { holdBeat, pollAfter } from "./poll";
import { queryKeys } from "./queryClient";
import { useToken } from "./reviewer";
import { isActive } from "./runTrace";
import { runListQuery } from "./sharedQueries";

/** The one place that schedules the run list (spec frontend-polling): 3 s after the last fetch settled while a run is
 * live, else 15 s, paused while the tab is hidden. Any fetch of the list restarts the wait. Mounted once, in `AppEntry`. */
export function useRunBeat() {
  const queryClient = useQueryClient();
  const list = useQuery(runListQuery);
  const ms = list.data?.some(isActive) ? 3000 : 15000;
  const refetch = () => queryClient.refetchQueries({ queryKey: queryKeys.allRuns, exact: true }, { cancelRefetch: false });
  useEffect(() => {
    if (list.fetchStatus !== "idle") return;
    return pollAfter(() => void refetch(), ms);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [list.fetchStatus, list.dataUpdatedAt, list.errorUpdatedAt, ms]); // a fetch that settles within one render still restarts the wait

  // A run that stopped being live: its trace is final now, so a page opened later reads it again once.
  const live = useRef(new Set<string>());
  useEffect(() => {
    const now = new Set((list.data ?? []).filter(isActive).map((r) => r.run_id));
    for (const id of live.current) {
      if (now.has(id)) continue;
      void queryClient.invalidateQueries({ queryKey: ["run", id] });
      void queryClient.invalidateQueries({ queryKey: queryKeys.reviewSummary }); // what it sent to review is open now
      void queryClient.invalidateQueries({ queryKey: projectKeys.all }); // its values count in the project it belongs to
    }
    live.current = now;
  }, [list.data, queryClient]);

  // Signing in (or switching user) answers a 401 at once instead of waiting for Retry.
  const [token] = useToken();
  const lastToken = useRef(token);
  useEffect(() => {
    if (lastToken.current === token) return;
    lastToken.current = token;
    void refetch();
    void queryClient.invalidateQueries({ queryKey: queryKeys.inbox });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);
}

/** A run's progress, shared by every component that shows it; one 3 s beat per run while it is live. */
export function useRunProgress(run: RunManifest) {
  const queryClient = useQueryClient();
  const id = run.run_id;
  const live = isActive(run);
  useEffect(() => {
    if (!live) return;
    const key = queryKeys.runProgress(id);
    return holdBeat(`progress/${id}`, 3000, () => queryClient.refetchQueries({ queryKey: key, exact: true }, { cancelRefetch: false }));
  }, [live, id, queryClient]);
  return useQuery({ queryKey: queryKeys.runProgress(id), queryFn: () => api.getRunProgress(id), staleTime: Infinity });
}
