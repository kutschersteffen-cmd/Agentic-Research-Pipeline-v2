import type { FolderLine, FolderView, Shown, Step } from "./contents.ts";

/** The seven steps in order, with the name on the screen. */
export const STEPS: [Step, string][] = [
  ["question", "Question"], ["sources", "Sources"], ["findings", "Findings"], ["assumptions", "Assumptions"], ["calculation", "Calculation"], ["check", "Check"], ["report", "Report"],
];
export const stepName = (step: Step): string => STEPS.find(([id]) => id === step)![1];
export const isStep = (text: string | undefined): text is Step => STEPS.some(([id]) => id === text);

const ROOT = "#/research";
export const folderHref = (folderId: string, step?: Shown): string => `${ROOT}/${encodeURIComponent(folderId)}${step ? `/${step}` : ""}`;

/** How a problem of the check starts that a person may overrule; a value that differs is none. */
export const OBJECTION = "Objection: ";

export type Tone = "good" | "warn" | "bad" | "run";
const WATCHED: Partial<Record<NonNullable<FolderLine["watch_phase"]>, { text: string; tone: Tone; needsYou: boolean }>> = {
  running: { text: "Reads new reports", tone: "run", needsYou: false }, decide: { text: "Decide on the thesis", tone: "warn", needsYou: true },
  unread: { text: "New report", tone: "warn", needsYou: true }, failed: { text: "Reading stopped", tone: "bad", needsYou: true }, holds: { text: "Watched", tone: "good", needsYou: false },
};
/** What a folder says in the list. `needsYou`: it does not go on without a person. */
export function folderState(folder: FolderLine): { text: string; tone?: Tone; needsYou: boolean } {
  const { run, next_step: step, next_state: state } = folder;
  if (run?.state === "running") return { text: `Agent works${run.step ? `: ${stepName(run.step).toLowerCase()}` : ""}`, tone: "run", needsYou: false };
  const watched = step === null && folder.watch_phase && WATCHED[folder.watch_phase];
  if (watched) return watched;
  if (step === null) return { text: "Complete", tone: "good", needsYou: false };
  if (state === "to_approve") return { text: `Approve ${stepName(step).toLowerCase()}`, tone: "warn", needsYou: true };
  if (state === "problem") return { text: "Check found something", tone: "warn", needsYou: true };
  if (run?.state === "failed") return { text: "Stopped", tone: "bad", needsYou: true };
  return { text: step === "question" ? "Question missing" : `Next: ${stepName(step).toLowerCase()}`, needsYou: false };
}
export const needYou = (folders: FolderLine[]): number => folders.filter((f) => folderState(f).needsYou).length;

export type Dot = "idle" | "done" | "run" | "warn" | "fail";
/** A step's dot in the left pane and what it means. */
export function stepDot(folder: FolderView, step: Step): [Dot, string] {
  const { state } = folder.steps.find((s) => s.step === step)!;
  if (folder.run?.state === "running" && folder.run.step === step) return ["run", "agent works"];
  if (state === "done") return ["done", "done"];
  if (state === "to_approve") return ["warn", "waits for approval"];
  if (state === "problem") return ["warn", "needs a look"];
  if (folder.run?.state === "failed" && folder.next_step === step) return ["fail", "stopped"];
  return state === "outdated" ? ["idle", "outdated"] : ["idle", "not started"];
}

/** The watch's dot in the left pane and what it means. */
export function watchDot({ next_step: step, watch_phase: phase }: FolderView): [Dot, string] {
  if (phase === "running") return ["run", "agent works"];
  if (step !== null || !phase || phase === "outdated") return ["idle", "not started"];
  if (phase === "failed") return ["fail", "stopped"];
  if (phase === "decide" || phase === "unread") return ["warn", "needs a look"];
  return ["done", phase === "ended" ? "ended" : "nothing to decide"];
}

/** What a folder opens on: where the agent works or stopped, else the watch, else the report. */
export const currentStep = (folder: FolderView): Shown =>
  (folder.run?.state === "running" && folder.run.step) || folder.next_step || (folder.watch_phase && folder.watch_phase !== "outdated" ? "watch" : "report");

/** 1,234 or 12.3; `signed` puts a plus before a gain. A minus is a real minus sign. */
export function num(value: number, { digits = Math.abs(value) >= 100 ? 0 : 1, signed = false } = {}): string {
  const text = Math.abs(value).toLocaleString("en-US", { maximumFractionDigits: digits });
  if (!/[1-9]/.test(text)) return "0";
  return `${value < 0 ? "−" : signed ? "+" : ""}${text}`;
}
export const pct = (value: number): string => `${num(value, { digits: 1, signed: true })} %`;

const LINES: Record<string, string> = {
  price: "Selling price", volume: "Volume", material_cost: "Material cost", energy_cost: "Energy cost", other_cost: "Other cost", capex: "Capital expenditure",
  working_capital: "Working capital", tax_rate: "Tax rate", wacc: "Cost of capital",
};
export const lineName = (line: string): string => LINES[line] ?? line;

/** "3, 3, 2" as numbers; null when a part is no number or there is none. */
export function numbers(text: string): number[] | null {
  const parts = text.split(/[,;\s]+/).filter(Boolean).map(Number);
  return parts.length && parts.every(Number.isFinite) ? parts : null;
}

/** The part of `text` around `quote`, split so that the quote can be marked; null when it does not stand there word for word. */
export function around(text: string, quote: string, reach = 700): [string, string, string] | null {
  const flat = text.replace(/\s+/g, " "), wanted = quote.replace(/\s+/g, " ").trim();
  const at = flat.toLowerCase().indexOf(wanted.toLowerCase());
  if (at < 0) return null;
  const end = at + wanted.length;
  return [`${at > reach ? "…" : ""}${flat.slice(Math.max(0, at - reach), at)}`, flat.slice(at, end), `${flat.slice(end, end + reach)}${flat.length > end + reach ? "…" : ""}`];
}
/** The agent signs a step as "agent (model)"; anything else is a person. */
export const byHand = (savedBy: string) => !savedBy.startsWith("agent (");
