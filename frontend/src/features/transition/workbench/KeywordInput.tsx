import { useState } from "react";
import { parseList } from "../../../lib/draftInput";
import { keepFocusInGroup } from "./useKeepFocus";

/** A list of words as tags: each can be removed, `+ Add` opens an input that takes one word (Enter) or a
 * comma-separated list; with `whole` a comma belongs to the entry. */
export function KeywordInput({ label, words, whole, onChange }: { label: string; words: string[]; whole?: boolean; onChange: (words: string[]) => void }) {
  const [typed, setTyped] = useState<string | null>(null);
  const add = (then: string | null) => {
    const text = typed ?? "";
    const added = whole ? [text.trim()].filter(Boolean) : parseList(text);
    if (added.length) onChange([...new Set([...words, ...added])]);
    setTyped(then);
  };
  return (
    <div role="group" aria-label={label} tabIndex={-1}>
      <span className="swb-label">{label}</span>
      <ul className="swb-words">
        {words.map((w) => (
          <li key={w} className="swb-word">
            {w}<button type="button" className="link-button" aria-label={`Remove ${w}`} onClick={(e) => { keepFocusInGroup(e.currentTarget); onChange(words.filter((x) => x !== w)); }}>×</button>
          </li>
        ))}
        <li>
          {typed === null
            ? <button type="button" className="link-button" aria-label={`Add to ${label}`} onClick={() => setTyped("")}>+ Add</button>
            : (
              <input
                autoFocus aria-label={`New entry in ${label}`} value={typed} onChange={(e) => setTyped(e.target.value)} onBlur={() => add(null)}
                onKeyDown={(e) => {
                  if (e.key !== "Enter" && e.key !== "Escape") return;
                  e.preventDefault(); // Enter must not send the form
                  if (e.key === "Enter") add(""); else setTyped(null); // after Enter the next word can follow
                }}
              />
            )}
        </li>
      </ul>
    </div>
  );
}
