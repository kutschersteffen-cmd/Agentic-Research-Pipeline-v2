import { useState, type ReactNode } from "react";
import { useListSearch } from "../../../lib/useListSearch";

/** A list that can grow long: the app's list search above, the rows in a scroll window below. `children` gets what the search
 * leaves. `onSearch` is for a list the server searches instead; its items are then shown as they come, and `searching` turns the wheel in the field.
 * `alwaysSearch` keeps the field over a short list too, for lists that stand side by side. */
export function SearchList<T>({ label, items, text, onSearch, searching, alwaysSearch, placeholder, children }: {
  label: string; items: T[]; text: (item: T) => string; onSearch?: (q: string) => void; searching?: boolean; alwaysSearch?: boolean; placeholder?: string; children: (shown: T[]) => ReactNode;
}) {
  const [asked, setAsked] = useState("");
  const local = useListSearch(items, text, `Search ${label.toLowerCase()}`, alwaysSearch);
  const shown = onSearch ? items : local.shown;
  return (
    <div className="aprj-list">
      {onSearch ? (
        <div className="list-search">
          <input type="search" aria-label={`Search ${label.toLowerCase()}`} placeholder={placeholder} aria-busy={searching} value={asked} onChange={(e) => { setAsked(e.target.value); onSearch(e.target.value); }} />
          <span className="muted" role="status">{asked.trim() && !searching && items.length === 0 ? "Nothing matches." : ""}</span>
        </div>
      ) : local.search}
      <div className="wb-scroll" role="region" aria-label={label} tabIndex={0}>{children(shown)}</div>
    </div>
  );
}
