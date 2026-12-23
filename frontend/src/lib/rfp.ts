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
/** `Q3` as a question. `Q3 2026`, `Q3/26`, `2026 Q3` and `Q3 results` are quarters. */
const NAMED = /(?<!\b20\d\d[ -]?)\bQ(?![1-4](?:[ /-]*(?:20)?\d\d\b| ?['’]\d\d| (?:figures?|numbers?|results?|earnings|sales|revenues?|reports?|reporting|data)\b))(\d+)\b/g;
/** A request about every answer: `all answers`, `every ESG answer`, `make them all shorter`. `Name all the companies` is about one. */
const EVERY = /\b(all|every|each)\b(\s+\S+){0,3}?\s+(answers?|questions?|drafts?)\b|\b(all|each) of them\b|\b(make|shorten|rewrite|translate) (them )?all\b(?! the\b)|\b(every|each) one\b/i;
const swap = (text: string, of: (n: number) => number | undefined): string =>
  text.replace(NAMED, (q, n: string) => { const to = of(Number(n)); return to === undefined ? q : `Q${to}`; });

/** A text of the API (`Changed: Q41`) with the numbers the page shows. */
export const withNumbers = (text: string, questions: Numbered): string =>
  swap(text, (id) => { const i = questions.findIndex((q) => q.id === id); return i < 0 ? undefined : i + 1; });

/** What a person wrote, with the ids the API knows. It is about the open question unless it speaks of all of them; when it names others, the
 * open one goes along as a note (`take the wording of Q1` is about the open one, `make Q1 shorter` is not). */
export function changeRequest(text: string, questions: Numbered, open: number | null): string {
  const named = [...text.matchAll(NAMED)].map((m) => questions[Number(m[1]) - 1]?.id);
  const sent = swap(text, (n) => questions[n - 1]?.id);
  if (open === null || EVERY.test(text) || named.includes(open)) return sent;
  return named.length > 0 ? `${sent} (Q${open} is open on screen)` : `Q${open}: ${sent}`;
}
