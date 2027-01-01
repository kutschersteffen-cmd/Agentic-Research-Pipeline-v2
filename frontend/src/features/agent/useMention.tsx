import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { typedApi, unwrap } from "../../api/typedClient";
import { useDebounced } from "../../lib/useDebounced";

const WAIT_MS = 200;
/** `@` and the beginning of a name, up to the cursor. */
const MENTION = /(^|\s)@([\p{L}\d][\p{L}\d&.\- ]{0,40})$/u;

/** `@all` in the chat box offers the companies ARP knows; the picked one stands in the question with its stored name, so ARP need not guess. */
export function useMention(text: string, onText: (text: string) => void): {
  list: ReactNode; onKeyDown: (e: KeyboardEvent<HTMLTextAreaElement>) => boolean; onCursor: (field: HTMLTextAreaElement) => void; field: Record<string, string | boolean | undefined>;
  /** The list belongs to the field in use. */
  focus: { onFocus: () => void; onBlur: () => void };
} {
  const [cursor, setCursor] = useState(0);
  const [at, setAt] = useState(0);
  const [left, setLeft] = useState<string | null>(null); // the beginning whose list the person closed
  const box = useRef<HTMLTextAreaElement | null>(null);
  const place = useRef<number | null>(null); // where the cursor goes once the picked name is in the text
  const begun = MENTION.exec(text.slice(0, cursor))?.[2] ?? null;
  const typed = useDebounced(begun ?? "", WAIT_MS);
  const [found, setFound] = useState<{ typed: string; names: string[] }>({ typed: "", names: [] });
  const [away, setAway] = useState(false);
  useEffect(() => {
    if (!typed) return;
    let gone = false;
    // Without an answer there is no list: the person types the name as before.
    typedApi.GET("/api/companies", { params: { query: { q: typed, limit: 6 } } }).then((r) => unwrap(r).map((c) => c.name), () => []).then((names) => { if (!gone) setFound({ typed, names }); });
    return () => { gone = true; };
  }, [typed]);
  // Only for what stands there now: Enter must not put a name of an older search over what was typed since.
  const names = begun !== null && begun === found.typed && begun !== left && !away ? [...new Set(found.names)] : [];
  const open = names.length > 0;
  const current = Math.min(at, names.length - 1);
  useEffect(() => setAt(0), [typed]);
  useEffect(() => {
    if (place.current === null) return;
    box.current?.focus();
    box.current?.setSelectionRange(place.current, place.current);
    setCursor(place.current);
    place.current = null;
  }, [text]);
  const pick = (name: string) => {
    const start = cursor - begun!.length - 1;
    place.current = start + name.length + 1;
    onText(`${text.slice(0, start)}${name} ${text.slice(cursor).trimStart()}`);
  };
  return {
    onCursor: (field) => { box.current = field; setCursor(field.selectionStart); },
    onKeyDown: (e) => {
      if (!open || e.shiftKey) return false;
      const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
      if (step) setAt((current + step + names.length) % names.length);
      else if (e.key === "Enter" || e.key === "Tab") pick(names[current]);
      else if (e.key === "Escape") { setLeft(begun); e.stopPropagation(); }
      else return false;
      e.preventDefault();
      return true;
    },
    focus: { onFocus: () => setAway(false), onBlur: () => setAway(true) },
    field: { role: "combobox", "aria-autocomplete": "list", "aria-expanded": open, "aria-controls": open ? "agent-mention" : undefined, "aria-activedescendant": open ? `agent-mention-${current}` : undefined },
    list: open && (
      <ul className="ag-mention" id="agent-mention" role="listbox" aria-label="Companies">
        {names.map((name, i) => <li key={name} id={`agent-mention-${i}`} role="option" aria-selected={i === current} onPointerMove={() => setAt(i)} onPointerDown={(e) => { e.preventDefault(); pick(name); }}>{name}</li>)}
      </ul>
    ),
  };
}
