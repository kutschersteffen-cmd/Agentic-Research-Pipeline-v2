import "./ui.css";
import { createContext, use, useEffect, useRef, useState, type ReactNode } from "react";
import { Menu as Base } from "@base-ui/react/menu";
import { Icon } from "../Icon";
import { useLayer, type PopProps } from "./layer";
import { useSheet } from "./useSheet";

const Close = createContext(() => {});

/** A button with a menu of commands: arrow keys, Home, End and typing a letter move in it, Escape returns to the button. A `<p>` in it is a heading. */
export function Menu({ label, name, className = "secondary", align = "left", disabled, busy, children }: PopProps & { /** The command that was chosen is being carried out. */ busy?: boolean; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const { place, portal } = useLayer();
  const chosen = useRef(false);
  useEffect(() => { // a locked button loses the focus: it takes it back unless the focus has moved on
    if (busy || !chosen.current) return;
    chosen.current = false;
    if (document.activeElement === document.body) button.current?.focus({ preventScroll: true });
  }, [busy]);
  const close = () => { chosen.current = true; button.current?.focus(); setOpen(false); }; // the focus first: a window that the choice opens gives it back there
  const { grab, shade, onOpenChange } = useSheet(setOpen);
  return (
    <Base.Root open={open} onOpenChange={onOpenChange} modal={false}>
      <Base.Trigger ref={button} className={className} aria-label={name} aria-busy={busy} disabled={disabled || busy}>{label}</Base.Trigger>
      {place}
      <Base.Portal {...portal}>
        <Base.Backdrop {...shade} />
        <Base.Positioner align={align === "right" ? "end" : "start"} sideOffset={4} collisionPadding={8}>
          <Base.Popup className="ui-pop ui-menu ui-sheet"><div {...grab} /><Close value={close}>{children}</Close></Base.Popup>
        </Base.Positioner>
      </Base.Portal>
    </Base.Root>
  );
}

/** `on`: the choice in use. `stay`: the menu stays open. */
export function MenuItem({ on = false, stay, hint, danger, disabled, onClick, children }: { on?: boolean; stay?: boolean; hint?: string; danger?: boolean; disabled?: boolean; onClick: () => void; children: ReactNode }) {
  const close = use(Close);
  return <Base.Item className="ui-item" closeOnClick={false} aria-current={on || undefined} data-danger={danger || undefined} disabled={disabled} onClick={() => { if (!stay) close(); onClick(); }}>{children}{hint && <small>{hint}</small>}</Base.Item>;
}

export function MenuLink({ href, children }: { href: string; children: ReactNode }) {
  return <Base.LinkItem className="ui-item" closeOnClick href={href}>{children}</Base.LinkItem>;
}

/** A choice with a tick. */
export function MenuCheck({ checked, onChange, children }: { checked: boolean; onChange: (checked: boolean) => void; children: ReactNode }) {
  return (
    <Base.CheckboxItem className="ui-item" checked={checked} onCheckedChange={onChange}>
      {children}<Base.CheckboxItemIndicator className="ui-tick"><Icon name="Approve" /></Base.CheckboxItemIndicator>
    </Base.CheckboxItem>
  );
}
