import "./ui.css";
import { useEffect, useLayoutEffect, useRef, useState } from "react";

const HOVER_MS = 400;
const GAP = 6;
/** `Search or ask (Ctrl K)`: the words, then the keys. */
const KEYS = /^(.*) \(((?:(?:Ctrl|Alt|Shift) )+\w|\/)\)$/;

/** A name that stands nowhere on the screen (the icons of the rail) comes sooner than an explanation. */
const NAME_MS = 120;

/** The one tooltip of the app: it shows the `title` of what the pointer rests on or the keyboard reaches. While it does, the element has no
 * `title`, else the browser would show its own as well. An element with `data-icon-name`, an icon without a visible name, shows that name first and
 * has the tooltip at its right. */
export function Tooltips() {
  const [tip, setTip] = useState<{ of: Element; text: string } | null>(null);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let held: { of: Element; text: string; shown?: boolean; lent?: string; name: string | null } | null = null;
    let timer = 0;
    const drop = () => {
      clearTimeout(timer);
      if (!held) return;
      if (held.shown) {
        if (held.text && !held.of.hasAttribute("title")) held.of.setAttribute("title", held.text);
        if (held.lent) held.of.removeAttribute(held.lent);
        setTip(null);
      }
      held = null;
    };
    const show = () => {
      if (!held) return;
      const { of, text, name } = held;
      held.shown = true;
      // What its title told a screen reader, as its only name or as its description, it keeps while the title is away.
      const nameless = !of.hasAttribute("aria-label") && !of.textContent?.trim();
      held.lent = nameless ? "aria-label" : !text || of.hasAttribute("aria-describedby") ? undefined : "aria-describedby";
      if (held.lent) of.setAttribute(held.lent, nameless ? text : "tooltip");
      of.removeAttribute("title");
      setTip({ of, text: [name, text].filter(Boolean).join(", ") });
    };
    const take = (target: EventTarget | null, wait: number) => {
      const of = target instanceof Element ? target.closest("[title]:not(iframe), [data-icon-name]") : null;
      const text = of?.getAttribute("title") ?? "";
      const name = of?.getAttribute("data-icon-name") ?? null;
      if (held && target instanceof Node && held.of.contains(target) && !(of && held.of.contains(of))) return;
      drop();
      if (!of || !(text || name)) return;
      held = { of, text, name };
      if (wait) timer = window.setTimeout(show, name ? NAME_MS : wait);
      else show();
    };
    const over = (e: PointerEvent) => { if (e.pointerType !== "touch") take(e.target, HOVER_MS); };
    const focus = (e: FocusEvent) => { if (e.target instanceof Element && e.target.matches(":focus-visible")) take(e.target, 0); };
    const key = (e: KeyboardEvent) => { if (["Escape", "Enter", " "].includes(e.key)) drop(); }; // a press by key ends it as one by pointer does
    document.addEventListener("pointerover", over);
    document.addEventListener("focusin", focus);
    document.addEventListener("focusout", drop);
    document.addEventListener("pointerdown", drop);
    document.documentElement.addEventListener("pointerleave", drop);
    document.addEventListener("scroll", drop, true);
    document.addEventListener("keydown", key);
    return () => {
      drop();
      document.removeEventListener("pointerover", over);
      document.removeEventListener("focusin", focus);
      document.removeEventListener("focusout", drop);
      document.removeEventListener("pointerdown", drop);
      document.documentElement.removeEventListener("pointerleave", drop);
      document.removeEventListener("scroll", drop, true);
      document.removeEventListener("keydown", key);
    };
  }, []);

  useLayoutEffect(() => {
    const el = box.current;
    if (!tip || !el) return;
    el.showPopover?.(); // jsdom has none
    const at = tip.of.getBoundingClientRect();
    const own = el.getBoundingClientRect();
    if (tip.of.hasAttribute("data-icon-name")) {
      el.style.top = `${Math.max(GAP, at.top + (at.height - own.height) / 2)}px`;
      el.style.left = `${at.right + GAP}px`;
      return;
    }
    const above = at.top - own.height - GAP;
    el.style.top = `${above < GAP ? at.bottom + GAP : above}px`;
    el.style.left = `${Math.max(GAP, Math.min(at.left + (at.width - own.width) / 2, window.innerWidth - own.width - GAP))}px`;
  }, [tip]);

  if (!tip) return null;
  const [, words = tip.text, keys] = KEYS.exec(tip.text) ?? [];
  return <div key={tip.text} className="tooltip" id="tooltip" role="tooltip" popover="manual" ref={box}>{words}{keys && <kbd>{keys}</kbd>}</div>;
}
