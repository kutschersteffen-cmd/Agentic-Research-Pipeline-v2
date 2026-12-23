import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { RunManifest } from "../types";
import { queryKeys } from "./queryClient";

/** Stops a running run. The companies being read finish first, so `stopping` holds until the run has ended. */
export function useStopRun(run: RunManifest | null | undefined) {
  const queryClient = useQueryClient();
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");
  async function stop() {
    if (!run) return;
    setAsking(true);
    setError("");
    try {
      await api.cancelRun(run.run_id);
      await queryClient.invalidateQueries({ queryKey: queryKeys.allRuns });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setAsking(false);
    }
  }
  return { stopping: asking || !!run?.cancel_requested, error, stop };
}
