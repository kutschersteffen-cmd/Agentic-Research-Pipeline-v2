import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import "../../../styles/widgets.css";
import { WIDTH_LABEL, moved, nearestWidth, type WidgetWidth } from "./grid";

/** Widgets in rows of six columns. A grip moves a widget (mouse, finger or arrow keys), the corner changes its width in steps;
 * Escape cancels both. The grid knows nothing about what the widgets show: the page draws them and keeps their order and widths. */

export type GridItem = {
  id: string;
  title: string;
  width: WidgetWidth;
  /** The widths the corner offers. */
  widths: readonly WidgetWidth[];
};
export type Placed = { id: string; width: WidgetWidth };

type Props = {
  items: GridItem[];
  /** The new order and widths, once a move or a change of width is finished. */
  onChange: (placed: Placed[]) => void;
  /** Draws one widget; `grip` belongs at the start of its title line. */
  children: (id: string, grip: ReactNode) => ReactNode;
};

/** What the pointer does right now. `to` is the place among the other widgets where the moved one would land. */
type Move = { kind: "move"; id: string; to: number };
type Resize = { kind: "resize"; id: string; width: WidgetWidth };

const COLUMNS = 6;
const STARTS_AFTER = 5; // pixels; a click on the grip is no move
const EDGE = 70; // so near to the top or the bottom of the screen the page scrolls while a widget is moved

const placedOf = (items: GridItem[]): Placed[] => items.map(({ id, width }) => ({ id, width }));

/** Where a widget dropped at the pointer lands: before or after the nearest other one. `own` is the box it still stands in. */
function placeAt(x: number, y: number, boxes: DOMRect[], own: DOMRect): number {
  const away = (b: DOMRect) => Math.hypot(Math.max(b.left - x, 0, x - b.right), Math.max(b.top - y, 0, y - b.bottom));
  const nearest = boxes.reduce((best, b, i) => (away(b) < away(boxes[best]) ? i : best), 0);
  const box = boxes[nearest];
  if (!box) return 0;
  const alone = ![...boxes, own].some((b) => b !== box && b.top < box.bottom && b.bottom > box.top);
  const after = alone ? y > box.top + box.height / 2 : x > box.left + box.width / 2;
  return nearest + (after ? 1 : 0);
}

function scrollParent(el: HTMLElement): Element {
  for (let p = el.parentElement; p; p = p.parentElement) if (/auto|scroll/.test(getComputedStyle(p).overflowY) && p.scrollHeight > p.clientHeight) return p;
  return document.documentElement;
}

