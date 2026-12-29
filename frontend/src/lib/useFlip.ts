import { useLayoutEffect, useRef, type RefObject } from "react";

const DUR = 240; // --dur-slow
const EASE = "cubic-bezier(0.4, 0, 0.2, 1)"; // --ease

/** Lets the children of `list` glide from where they stood to where they stand now; each has a `data-flip` name, and a bar in it (`<i>`) grows
 * from its former width. Nothing glides under reduced motion or where the browser has no animations (jsdom). */
export function useFlip(list: RefObject<HTMLElement | null>, order: string) {
  const before = useRef(new Map<string, { top: number; bar: string }>());
  useLayoutEffect(() => {
    const calm = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const now = new Map<string, { top: number; bar: string }>();
    const rows = [...(list.current?.querySelectorAll<HTMLElement>("[data-flip]") ?? [])];
    const base = list.current?.getBoundingClientRect().top ?? 0;
    for (const row of rows) now.set(row.dataset.flip!, { top: row.getBoundingClientRect().top - base, bar: row.querySelector<HTMLElement>("i")?.style.width ?? "" });
    if (!calm) for (const row of rows) {
      const [was, is] = [before.current.get(row.dataset.flip!), now.get(row.dataset.flip!)!];
      if (!was || !row.animate) continue;
      if (was.top !== is.top) row.animate([{ transform: `translateY(${was.top - is.top}px)` }, { transform: "none" }], { duration: DUR, easing: EASE });
      if (was.bar !== is.bar) row.querySelector("i")?.animate([{ width: was.bar }, { width: is.bar }], { duration: DUR, easing: EASE });
    }
    before.current = now;
  }, [list, order]);
}
