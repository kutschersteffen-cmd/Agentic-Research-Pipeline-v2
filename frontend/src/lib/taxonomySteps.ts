import type { Taxonomy } from "../types";

export type StepId = "activities" | "graph" | "ratify" | "schema";
export type StepState = "done" | "open" | "locked";
export interface Step {
  id: StepId;
  number: 1 | 2 | 3 | 4;
  title: string;
  line: string;
  state: StepState;
}
export interface StepsInput {
  /** Every version of one taxonomy, any order. */
  versions: Taxonomy[];
  /** The graph of the latest version; null = no graph. */
  graph: { nodes: { status: string }[]; edges: { status: string }[]; entries?: { status: string }[] } | null;
  /** The schema of the newest ratified version; null = not generated; undefined = no ratified version or not loaded. */
  schema: { release_flag: boolean } | null | undefined;
}

/** The four steps of a theme (spec rd-lab-stepper): activities, graph, ratify, schema. */
export function taxonomySteps({ versions, graph, schema }: StepsInput): { steps: Step[]; current: StepId } {
  const latest = versions.reduce((a, b) => (b.version > a.version ? b : a));
  const ratified = versions.filter((v) => v.status === "ratified").reduce<Taxonomy | null>((a, b) => (!a || b.version > a.version ? b : a), null);
  const open = graph ? [...graph.nodes, ...graph.edges, ...(graph.entries ?? [])].filter((x) => x.status === "proposed").length : 0;
  const isRatified = latest.status === "ratified";
  const count = latest.theme.activities.length;

  const graphLine = graph ? `${graph.nodes.length} nodes · ${open} open` : isRatified ? "No graph" : "No graph yet";
  const schemaSuffix = schema === null ? "Not generated" : schema === undefined ? "…" : schema.release_flag ? "Released" : "Not released";

  const steps: Step[] = [
    {
      id: "activities", number: 1, title: "Activities",
      line: `${count === 1 ? "1 activity" : `${count} activities`} · v${latest.version} ${latest.status}`,
      state: count >= 1 ? "done" : "open",
    },
    {
      id: "graph", number: 2, title: "Graph", line: graphLine,
      state: isRatified || (graph && open === 0) ? "done" : "open",
    },
    {
      id: "ratify", number: 3, title: "Ratify",
      line: isRatified
        ? `Ratified by ${latest.ratified_by} on ${(latest.ratified_at ?? "").slice(0, 10)}`
        : open > 0 ? "Waiting for step 2" : "Ready to ratify",
      state: isRatified ? "done" : open > 0 ? "locked" : "open",
    },
    {
      id: "schema", number: 4, title: "Schema",
      line: ratified ? `v${ratified.version} · ${schemaSuffix}` : "After ratifying",
      state: !ratified ? "locked" : schema?.release_flag ? "done" : "open",
    },
  ];
  return { steps, current: (steps.find((s) => s.state !== "done") ?? steps[3]).id };
}
