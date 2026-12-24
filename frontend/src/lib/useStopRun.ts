import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { RunManifest } from "../types";
import { queryKeys } from "./queryClient";
import { apiMessage } from "./apiError";

/** Stops a running run. That takes a few seconds, so `stopping` holds until the run has ended. */
export function useStopRun(run: RunManifest | null | undefined) {
  const queryClient = useQueryClient();
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<{ runId: string; message: string } | null>(null);
  async function stop() {
    if (!run) return;
    setAsking(true);
    setError(null);
    try {
      await api.cancelRun(run.run_id);
      await queryClient.invalidateQueries({ queryKey: queryKeys.allRuns });
    } catch (e) {
      setError({ runId: run.run_id, message: apiMessage(e) });
    } finally {
      setAsking(false);
    }
  }
  return { stopping: asking || !!run?.cancel_requested, error: error?.runId === run?.run_id ? error?.message : undefined, stop };
}
