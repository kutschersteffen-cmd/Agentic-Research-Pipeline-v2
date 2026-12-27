/** A key press that may be a page shortcut: not typed into a field, no Ctrl, Alt or Meta, and no modal dialog open
 * (the command palette is one). Spec app-a1b-layout, slice 1. */
export function plainKey(e: KeyboardEvent): boolean {
  const t = e.target;
  const typing = t instanceof HTMLElement && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName));
  return !typing && !e.ctrlKey && !e.altKey && !e.metaKey && !modalOpen();
}

/** A modal dialog is open (the command palette is one): page keys, `Escape` included, leave it alone. */
export const modalOpen = (): boolean => !!document.querySelector('dialog[open], [aria-modal="true"]');

/** The key hints a page shows: each group is the keys (one `kbd` each) and what they do. */
export type KeyHints = [keys: string[], does: string][];

const MOVE: KeyHints[number] = [["J", "K"], "move"];
export const INBOX_KEYS: KeyHints = [MOVE, [["A"], "approve"], [["O"], "change"], [["R"], "reject"]];
export const REVIEW_KEYS: KeyHints = [MOVE, [["A"], "approve"], [["E"], "edit"], [["R"], "reject"]];
export const ASK_KEY: KeyHints[number] = [["/"], "ask"];

/** `G` then a letter jumps to an area (spec linear-a-brand, slice 4): the letter, where it goes and what it is called. */
export const G_KEYS: [key: string, href: string, name: string][] = [
  ["h", "#/home", "Home"], ["i", "#/inbox", "Inbox"], ["c", "#/companies", "Companies"], ["p", "#/portfolios", "Portfolios"],
  ["a", "#/argus", "Argus View"], ["t", "#/rdLab", "Theme Lab"], ["d", "#/transition/workbench", "Design Studio"], ["s", "#/stewardiq", "StewardIQ"],
  ["l", "#/welcome", "Landing"],
];

/** How long a `G` waits for the next key. */
export const G_WAIT_MS = 1200;
