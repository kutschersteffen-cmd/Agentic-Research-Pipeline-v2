/** The status badge of an RFP question, as RFP Answers and a Refine thread's stage show it. */
export const STATUS_BADGE: Record<string, string> = {
  "no source": "badge badge-low",
  drafted: "badge badge-mid",
  edited: "badge badge-mid",
  approved: "badge badge-high",
  "left blank": "badge badge-neutral",
};

/** The place of a question in its RFP, as the page numbers it: `Q1` is the first one. The API and the model know it by its id. */
type Numbered = { id: number }[];
const swap = (text: string, of: (n: number) => number | undefined): string =>
  text.replace(/\bQ(\d+)\b/g, (q, n: string) => { const to = of(Number(n)); return to === undefined ? q : `Q${to}`; });

/** A text of the API (`Changed: Q41`) with the numbers the page shows. */
export const withNumbers = (text: string, questions: Numbered): string =>
  swap(text, (id) => { const i = questions.findIndex((q) => q.id === id); return i < 0 ? undefined : i + 1; });

/** What a person wrote, with the ids the API knows. It is about the open question unless it names others or speaks of all of them. */
export function changeRequest(text: string, questions: Numbered, open: number | null): string {
  const named = /\bQ\d+\b|\b(all|every|each)\b/i.test(text);
  const sent = swap(text, (n) => questions[n - 1]?.id);
  return named || open === null ? sent : `Q${open}: ${sent}`;
}
