import type { ReviewItem, RunManifest } from "../types";
import { runTypeLabel, when } from "./runs.ts";
import { GAP } from "./gap.ts";

// The Argus start page (#/argus), derived from /api/runs and /api/review/items.

type ArgusStatus = "Draft" | "Running" | "Needs you" | "Stopped" | "Failed" | "Finished";
type ArgusStep = 1 | 2 | 3 | 4 | 5;

interface ArgusRow {
  runId: string;
  label: string;
  companies: number;
  step: ArgusStep;
  status: ArgusStatus;
  startedBy: string | null;
  starterName: string | null;
  createdAt: string;
  openHref: string;
  /** The flow this row belongs to, when it has one. */
  flowId?: string | undefined;
  /** How the flow got its first companies: Saved universe, Upload, Research Desk or Typed. */
  startedFrom: string;
  /** The settings profile the run was started with; "Standard" when none is recorded. */
  settings: string;
  /** A draft's first companies, since every draft is labelled "New extraction". */
  names?: string;
}

/** The first two names and how many more: "Apple, Microsoft +13". */
export const companiesSummary = (names: string[]) => names.slice(0, 2).join(", ") + (names.length > 2 ? ` +${names.length - 2}` : "");

export const ARGUS_RUN_TYPES = ["extraction", "transition_plan"];
export const STEPS = ["Companies", "Documents", "Fields and settings", "Extract", "Review"];

const LABELS: Record<string, string> = { transition_plan: "Transition Plan" };
/** The settings that name what a run of another type is about. */
const NAME_PARAMS = ["theme_name", "schema_name"];

/** A schema's name with its version, once when the name already ends with it. */
export const versioned = (name: string, version: number | string | null | undefined) => (version == null || name.endsWith(` v${version}`) ? name : `${name} v${version}`);

/** A run's name: the schema and version of an extraction, "Transition Plan", else the theme it is about or its type. */
export function label(r: Pick<RunManifest, "run_id" | "run_type" | "params">): string {
  if (r.run_type !== "extraction") return LABELS[r.run_type] ?? NAME_PARAMS.map((k) => r.params?.[k]).find((v): v is string => typeof v === "string" && v !== "") ?? runTypeLabel(r.run_type);
  const name = typeof r.params?.schema_name === "string" ? r.params.schema_name : "Extraction";
  const version = /:v(\d+)$/.exec(String(r.params?.schema_version ?? ""))?.[1];
  return versioned(name, version);
}

/** A run's name with the time it was started, for a page about that one run: two runs of one schema differ only in it. */
export const runHeadline = (r: Pick<RunManifest, "run_id" | "run_type" | "params" | "created_at">): string => `${label(r)}${GAP}${when(r.created_at)}`;

/** `mineOf` is the signed-in user's id when Only mine is on; runs with no recorded starter are then hidden. */
export function filterRows(rows: ArgusRow[], f: { step: number | null; mineOf: string | null }): ArgusRow[] {
  return rows.filter((r) => (f.step === null || r.step === f.step) && (f.mineOf === null || r.startedBy === f.mineOf));
}

const ownItems = (rows: ArgusRow[], items: ReviewItem[]) => {
  const ids = new Set(rows.map((r) => r.runId));
  return items.filter((i) => ids.has(i.run_id));
};

/** Open items of these rows only (other workspaces' items are never counted); empty groups are left out. */
export function waiting(rows: ArgusRow[], items: ReviewItem[]): { total: number; groups: { label: string; count: number }[] } {
  const own = ownItems(rows, items);
  const docs = own.filter((i) => i.kind === "quarantined_document").length;
  const conflicts = own.filter((i) => i.kind === "conflict").length;
  const groups = [
    { label: "Conflicts", count: conflicts },
    { label: "Values to review", count: own.length - docs - conflicts },
    { label: "Documents to check", count: docs },
    { label: "Errors", count: rows.filter((r) => r.status === "Failed").length },
  ].filter((g) => g.count > 0);
  return { total: groups.reduce((n, g) => n + g.count, 0), groups };
}

/** The five Process tiles: runs per step, and what waits there. */
export function tiles(rows: ArgusRow[], items: ReviewItem[]): { step: number; label: string; count: number; needs: string | null; tone: "await" | "failed" | null }[] {
  return STEPS.map((name, i) => {
    const step = i + 1;
    const here = rows.filter((r) => r.step === step);
    const values = step === 5 ? ownItems(here, items).length : 0;
    const failed = step === 4 ? here.filter((r) => r.status === "Failed").length : 0;
    const needs = values ? `${values} values need you` : failed ? `${failed} failed` : null;
    // Values wait on a person (amber); failures are status, shown in the failed colour.
    return { step, label: name, count: here.length, needs, tone: values ? "await" : failed ? "failed" : null };
  });
}

