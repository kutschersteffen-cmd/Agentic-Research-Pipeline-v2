import { taxonomySteps, type StepId, type StepsInput } from "./taxonomySteps.ts";
import type { DotStep } from "../components/workbench/DotStepper.tsx";

// The Theme Lab flows of spec research-workbench, slice 6: the New theme steps and the selection a Theme Lab page shows in the panel.

/** The five steps of New theme, in order. `Describe` is `#/rdLab/new` for a theme not yet drafted; for a draft each step is
 * `#/taxonomy/theme/<id>/<route>`. Today's `activities` and `graph` steps are one here. */
export const FLOW_STEPS = [
  { id: "describe", label: "Describe" },
  { id: "activities", label: "Activities and value chain" },
  { id: "topics", label: "Material topics" },
  { id: "ratify", label: "Check and send" },
  { id: "schema", label: "Extraction schema" },
] as const;
export type FlowStep = (typeof FLOW_STEPS)[number]["id"];

/** The route's `<step>` as one of the five (the graph is part of the second), else the second. */
export const flowStepOf = (step: string | undefined): FlowStep =>
  FLOW_STEPS.find((s) => s.id === step)?.id ?? (step === "graph" ? "activities" : "activities");

export const flowHref = (taxonomyId: string, step: FlowStep) => `#/taxonomy/theme/${encodeURIComponent(taxonomyId)}/${step}`;

/** The dot stepper of one drafted theme: the step shown is `now`, finished ones `done`, the rest `wait`. Material topics have no data yet and never finish. */
export function themeFlowSteps(taxonomyId: string, shown: FlowStep, input: StepsInput): DotStep[] {
  const { steps } = taxonomySteps(input);
  const done = (id: StepId) => steps.find((s) => s.id === id)?.state === "done";
  const finished: Record<FlowStep, boolean> = { describe: true, activities: done("activities") && done("graph"), topics: false, ratify: done("ratify"), schema: done("schema") };
  return FLOW_STEPS.map((s) => ({ label: s.label, href: flowHref(taxonomyId, s.id), state: s.id === shown ? "now" : finished[s.id] ? "done" : "wait" }));
}

/** The stepper before a theme is drafted: only `Describe`, the step shown. */
export const describeSteps = (): DotStep[] => FLOW_STEPS.map((s, i) => ({ label: s.label, state: i === 0 ? "now" : "wait" }));

/** What Theme Lab's page shows in the panel, named by the address: `#/rdLab?theme=<taxonomy id>` or `?candidate=<radar id>`. */
export type LabSelection = { kind: "theme" | "candidate"; id: string } | null;

export function labSelection(search: string): LabSelection {
  const q = new URLSearchParams(search);
  const theme = q.get("theme");
  if (theme) return { kind: "theme", id: theme };
  const candidate = q.get("candidate");
  return candidate ? { kind: "candidate", id: candidate } : null;
}

export const labHref = (kind: "theme" | "candidate", id: string) => `#/rdLab?${kind}=${encodeURIComponent(id)}`;
