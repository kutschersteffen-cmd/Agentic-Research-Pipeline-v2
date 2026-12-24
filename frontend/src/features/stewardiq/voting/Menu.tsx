import { useEffect, useRef, useState, type ReactNode } from "react";
import { Icon } from "../../../components/Icon";
import type { IconName } from "../../../lib/icons";

/** A button with a box of choices below it. A click outside, Escape and `close` close it. */
export function Menu({ label, icon, name, className = "va-button", align = "left", children }: {
  label: ReactNode;
  icon?: IconName;
  /** The name for screen readers when the label does not say it. */
  name?: string;
  className?: string;
  align?: "left" | "right";
  children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const place = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!open) return;
    const outside = (e: PointerEvent) => { if (!place.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);
  const button = useRef<HTMLButtonElement>(null);
  const close = () => { setOpen(false); button.current?.focus(); };
  return (
    <span className="va-pop" ref={place} onKeyDown={(e) => { if (open && e.key === "Escape") { e.stopPropagation(); close(); } }}>
      <button ref={button} type="button" className={className} aria-haspopup="true" aria-expanded={open} aria-label={name} onClick={() => setOpen(!open)}>{icon && <Icon name={icon} />}{label}</button>
      {open && <div className="va-menu" data-align={align} role="group" aria-label={name ?? (typeof label === "string" ? label : undefined)}>{children(close)}</div>}
    </span>
  );
}

export const Caret = () => <svg className="va-caret" viewBox="0 0 10 6" width="10" height="6" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><path d="M1 1l4 4 4-4" /></svg>;

export function MenuItem({ on = false, hint, disabled, onClick, children }: { on?: boolean; hint?: string; disabled?: boolean; onClick: () => void; children: ReactNode }) {
  return <button type="button" aria-current={on || undefined} disabled={disabled} onClick={onClick}>{children}{hint && <small>{hint}</small>}</button>;
}
