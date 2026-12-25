import "./ui.css";
import { useState, type ReactNode } from "react";
import { Popover as Base } from "@base-ui/react/popover";
import { useLayer, type PopProps } from "./layer";

/** A button with a box that holds fields. A press outside and Escape close it. `keep`: what it holds stays loaded while it is closed. */
export function Popover({ label, name, className = "secondary", align = "left", disabled, keep, children }: PopProps & { keep?: boolean; children: ReactNode | ((close: () => void) => ReactNode) }) {
  const [open, setOpen] = useState(false);
  const { place, portal } = useLayer();
  return (
    <Base.Root open={open} onOpenChange={setOpen}>
      <Base.Trigger className={className} aria-label={name} disabled={disabled}>{label}</Base.Trigger>
      {place}
      <Base.Portal {...portal} keepMounted={keep}>
        <Base.Positioner align={align === "right" ? "end" : "start"} sideOffset={4} collisionPadding={8}>
          <Base.Popup className="ui-pop" aria-label={name ?? (typeof label === "string" ? label : undefined)}>{typeof children === "function" ? children(() => setOpen(false)) : children}</Base.Popup>
        </Base.Positioner>
      </Base.Portal>
    </Base.Root>
  );
}