export function WidgetGrid({ items, onChange, children }: Props) {
  const grid = useRef<HTMLDivElement>(null);
  const [active, setActive] = useState<Move | Resize | null>(null);
  const [said, setSaid] = useState("");
  const help = useId();
  const refocus = useRef<string | null>(null); // moving a node in the page takes the focus from its grip
  const stop = useRef<(() => void) | null>(null);
  useEffect(() => () => stop.current?.(), []);

  const cellOf = (id: string) => grid.current?.querySelector<HTMLElement>(`:scope > [data-cell="${CSS.escape(id)}"]`);
  useLayoutEffect(() => {
    if (!refocus.current) return;
    cellOf(refocus.current)?.querySelector<HTMLElement>(".wg-grip")?.focus();
    refocus.current = null;
  });

  const move = (item: GridItem, to: number) => {
    if (to < 0 || to >= items.length || items[to].id === item.id) return;
    onChange(placedOf(moved(items, item.id, to)));
    setSaid(`${item.title} is now widget ${to + 1} of ${items.length}.`);
  };

  /** Follows the pointer until it is released, which keeps the result, or Escape is pressed, which drops it. */
  const follow = <T extends Move | Resize>(e: ReactPointerEvent, next: (e: { clientX: number; clientY: number }) => T | null, keep: (last: T) => void) => {
    if (e.button !== 0) return;
    e.preventDefault();
    (e.currentTarget as HTMLElement).focus?.();
    let last: T | null = null;
    let at = { clientX: e.clientX, clientY: e.clientY };
    const start = at;
    const page = scrollParent(grid.current!);
    const update = () => {
      if (!last && Math.hypot(at.clientX - start.clientX, at.clientY - start.clientY) < STARTS_AFTER) return;
      const now = next(at);
      if (now && JSON.stringify(now) !== JSON.stringify(last)) setActive((last = now));
    };
    const onMove = (ev: PointerEvent) => { at = ev; update(); };
    const scroll = setInterval(() => {
      if (last?.kind !== "move") return;
      const by = at.clientY < EDGE ? -14 : at.clientY > window.innerHeight - EDGE ? 14 : 0;
      if (by) { page.scrollTop += by; update(); }
    }, 16);
    const end = () => {
      clearInterval(scroll);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", end);
      window.removeEventListener("keydown", onKey, true);
      stop.current = null;
      setActive(null);
    };
    const onUp = () => { const result = last; end(); if (result) keep(result); };
    const onKey = (ev: globalThis.KeyboardEvent) => { if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); end(); } };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", end);
    window.addEventListener("keydown", onKey, true);
    stop.current = end;
  };

  const startMove = (e: ReactPointerEvent, item: GridItem) => {
    const others = items.filter((i) => i.id !== item.id);
    follow<Move>(e, (at) => ({ kind: "move", id: item.id, to: placeAt(at.clientX, at.clientY, others.map((o) => cellOf(o.id)!.getBoundingClientRect()), cellOf(item.id)!.getBoundingClientRect()) }),
      (last) => move(item, last.to));
  };
  const startResize = (e: ReactPointerEvent, item: GridItem) => {
    follow<Resize>(e, (at) => {
      const left = cellOf(item.id)!.getBoundingClientRect().left;
      return { kind: "resize", id: item.id, width: nearestWidth((COLUMNS * (at.clientX - left)) / grid.current!.clientWidth, item.widths) };
    }, (last) => last.width !== item.width && onChange(placedOf(items).map((p) => (p.id === item.id ? { ...p, width: last.width } : p))));
  };
  const onKey = (e: KeyboardEvent, item: GridItem) => {
    const by = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[e.key];
    if (!by) return;
    e.preventDefault();
    refocus.current = item.id;
    move(item, items.findIndex((i) => i.id === item.id) + by);
  };

  const others = active?.kind === "move" ? items.filter((i) => i.id !== active.id) : [];
  const marker = (id: string) => {
    if (active?.kind !== "move") return undefined;
    if (others[active.to]?.id === id) return "before";
    return active.to === others.length && others.at(-1)?.id === id ? "after" : undefined;
  };
  return (
    <div className="wg-grid-place">
      <div className="wg-grid" ref={grid} data-active={active?.kind}>
        {items.map((item) => {
          const resizing = active?.kind === "resize" && active.id === item.id ? active.width : null;
          return (
            <div key={item.id} className="wg-cell" data-cell={item.id} data-width={resizing ?? item.width} data-drop={marker(item.id)}
              data-state={active?.id === item.id ? active.kind : undefined}>
              {children(item.id, (
                <button type="button" className="wg-grip" aria-label={`Move ${item.title}`} aria-describedby={help}
                  onPointerDown={(e) => startMove(e, item)} onKeyDown={(e) => onKey(e, item)}>
                  <svg viewBox="0 0 10 16" width="10" height="16" fill="currentColor" aria-hidden="true">
                    {[2, 8, 14].map((y) => <g key={y}><circle cx="2" cy={y} r="1.5" /><circle cx="8" cy={y} r="1.5" /></g>)}
                  </svg>
                </button>
              ))}
              {item.widths.length > 1 && <span className="wg-corner" aria-hidden="true" onPointerDown={(e) => startResize(e, item)} />}
              {resizing && <span className="wg-width" aria-hidden="true">{WIDTH_LABEL[resizing]}</span>}
            </div>
          );
        })}
      </div>
      <span id={help} hidden>Drag, or press the arrow keys, to move the widget.</span>
      <span className="wg-said" role="status">{said}</span>
    </div>
  );
}
