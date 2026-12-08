import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { CompanyMatch, RunManifest } from "../types";
import { latestThemeRun } from "./radar";
import { countsText, resultCounts } from "./themeSteps";

/** The counts of the newest finished theme run as the Theme Builder shows them: the same rows through `resultCounts`. */
export function useUniverse(runs: RunManifest[] | null): { run: RunManifest; text: string } | null {
  const run = latestThemeRun(runs);
  const results = useQuery({
    queryKey: ["theme-results", run?.run_id],
    queryFn: async () => ((await api.getThemeResults(run!.run_id)) as { results: CompanyMatch[] }).results,
    enabled: run !== null,
  });
  return run && results.data ? { run, text: countsText(resultCounts(results.data)) } : null;
}
