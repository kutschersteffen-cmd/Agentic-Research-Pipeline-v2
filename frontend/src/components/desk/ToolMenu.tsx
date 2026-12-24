import { useEffect, useRef, useState, type ReactNode } from "react";
import type { IconName } from "../../lib/icons";
import { Icon } from "../Icon";

/** A button of the tool row with a small box under it; a click elsewhere or Escape closes it. */
export function ToolMenu({ label, icon, disabled, children }: { label: string; icon?: IconName; disabled?: boolean; children: (close: () => void) => ReactNode }) {
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!wrap.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") { e.preventDefault(); setOpen(false); button.current?.focus(); } };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc, true); // before the panel's own Escape
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc, true); };
  }, [open]);
  return (
    <div className="desk-menu" ref={wrap}>
      <button ref={button} type="button" className="secondary" aria-expanded={open} disabled={disabled} onClick={() => setOpen((v) => !v)}>{icon && <Icon name={icon} />}{label}</button>
      {open && <div className="desk-menu-box">{children(() => setOpen(false))}</div>}
    </div>
  );
}
