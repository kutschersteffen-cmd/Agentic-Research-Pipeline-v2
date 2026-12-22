import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import "../../../styles/widgets.css";
import type { WidgetWidth } from "./EditWidgetPanel";

/** A grid of widgets that can be moved: by the grip with mouse, pen or finger, or with the arrow keys while the grip has the focus. */

type Item = { id: string; title: string; width: WidgetWidth };
type Drag = { id: string; title: string; /** Where it would land: before or after this widget. */ target: string | null; after: boolean };

/** This close to the upper or lower edge of the scrolling area, a drag scrolls it. */
const EDGE = 60;
const SCROLL_STEP = 12;

/** The ids with `id` taken out and put before or after `target`. */
export function moved(ids: string[], id: string, target: string, after: boolean): string[] {
  const rest = ids.filter((other) => other !== id);
  rest.splice(rest.indexOf(target) + (after ? 1 : 0), 0, id);
  return rest;
}

export function WidgetGrid<T extends Item>({ items, onOrder, children }: {
  items: T[];
  /** The ids in their new order. */
  onOrder: (ids: string[]) => void;
  /** One widget; it puts the grip into its head. */
  children: (item: T, grip: ReactNode) => ReactNode;
}) {
  const grid = useRef<HTMLDivElement>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const pointer = useRef({ x: 0, y: 0 });
  const chip = useRef<HTMLDivElement>(null);
  const ids = items.map((item) => item.id);

  const aim = () => {
    const { x, y } = pointer.current;
    if (chip.current) chip.current.style.translate = `${x + 12}px ${y + 12}px`;
    const cell = document.elementFromPoint(x, y)?.closest<HTMLElement>("[data-widget]");
    setDrag((d) => {
      if (!d) return null;
      if (!cell || !grid.current?.contains(cell) || cell.dataset.widget === d.id) return { ...d, target: null };
      const box = cell.getBoundingClientRect();
      const wholeRow = box.width > grid.current.clientWidth * 0.7;
      const after = wholeRow ? y > box.top + box.height / 2 : x > box.left + box.width / 2;
      return { ...d, target: cell.dataset.widget ?? null, after };
    });
  };
  const latestAim = useRef(aim);
  latestAim.current = aim;

  const dragging = drag !== null;
  useEffect(() => {
    if (!dragging) return;
    const cancel = (e: globalThis.KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopImmediatePropagation();
      setDrag(null);
    };
    const scroller = scrollerOf(grid.current);
    let frame = requestAnimationFrame(function step() {
      const by = scrollStep(scroller, pointer.current.y);
      if (by) { scroller.scrollTop += by; latestAim.current(); }
      frame = requestAnimationFrame(step);
    });
    document.addEventListener("keydown", cancel, true);
    document.body.classList.add("wg-dragging");
    latestAim.current();
    return () => {
      cancelAnimationFrame(frame);
      document.removeEventListener("keydown", cancel, true);
      document.body.classList.remove("wg-dragging");
    };
  }, [dragging]);

  const start = (item: T) => (e: PointerEvent<HTMLButtonElement>) => {
    if (e.button) return;
    e.preventDefault();
    e.currentTarget.focus({ preventScroll: true });
    e.currentTarget.setPointerCapture(e.pointerId);
    pointer.current = { x: e.clientX, y: e.clientY };
    setDrag({ id: item.id, title: item.title, target: null, after: false });
  };
  const follow = (e: PointerEvent) => {
    if (!drag) return;
    pointer.current = { x: e.clientX, y: e.clientY };
    aim();
  };
  const drop = () => {
    if (drag?.target) onOrder(moved(ids, drag.id, drag.target, drag.after));
    setDrag(null);
  };
  const step = (id: string) => (e: KeyboardEvent<HTMLButtonElement>) => {
    const by = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[e.key];
    if (!by) return;
    e.preventDefault();
    const target = ids[ids.indexOf(id) + by];
    if (!target) return;
    const grip = e.currentTarget;
    onOrder(moved(ids, id, target, by > 0));
    requestAnimationFrame(() => { grip.focus({ preventScroll: true }); grip.closest("[data-widget]")?.scrollIntoView({ block: "nearest" }); });
  };

  return (
    <div className="wg-grid" ref={grid}>
      {items.map((item) => {
        const lands = drag?.target === item.id && (drag.after ? " wg-after" : " wg-before");
        return (
          <div key={item.id} data-widget={item.id} className={`wg-cell wg-w${item.width}${drag?.id === item.id ? " wg-dragged" : ""}${lands || ""}`}>
            {children(item, (
              <button type="button" className="wg-grip" aria-label={`Move ${item.title}`} title="Drag to move, or use the arrow keys"
                onPointerDown={start(item)} onPointerMove={follow} onPointerUp={drop} onPointerCancel={() => setDrag(null)} onKeyDown={step(item.id)}>⠿</button>
            ))}
          </div>
        );
      })}
      {drag && createPortal(<div className="wg-chip" ref={chip} aria-hidden="true">{drag.title}</div>, document.body)}
    </div>
  );
}

function scrollerOf(element: Element | null): Element {
  for (let e = element; e; e = e.parentElement)
    if (e.scrollHeight > e.clientHeight + 2 && ["auto", "scroll"].includes(getComputedStyle(e).overflowY)) return e;
  return document.scrollingElement ?? document.documentElement;
}

function scrollStep(scroller: Element, y: number): number {
  const box = scroller.getBoundingClientRect();
  if (y < Math.max(box.top, 0) + EDGE) return -SCROLL_STEP;
  return y > Math.min(box.bottom, window.innerHeight) - EDGE ? SCROLL_STEP : 0;
}
