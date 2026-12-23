import type { Draft } from "../../lib/ratingBoard";

/** How the board changes the draft: `set` is one undo step, `begin` + `tweak` a drag that undoes as one. */
export interface Edit {
  draft: Draft;
  set: (fn: (d: Draft) => void) => void;
  /** Same, for a change that makes a new draft instead of editing a copy. */
  replace: (fn: (d: Draft) => Draft) => void;
  begin: () => void;
  tweak: (fn: (d: Draft) => void) => void;
}

/** A small either-or control: one pressed button per option. */
export function Segs<T extends string>({ value, options, onPick, label, disabled }: { value: T; options: [T, string][]; onPick: (v: T) => void; label: string; disabled?: boolean }) {
  return (
    <span className="rb-segs" role="group" aria-label={label}>
      {options.map(([v, text]) => (
        <button key={v} type="button" aria-pressed={v === value} disabled={disabled} onClick={() => onPick(v)}>{text}</button>
      ))}
    </span>
  );
}
