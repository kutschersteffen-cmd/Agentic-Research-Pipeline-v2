import type { ReviewableRunKind, RunManifest } from "../types";
import { GAP } from "./gap.ts";

// Shared by the Dashboard and the start page, so a run reads the same in both.
export const ACTIVE_STATUSES = new Set(["running", "pending"]);

// Run types whose flagged items go to the Review Queue.
export const REVIEWABLE_RUN_TYPES: ReadonlySet<string> = new Set<ReviewableRunKind>(["theme", "extraction", "identity", "transition_plan", "transition_barrier_derivation", "discovery"]);

// Run types the backend can resume, and the statuses a resume applies to.
export const RESUMABLE_RUN_TYPES: ReadonlySet<string> = new Set([
  "theme",
  "extraction",
  "identity",
  "discovery",
  "xbrl_fetch",
]);
/** The kind Decision Studio and the process map file a run under: a transition-plan preset run is an extraction run on the preset schema. */
export const decisionRunType = (r: RunManifest): string =>
  r.run_type === "extraction" && r.params?.schema_id === "transition_plan_indicators" ? "transition_plan" : r.run_type;

const RESUMABLE_STATUSES = new Set(["failed", "partially_completed", "cancelled"]);

export const canResumeRun = (runType: string, status: string): boolean =>
  RESUMABLE_RUN_TYPES.has(runType) && RESUMABLE_STATUSES.has(status);

/** Statuses whose Run History row opens a failure-details panel. */
export const hasFailureDetails = (status: string): boolean => status === "failed" || status === "partially_completed";

/** Failed or partially completed runs the backend can resume, in input order. */
export const resumableFailedRuns = (runs: RunManifest[]): RunManifest[] =>
  runs.filter((r) => hasFailureDetails(r.status) && canResumeRun(r.run_type, r.status));

/** The line shown after a "Resume all failed" pass. */
export const resumeSummary = (total: number, refused: { runId: string; message: string }[]): string =>
  `Resumed ${total - refused.length} of ${total}.` +
  (refused.length ? ` Refused: ${refused.map((f) => `${f.runId}: ${f.message}`).join("; ")}` : "");

/** Company errors a failure-details panel lists before it says "and N more". */
export const COMPANY_ERRORS_SHOWN = 50;

export const RUN_TYPE_LABEL: Record<string, string> = {
  theme: "Thematic universe",
  extraction: "Data extraction",
  discovery: "Document discovery",
  transition_plan: "Transition plan assessment",
  transition_barrier_refresh: "Transition barrier source refresh",
  transition_barrier_derivation: "Transition barrier derivation",
  taxonomy_research: "Taxonomy Researcher",
  calibration: "Calibration Agent",
  identity: "Identity resolution",
  emerging_themes: "Emerging themes",
  rfp: "RFP answers",
  report_draft: "Report draft",
  presentation: "Presentation",
  refine: "Change to a document",
  authority_taxonomy: "Taxonomy from official sources",
};

/** A run's timestamp as tables show it: date and minute, no seconds. */
// Fixed, not toLocaleDateString: en-GB writes "Sept" in current ICU, and the default locale writes 11/29/2026.
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** The one date format on screen, in local time: "29 Nov 2026". An unreadable value comes back as given. */
export function dateText(iso: string | number | Date): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? String(iso) : `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
}

/** Day and month, in local time: "29 Nov". An unreadable value comes back as given. */
export function dayMonth(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : `${d.getDate()} ${MONTHS[d.getMonth()]}`;
}

/** A 24-hour time, in local time: "09:40". */
export function clock(iso: string): string {
  const d = new Date(iso);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

/** A date and a 24-hour time, in local time: "29 Nov 2026, 21:59". */
export function when(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : `${dateText(d)}, ${clock(iso)}`;
}

/** An extraction run started on draft schema fields (manifest params.trial): its results are not final. */
export const isTrialRun = (r: Pick<RunManifest, "params"> | null | undefined): boolean => r?.params?.trial === true;

export const TRIAL_TITLE = "Trial run: the schema had draft fields, so these results are not final.";

export function runTypeLabel(runType: string): string {
  return RUN_TYPE_LABEL[runType] ?? runType.replace(/_/g, " ");
}

/** The wait line for a run parked on an Anthropic message batch. */
export function batchWaitText(wait: NonNullable<RunManifest["batch_wait"]>): string {
  return `Waiting on batch${GAP}${wait.request_count.toLocaleString("en-US")} requests${GAP}submitted ${clock(wait.submitted_at)}${GAP}Anthropic usually finishes within an hour`;
}

/** "5 min ago", "3 h ago", "2 days ago". */
export function ago(iso: string, now: Date = new Date()): string {
  const min = Math.round((now.getTime() - new Date(iso).getTime()) / 60000);
  if (min < 60) return `${Math.max(min, 1)} min ago`;
  if (min < 48 * 60) return `${Math.round(min / 60)} h ago`;
  return `${Math.round(min / 1440)} days ago`;
}

/** A running run saves itself whenever a company is done. Nothing for this long is worth saying; it does not mean that the run failed. */
const QUIET_MINUTES = 10;

/** `No update for 12 min` for a running run that has gone quiet, else null. One that waits for a batch has its own line. */
export function quietText(run: Pick<RunManifest, "status" | "updated_at" | "batch_wait">, now = Date.now()): string | null {
  if (run.status !== "running" || run.batch_wait) return null;
  const minutes = Math.floor((now - Date.parse(run.updated_at)) / 60_000);
  if (!(minutes >= QUIET_MINUTES)) return null;
  return minutes < 60 ? `No update for ${minutes} min` : `No update for ${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

/** A poll answered 404: the run no longer exists, so polling stops. */
export const runGone = (message: string) => message.startsWith("404:");

/** What a run's progress counts: an emerging-themes scan counts mentions, every other run companies. */
export const progressUnit = (runType: string): string => (runType === "emerging_themes" ? "mentions" : "companies");

/** A finished run that spent no tokens shows this line in place of cost and tokens. */
export const NO_MODEL_CALLS = "No new model calls (answers reused or nothing to read)";

export const spentNothing = (m: Pick<RunManifest, "status" | "input_tokens" | "output_tokens">): boolean =>
  m.status === "completed" && m.input_tokens === 0 && m.output_tokens === 0;
