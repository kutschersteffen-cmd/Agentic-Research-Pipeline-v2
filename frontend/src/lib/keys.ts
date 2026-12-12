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
export const HOME_KEYS: KeyHints = [MOVE, [["A"], "approve"], [["R"], "reject"]];
export const REVIEW_KEYS: KeyHints = [MOVE, [["A"], "approve"], [["E"], "edit"], [["R"], "reject"]];
export const ASK_KEY: KeyHints[number] = [["/"], "ask"];

/** On every page (slice 3 of spec app-a1b-layout). */
export const WAIT_KEY: KeyHints[number] = [["W"], "wait chart"];
