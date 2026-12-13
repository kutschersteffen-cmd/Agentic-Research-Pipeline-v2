import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { runListQuery } from "./sharedQueries";
import { pickRun } from "./runTrace";
import type { RunManifest } from "../types";

export const POLL_MS = 3000;

/** The Argus run a screen shows: the one in the address, else `pickRun` (and the address is replaced with it).
 * The run is the entry of the shared run list, which `useRunBeat` refreshes. */
export function useArgusRun(runId: string | null, screen: "monitor" | "inspector") {
  const navigate = useNavigate();
  const list = useQuery(runListQuery);
  const runs: RunManifest[] = list.data ?? [];
  const picked = runId ? null : pickRun(runs);
  useEffect(() => {
    if (picked) navigate(`/argus/${screen}/${encodeURIComponent(picked.run_id)}`, { replace: true });
  }, [picked, navigate, screen]);
  const run = runId ? runs.find((r) => r.run_id === runId) : undefined;
  return { run, runs, loaded: list.isSuccess, failed: list.isError, refetch: list.refetch };
}
