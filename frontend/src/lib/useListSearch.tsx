import { useState, type ReactNode } from "react";
import { useSearchInAddress } from "./useAddressSearch";

/** Up to this many rows a list is read at a glance: no search field. */
const NO_SEARCH_UP_TO = 10;

type Typed = [string, (text: string) => void];

/** The search of a long list: the rows whose text has every word typed, and the field to put above the list (null for a short one, unless `always`). `none` is said when no row matches, `extra` stands at the end of the line.
 * The list itself goes into a scroll window (`.scroll-box`, styles/scroll.css). */
export function useListSearch<T>(rows: T[], text: (row: T) => string, label: string, always = false, none = "Nothing matches.", extra?: ReactNode): { shown: T[]; search: ReactNode } {
  return searched(useState(""), rows, text, label, always, none, extra);
}

/** The same, with the typed text in the address as `q` (see `useAddressText`): a reload, Back and a pasted link keep it. A list too short for the field ignores `q`. */
export function useAddressListSearch<T>(rows: T[], text: (row: T) => string, label: string, always = false, none = "Nothing matches.", extra?: ReactNode): { shown: T[]; search: ReactNode } {
  return searched(useSearchInAddress(), rows, text, label, always, none, extra);
}

function searched<T>([typed, setTyped]: Typed, rows: T[], text: (row: T) => string, label: string, always: boolean, none: string, extra?: ReactNode): { shown: T[]; search: ReactNode } {
  if (!always && rows.length <= NO_SEARCH_UP_TO) return { shown: rows, search: null };
  const words = typed.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = words.length === 0 ? rows : rows.filter((r) => { const t = text(r).toLowerCase(); return words.every((w) => t.includes(w)); });
  return {
    shown,
    search: (
      <div className="list-search">
        <input type="search" aria-label={label} placeholder={label} value={typed} onChange={(e) => setTyped(e.target.value)} />
        <span className="muted" role="status">{words.length === 0 ? "" : shown.length === 0 ? none : `${shown.length} of ${rows.length}`}</span>
        {extra}
      </div>
    ),
  };
}
