// Theme Builder, result first (spec rd-lab-target-state D5, D7): the step bar's states and the counts the chips filter by.

export type StepState = "done" | "active" | "open";
type Verdict = "include" | "exclude" | "uncertain";
type ChipKey = "needs" | "exposed" | "excluded" | "all";

export const THEME_STEPS = ["Spot", "Define", "Match", "Review", "Report"] as const;

interface StateInput {
  taxonomyActivities: number;
  runId: string | null;
  manifestStatus: string | null;
  results: { verdict: string; flagged_for_review: boolean }[];
}

/** The five steps' states, from the page state alone: Spot, Define, Match, Review, Report. */
export function stepStates({ taxonomyActivities, runId, manifestStatus, results }: StateInput): StepState[] {
  const defined: StepState = taxonomyActivities > 0 ? "done" : "open";
  const running = manifestStatus === "pending" || manifestStatus === "running";
  const matched = manifestStatus === "completed" || manifestStatus === "partially_completed";
  const match: StepState = !runId ? "open" : matched ? "done" : running ? "active" : "open";
  const waiting = results.some((r) => r.flagged_for_review || r.verdict === "uncertain");
  const review: StepState = results.length === 0 ? "open" : waiting ? "active" : "done";
  return [defined, defined, match, review, "open"];
}

/** The step marked `aria-current`: the first active one, else the first open one, else the last. */
export function currentStep(states: StepState[]): number {
  const active = states.indexOf("active");
  if (active >= 0) return active;
  const open = states.indexOf("open");
  return open >= 0 ? open : states.length - 1;
}

type Row = { company_id: string; verdict: string; flagged_for_review: boolean };
const RANK: Record<string, number> = { include: 3, uncertain: 2, exclude: 1 };

/** A company's strongest verdict over its rows: include, then uncertain, then exclude. */
function strongest(results: Row[]): Map<string, Verdict> {
  const best = new Map<string, Verdict>();
  for (const r of results) {
    const have = best.get(r.company_id);
    if (!have || (RANK[r.verdict] ?? 0) > (RANK[have] ?? 0)) best.set(r.company_id, r.verdict as Verdict);
  }
  return best;
}

/** "29 screened · 9 exposed · 17 excluded · 3 uncertain": every company counts once, by its strongest verdict. */
export function resultCounts(results: Row[]) {
  const counts = { screened: 0, exposed: 0, excluded: 0, uncertain: 0 };
  for (const verdict of strongest(results).values()) {
    counts.screened += 1;
    if (verdict === "include") counts.exposed += 1;
    else if (verdict === "exclude") counts.excluded += 1;
    else counts.uncertain += 1;
  }
  return counts;
}

function needsMe(results: Row[]): Set<string> {
  return new Set(results.filter((r) => r.flagged_for_review || r.verdict === "uncertain").map((r) => r.company_id));
}

/** The rows a chip shows: all rows of the companies it counts. `All` is every row. */
export function chipRows<T extends Row>(results: T[], chip: ChipKey): T[] {
  if (chip === "all") return results;
  if (chip === "needs") {
    const needed = needsMe(results);
    return results.filter((r) => needed.has(r.company_id));
  }
  const best = strongest(results);
  const want: Verdict = chip === "exposed" ? "include" : "exclude";
  return results.filter((r) => best.get(r.company_id) === want);
}

/** The number on a chip: companies for the first three, rows for `All`. */
export function chipCount(results: Row[], chip: ChipKey): number {
  if (chip === "all") return results.length;
  if (chip === "needs") return needsMe(results).size;
  const counts = resultCounts(results);
  return chip === "exposed" ? counts.exposed : counts.excluded;
}
