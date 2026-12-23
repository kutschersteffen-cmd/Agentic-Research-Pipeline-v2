/** The ledger's search works on what is drawn: it hides the rows of a block that do not contain every word. */

const ROWS = "tbody tr, li";
const TEXTS = "summary, p";

const contains = (el: Element, words: string[]) => words.every((w) => el.textContent!.toLowerCase().includes(w));

/** Keeps the matching rows of a block, and all rows under a matching heading, and says whether the block matches. When only its title or a text matches, all its rows stay. */
export function searchBlock(block: HTMLElement, words: string[]): boolean {
  const rows = [...block.querySelectorAll<HTMLElement>(ROWS)].filter((r) => !r.parentElement!.closest("li")); // a list inside a line goes with its line
  const underMatch = (r: Element) => { const heading = r.closest("section")?.querySelector("h3"); return !!heading && contains(heading, words); };
  const hits = new Set(rows.filter((r) => contains(r, words) || underMatch(r)));
  for (const r of rows) r.hidden = hits.size > 0 && !hits.has(r);
  for (const s of block.querySelectorAll<HTMLElement>("section")) s.hidden = hits.size > 0 && !rows.some((r) => hits.has(r) && s.contains(r));
  return hits.size > 0 || [...block.querySelectorAll(TEXTS)].some((t) => contains(t, words));
}
