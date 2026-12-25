import { useRef, type MouseEvent, type ReactNode } from "react";

const show = (el: HTMLElement | null) => { el?.showPopover?.(); }; // jsdom has none

/** Where a window or a menu is drawn: above everything else on the page (the browser's top layer), but inside the element that opened it,
 * so the styles of its page still reach it. Render `place` once, beside the button, and spread `portal` onto the Base UI portal. */
export function useLayer() {
  const container = useRef<HTMLSpanElement>(null);
  return { place: <span className="ui-place" ref={container} />, portal: { container, className: "ui-layer", popover: "manual" as const, ref: show } };
}

/** The same for the list of a field: without the guard, a `<label>` around the field would press the field again. */
export function useListLayer() {
  const { place, portal } = useLayer();
  return { place, portal: { ...portal, onClick: (e: MouseEvent) => e.preventDefault() } };
}

export type PopProps = {
  label: ReactNode;
  /** The name for screen readers when the label does not say it. */
  name?: string;
  className?: string;
  align?: "left" | "right";
  disabled?: boolean;
};
