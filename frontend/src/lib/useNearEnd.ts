import { useEffect, useRef } from "react";

/** Calls `onNear` when the element is on screen (or just below it) and `enabled`: the next rows of a list that scrolls in its own window. */
export function useNearEnd(onNear: () => void, enabled: boolean) {
  const end = useRef<HTMLDivElement>(null);
  const latest = useRef(onNear);
  latest.current = onNear;
  useEffect(() => {
    const el = end.current;
    if (!enabled || !el || typeof IntersectionObserver === "undefined") return;
    const box = el.closest(".scroll-box");
    const root = box && box.scrollHeight > box.clientHeight ? box : null; // on a phone the page scrolls, not the table
    const watch = new IntersectionObserver((entries) => entries.some((e) => e.isIntersecting) && latest.current(), { root, rootMargin: "200px" });
    watch.observe(el);
    return () => watch.disconnect();
  }, [enabled]);
  return end;
}
