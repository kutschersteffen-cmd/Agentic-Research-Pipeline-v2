import { useEffect, useRef, useState } from "react";

export type SaveMenuItem = { label: string; onSelect: () => void; disabled?: boolean };

/** The one menu button of the Theme Lab header (spec workbench-shell 3.7): save, publish and the role switch behind "Save / Publish". */
export function ThemeLabSaveMenu({ items }: { items: SaveMenuItem[] }) {
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!wrap.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <div className="tl-pd-menu" ref={wrap}>
      <button type="button" className="tl-pd-btn pri" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        Save / Publish
      </button>
      {open && (
        <div className="tl-pd-menu-list" role="menu" aria-label="Save / Publish">
          {items.map((it) => (
            <button key={it.label} type="button" role="menuitem" className="tl-pd-menu-item" disabled={it.disabled}
              onClick={() => { setOpen(false); it.onSelect(); }}>
              {it.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
