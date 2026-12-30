/** The decision a person just made on one part of a task. */
export type Decided = { task: string; key: string; title: string; label: string; at: string; reopen: boolean; waiting: boolean };

/** `Approved`, with the part's name in front where the task has several, and who comes next. */
export const decisionText = (d: Decided, named = true): string => `${named ? `${d.title}: ` : ""}${d.label}${d.waiting ? ", a second person confirms" : ""}`;

/** The colour of a decision: green approved, blue changed by a person, grey for the rest. */
export const tone = (label: string) => (label === "Changed" ? "changed" : /^(Approved|Released|Adopted|Started again)/.test(label) ? "good" : "settled");
