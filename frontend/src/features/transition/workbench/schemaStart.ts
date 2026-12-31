import type { SchemaDraft } from "../../../types";

// What the screens of a new schema share: the ways to start, what is picked and the steps of a draft.

export type Way = "describe" | "upload" | "library" | "ready" | "copy";

/** What a failed draft hands over, so nothing has to be typed twice. */
export interface StartWith { way: Way; name: string; text: string }

/** What is picked: indicators of any standard, or exactly one activity of the EU Taxonomy. */
export interface Picked { keys: string[]; activity: number | null }
export const NOTHING_PICKED: Picked = { keys: [], activity: null };
/** One activity, the words that name it (separated by commas) and the chosen values; null: the recommended ones. */
export interface Activity { name: string; words: string; keys: string[] | null }
export const NO_ACTIVITY: Activity = { name: "", words: "", keys: null };
/** The most indicators the server takes for one schema. */
export const MAX_PICKED = 100;

type StepState = "Done" | "Waiting" | `Working${string}`;

type Progress = Pick<SchemaDraft, "status" | "document" | "progress">;

const STEPS = ["Read the text", "Find what is asked", "Write the fields", "Check for doubles"];

/** The model finds and writes the fields of a part in one call, so both steps work at the same time. */
function stepStates({ status, document, progress }: Progress): StepState[] {
  if (status === "done") return ["Done", "Done", "Done", "Done"];
  if (!document) return ["Done", "Working", "Working", "Waiting"];
  if (!progress) return ["Working", "Waiting", "Waiting", "Waiting"];
  const { windows_done: done, windows_total: total } = progress;
  if (done < total) return ["Done", "Working", `Working, ${done} of ${total}`, "Waiting"];
  return ["Done", "Done", "Done", "Working"];
}

/** The four steps of a draft, each with its state. */
export const draftSteps = (draft: Progress): [string, StepState][] => stepStates(draft).map((state, i) => [STEPS[i], state]);
