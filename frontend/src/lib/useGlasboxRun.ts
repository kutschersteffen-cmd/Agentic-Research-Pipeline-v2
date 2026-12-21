import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
import { latestRun } from "./themeLab";
import { errorDetail } from "./themeLayers";
import { useThemeRuns } from "./useThemeLabData";

// Theme Lab's Glasbox: the status of one run and, when the run stored stage events, how far its companies are
// (spec theme-lab-real-data, slice 3).

export const GLASBOX_RUN_STAGES = [
  { id: "read", label: "Read" },
  { id: "find", label: "Find" },
  { id: "extract", label: "Extract" },
  { id: "check", label: "Check" },
  { id: "combine", label: "Combine" },
] as const;

interface GlasboxCompany {
  id: string;
  name: string;
  /** Status of each stage, `read` to `combine`. */
  stages: string[];
}

export interface GlasboxRun {
  status: "none" | "loading" | "error" | "ready";
  error: string | null;
  runId: string | null;
  runStatus: string;
  companyCount: number | null;
  failedCount: number;
  /** Companies per stage that finished it; `null` when the run has no stage rows. */
  stageCounts: number[] | null;
  companies: GlasboxCompany[];
}

const TERMINAL = ["completed", "failed", "cancelled"];
const poll = (q: { state: { data?: unknown } }) =>
  TERMINAL.includes((q.state.data as { status?: string } | undefined)?.status ?? "") ? false : 3000;

/** The run just started from Step 3, else the newest run of the theme, whatever its status. */
export function useGlasboxRun(taxonomyId: string | undefined, startedRunId: string | null): GlasboxRun {
  const runsQ = useThemeRuns();
  const runId = startedRunId ?? (taxonomyId && runsQ.data ? latestRun(runsQ.data, taxonomyId)?.run_id : null) ?? null;
  const manifestQ = useQuery({
    queryKey: ["rd-lab-live-run", runId],
    enabled: Boolean(runId),
    queryFn: () => api.getRun(runId!) as Promise<{ status?: string; company_count?: number; failed_count?: number }>,
    refetchInterval: poll,
  });
  const progressQ = useQuery({
    queryKey: ["rd-lab-run-progress", runId],
    enabled: Boolean(runId),
    queryFn: async () => unwrap(await typedApi.GET("/api/runs/{run_id}/progress", { params: { path: { run_id: runId! } } })),
    refetchInterval: () => (TERMINAL.includes(manifestQ.data?.status ?? "") ? false : 3000),
  });
  const failed = [runsQ, manifestQ, progressQ].find((q) => q.isError);
  const rows = progressQ.data?.companies ?? [];
  const done = (stage: string, c: (typeof rows)[number]) => c.stages[stage]?.status === "done";
  const touched = rows.some((c) => GLASBOX_RUN_STAGES.some((s) => (c.stages[s.id]?.status ?? "not_reached") !== "not_reached"));
  // The endpoint lists every stored company, and fills the stages in when a run has no stage events: all `not_reached`
  // while it runs, all `done` once it completed. Neither is stage detail.
  const filled = manifestQ.data?.status === "completed" && rows.every((c) => GLASBOX_RUN_STAGES.every((s) => done(s.id, c)));
  const hasDetail = touched && !filled;
  const status = failed ? "error" : !runId ? (runsQ.isPending ? "loading" : "none") : manifestQ.data ? "ready" : "loading";
  return {
    status,
    error: failed ? errorDetail(failed.error) : null,
    runId,
    runStatus: manifestQ.data?.status ?? "running",
    companyCount: manifestQ.data?.company_count ?? null,
    failedCount: manifestQ.data?.failed_count ?? 0,
    stageCounts: hasDetail ? GLASBOX_RUN_STAGES.map((s) => rows.filter((c) => done(s.id, c)).length) : null,
    companies: !hasDetail ? [] : rows.map((c) => ({ id: c.company_id, name: c.name, stages: GLASBOX_RUN_STAGES.map((s) => c.stages[s.id]?.status ?? "not_reached") })),
  };
}
