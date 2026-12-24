import type { ReactNode } from "react";
import { Icon } from "../../../../components/Icon";
import type { IconName } from "../../../../lib/icons";
import { DIRECTION } from "./labels";

// Small controls of the Voting Policy Engine.

/** A button with an icon and no word: it needs its name for a screen reader and a tooltip. */
export function IconButton({ icon, label, onClick, disabled, danger }: { icon: IconName; label: string; onClick: () => void; disabled?: boolean; danger?: boolean }) {
  return (
    <button type="button" className={danger ? "pe-icon pe-danger" : "pe-icon"} aria-label={label} title={label} disabled={disabled} onClick={onClick}>
      <Icon name={icon} />
    </button>
  );
}

export function Switch({ on, label, disabled, onChange }: { on: boolean; label: string; disabled?: boolean; onChange: (on: boolean) => void }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} title={label} disabled={disabled} className="pe-switch" onClick={() => onChange(!on)}>
      <span aria-hidden="true" />
    </button>
  );
}

/** A row of choices of which one is on. */
export function Choice<T extends string | boolean>({ value, options, label, disabled, onChange }: { value: T; options: [T, string][]; label: string; disabled?: boolean; onChange: (v: T) => void }) {
  return (
    <div className="pe-choice" role="group" aria-label={label}>
      {options.map(([k, text]) => (
        <button key={String(k)} type="button" aria-pressed={value === k} disabled={disabled} onClick={() => onChange(k)}>{text}</button>
      ))}
    </div>
  );
}

/** The direction of a recommendation as a word with its mark: AGAINST, OPEN, ABSTAIN, FOR. */
export function Direction({ value }: { value: string }) {
  return <span className="pd-vote" data-vote={value}>{DIRECTION[value] ?? value.toUpperCase()}</span>;
}

export function Labelled({ label, children, wide }: { label: string; children: ReactNode; wide?: boolean }) {
  return <label className={wide ? "pe-field pe-wide" : "pe-field"}><span>{label}</span>{children}</label>;
}
