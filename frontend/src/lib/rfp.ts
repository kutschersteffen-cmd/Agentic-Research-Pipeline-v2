import type { RfpProjectSummary } from "../types";

/** The status badge of an RFP question, as RFP Answers and a Refine thread's stage show it. */
export const STATUS_BADGE: Record<string, string> = {
  "no source": "badge badge-low",
  drafted: "badge badge-mid",
  edited: "badge badge-mid",
  approved: "badge badge-high",
  "left blank": "badge badge-neutral",
};

/** The steps in which ARP still works on an RFP. */
export const RFP_RUNNING = new Set(["detecting", "drafting"]);

/** The RFPs with answers a person still has to decide, as rows of `Waiting for you`; none while ARP drafts them. */
export const waitingRfps = (projects: Pick<RfpProjectSummary, "id" | "investor" | "run_status" | "question_count" | "decided_count">[]) =>
  projects.filter((p) => !RFP_RUNNING.has(p.run_status) && p.decided_count < p.question_count).map((p) => {
    const open = p.question_count - p.decided_count;
    return { key: `refine:rfp/${p.id}`, title: p.investor, what: `Decide ${open} RFP answer${open === 1 ? "" : "s"}`, href: `#/agent?mode=rfp&project=${p.id}` };
  });

/** The place of a question in its RFP, as the page numbers it: `Q1` is the first one. The API and the model know it by its id. */
type Numbered = { id: number }[];
/** `Q41` in ARP's words. `Q3 2026`, `Q3/26`, `2026 Q3` and `Q3 results` are quarters. */
const NAMED = /(?<!\b20\d\d[ -]?)\bQ(?![1-4](?:[ /-]*(?:20)?\d\d\b| ?['’]\d\d| (?:figures?|numbers?|results?|earnings|sales|revenues?|reports?|reporting|data)\b))(\d+)\b/g;

/** A text of the API (`Changed: Q41`) with the numbers the page shows. */
export const withNumbers = (text: string, questions: Numbered): string =>
  text.replace(NAMED, (q, id: string) => { const i = questions.findIndex((x) => x.id === Number(id)); return i < 0 ? q : `Q${i + 1}`; });

const NOTE = "\n(Note from the page: ";

/** What a person wrote, unchanged, with the ids the API knows. It is about the open question, unless it may be about others (`Q3`, `all`,
 * `every`, `each`): then a note names the ids, and ARP decides from the words. So a quarter such as `Q3 of 2026` stays a quarter. */
export function changeRequest(text: string, questions: Numbered, open: number | null): string {
  const ids = new Map([...text.matchAll(/\bQ(\d+)\b/gi)].flatMap((m) => { const q = questions[Number(m[1]) - 1]; return q ? [[Number(m[1]), q.id]] : []; }));
  if (open !== null && ids.size === 0 && !/\b(all|every|each)\b/i.test(text)) return `Q${open}: ${text}`;
  const notes = [
    ...[...ids].map(([n, id]) => `if Q${n} means a question of this RFP, its id is ${id}`),
    ...(open === null ? [] : [`the question on screen has the id ${open}`]),
  ];
  return notes.length === 0 ? text : `${text}${NOTE}${notes.join("; ")}.)`;
}

/** A sent request as the person wrote it, without the note, and with the page's number of the question it was about. */
export function shownRequest(message: string, questions: Numbered): string {
  const at = message.lastIndexOf(NOTE);
  return at >= 0 ? message.slice(0, at) : message.replace(/^Q\d+(?=: )/, (q) => withNumbers(q, questions));
}
