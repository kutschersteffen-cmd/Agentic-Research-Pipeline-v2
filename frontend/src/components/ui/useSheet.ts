import { useRef, type MouseEvent, type PointerEvent } from "react";

const FAR_PX = 70;

/** On a phone a list comes from the lower edge (`.ui-sheet`); its handle pulls it down again. Spread `grab` onto the handle and `shade` onto the
 * backdrop, which takes the tap beside the list: the list closes with its click, not with the finger going down, or the click would land on the page behind. */
export function useSheet(setOpen: (open: boolean) => void) {
  const from = useRef<number | null>(null);
  const sheet = (e: PointerEvent<HTMLElement>) => e.currentTarget.closest<HTMLElement>(".ui-sheet");
  const way = (e: PointerEvent) => (from.current === null ? 0 : Math.max(0, e.clientY - from.current));
  const end = (e: PointerEvent<HTMLElement>) => {
    const far = way(e) > FAR_PX;
    from.current = null;
    sheet(e)?.style.removeProperty("translate");
    if (far) setOpen(false);
  };
  const grab = {
    className: "ui-grab", "aria-hidden": true,
    onPointerDown: (e: PointerEvent<HTMLElement>) => { from.current = e.clientY; e.currentTarget.setPointerCapture?.(e.pointerId); },
    onPointerMove: (e: PointerEvent<HTMLElement>) => { if (from.current !== null) sheet(e)?.style.setProperty("translate", `0 ${way(e)}px`); },
    onPointerUp: end, onPointerCancel: end,
  };
  // prevented: a `<label>` around the field would open the list again
  const shade = { className: "ui-shade", onClick: (e: MouseEvent) => { e.stopPropagation(); e.preventDefault(); setOpen(false); } };
  const onOpenChange = (open: boolean, { event }: { event: Event }) => { if (open || !(event.target instanceof Element && event.target.matches(".ui-shade"))) setOpen(open); };
  return { grab, shade, onOpenChange };
}
