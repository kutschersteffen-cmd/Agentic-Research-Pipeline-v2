import type { ReactNode } from "react";
import { keepFocusInGroup } from "./useKeepFocus";

/** Chosen entries as tags that can be removed, then what adds one (`children`); `none` stands there while nothing is chosen. */
export function TagList({ label, none, entries, nameOf = (entry) => entry, onChange, children }: {
  label: string; none?: string; entries: string[]; nameOf?: (entry: string) => string; onChange: (entries: string[]) => void; children?: ReactNode;
}) {
  return (
    <div role="group" aria-label={label} tabIndex={-1}>
      <span className="swb-label">{label}</span>
      <ul className="swb-words">
        {!entries.length && none && <li>{none}</li>}
        {entries.map((entry) => (
          <li key={entry} className="swb-word">
            <span>{nameOf(entry)}</span>
            <button type="button" className="link-button" aria-label={`Remove ${nameOf(entry)}`} onClick={(e) => { keepFocusInGroup(e.currentTarget); onChange(entries.filter((x) => x !== entry)); }}>×</button>
          </li>
        ))}
        {children && <li>{children}</li>}
      </ul>
    </div>
  );
}
