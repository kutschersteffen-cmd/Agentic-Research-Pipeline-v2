import type { SchemaDraft } from "../../../types";

// What the screens of a new schema share: the ways to start, what is picked and the steps of a draft.

export type Way = "describe" | "upload" | "library" | "copy";

/** What a failed draft hands over, so nothing has to be typed twice. */
export interface StartWith { way: Way; name: string; text: string; frameworkId: string | null }

/** What is picked: indicators of any standard, or exactly one activity of the EU Taxonomy. */
export interface Picked { keys: string[]; activity: number | null }
export const NOTHING_PICKED: Picked = { keys: [], activity: null };

type StepState = "Done" | "Waiting" | `Working${string}`;

/** The four steps of a draft. The model finds and writes the fields of a part in one call, so both steps work at the same time. */
export function draftSteps({ status, document, progress }: Pick<SchemaDraft, "status" | "document" | "progress">): [string, StepState][] {
  const names = ["Read the text", "Find what is asked", "Write the fields", "Check for doubles"];
  const states = ((): StepState[] => {
    if (status === "done") return ["Done", "Done", "Done", "Done"];
    if (!document) return ["Done", "Working", "Working", "Waiting"];
    if (!progress) return ["Working", "Waiting", "Waiting", "Waiting"];
    const { windows_done: done, windows_total: total } = progress;
    return done < total ? ["Done", "Working", `Working, ${done} of ${total}`, "Waiting"] : ["Done", "Done", "Done", "Working"];
  })();
  return names.map((name, i) => [name, states[i]]);
}
