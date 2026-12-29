import { useRef, type PointerEvent } from "react";

const FAR_PX = 70;

/** On a phone a list comes from the lower edge (`.ui-sheet`); its handle pulls it down again. Spread the result onto the handle. */
export function useSheet(close: () => void) {
  const from = useRef<number | null>(null);
  const sheet = (e: PointerEvent<HTMLElement>) => e.currentTarget.closest<HTMLElement>(".ui-sheet");
  const way = (e: PointerEvent) => (from.current === null ? 0 : Math.max(0, e.clientY - from.current));
  const end = (e: PointerEvent<HTMLElement>) => {
    const far = way(e) > FAR_PX;
    from.current = null;
    sheet(e)?.style.removeProperty("translate");
    if (far) close();
  };
  return {
    className: "ui-grab", "aria-hidden": true,
    onPointerDown: (e: PointerEvent<HTMLElement>) => { from.current = e.clientY; e.currentTarget.setPointerCapture?.(e.pointerId); },
    onPointerMove: (e: PointerEvent<HTMLElement>) => { if (from.current !== null) sheet(e)?.style.setProperty("translate", `0 ${way(e)}px`); },
    onPointerUp: end, onPointerCancel: end,
  };
}
