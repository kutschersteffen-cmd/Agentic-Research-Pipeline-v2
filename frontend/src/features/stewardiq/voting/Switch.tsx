import type { ReactNode } from "react";
/** A choice of a few, all in view. */
export function Switch<T extends string>({ label, options, value, onChange }: { label: string; options: Record<T, ReactNode>; value: T; onChange: (value: T) => void }) {
  return (
    <span className="seg" role="group" aria-label={label}>
      {(Object.keys(options) as T[]).map((id) => <button key={id} type="button" aria-pressed={id === value} onClick={() => onChange(id)}>{options[id]}</button>)}
    </span>
  );
}
