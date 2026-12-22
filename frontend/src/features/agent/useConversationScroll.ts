import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { nearEnd, streamResized, wasNearEnd } from "../../lib/agent";

/** How the conversation scrolls. A chat puts its newest question at the top (`turns` counts them), so an answer reads from its start and
 * nothing moves while it grows. A document's own chat (`follow`: Refine, a presentation) stays at its newest line instead. `less` and
 * `more` say whether something is hidden above and below, for the soft edges. */
export function useConversationScroll({ threadKey, turns, follow }: { threadKey: string; turns: number; follow: boolean }) {
  const scroller = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const atEnd = useRef(true); // the reader was near the end at the last scroll
  const [jump, setJump] = useState(false);
  const [edge, setEdge] = useState({ less: false, more: false });

  const onScroll = useCallback(() => {
    const el = scroller.current;
    if (!el) return;
    atEnd.current = nearEnd(el);
    if (atEnd.current) setJump(false);
    const next = { less: el.scrollTop > 2, more: el.scrollTop + el.clientHeight < el.scrollHeight - 2 };
    setEdge((e) => (e.less === next.less && e.more === next.more ? e : next));
  }, []);

  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const last = content.current?.querySelector<HTMLElement>(".ag-turn:last-child");
    if (follow) el.scrollTop = el.scrollHeight;
    else if (last && turns > 1) el.scrollTop += last.getBoundingClientRect().top - el.getBoundingClientRect().top - parseFloat(getComputedStyle(el).paddingTop || "0");
    else el.scrollTop = 0;
    atEnd.current = true;
    setJump(false);
    onScroll();
  }, [threadKey, turns, follow, onScroll]);

  useEffect(() => {
    const el = scroller.current;
    if (!el || !content.current) return;
    let prev = { scrollHeight: el.scrollHeight, clientHeight: el.clientHeight };
    const ro = new ResizeObserver(() => {
      if (follow) {
        const next = streamResized({ wasNearEnd: wasNearEnd(atEnd.current, el.scrollTop, prev), contentGrew: el.scrollHeight > prev.scrollHeight, boxShrank: el.clientHeight < prev.clientHeight, nowNearEnd: nearEnd(el) });
        if (next.scrollToEnd) el.scrollTop = el.scrollHeight;
        if (next.jump !== null) setJump(next.jump);
      }
      prev = { scrollHeight: el.scrollHeight, clientHeight: el.clientHeight };
      onScroll();
    });
    ro.observe(content.current);
    ro.observe(el);
    return () => ro.disconnect();
  }, [follow, onScroll]);

  function toLatest() {
    const el = scroller.current;
    const smooth = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    el?.scrollTo({ top: el.scrollHeight, behavior: smooth ? "smooth" : "auto" });
  }
  return { scroller, content, onScroll, edge, jump, toLatest };
}
