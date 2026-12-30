import "./ui.css";
import { useState } from "react";

const FIRST = 5;

/** A filter that shows how many rows each value has. `rows` holds the counts that the other filters leave, the most first; a pressed value filters, pressed again it does not. */
export function FacetBars({ label, rows, value, onChange }: { label: string; rows: { value: string; count: number }[]; value: string; onChange: (value: string) => void }) {
  const [all, setAll] = useState(false);
  const most = Math.max(1, ...rows.map((r) => r.count));
  const most5 = rows.slice(0, FIRST);
  const first = most5.some((r) => r.count) ? most5 : [...rows.filter((r) => r.count), ...most5].slice(0, FIRST); // where the usual ones have none, those that have some
  // the chosen one stays in sight, also when it has few rows
  const shown = all ? rows : rows.filter((r) => first.includes(r) || r.value === value);
  return (
    <div className="ui-facet" role="group" aria-label={label}>
      <p>{label}</p>
      {shown.map((r) => (
        <button key={r.value} type="button" aria-pressed={r.value === value} data-none={r.count === 0 || undefined} onClick={() => onChange(r.value === value ? "" : r.value)}>
          <i aria-hidden="true" style={{ width: `${(r.count / most) * 100}%` }} /><span title={r.value}>{r.value}</span><span>{r.count.toLocaleString("en-US")}</span>
        </button>
      ))}
      {rows.length > FIRST && <button type="button" className="ui-facet-more" aria-expanded={all} onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${rows.length}`}</button>}
    </div>
  );
}
