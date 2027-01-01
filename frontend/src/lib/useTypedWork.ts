import { useEffect, useRef, useState, type RefObject } from "react";

const TYPED = 'textarea, input:not([type]), input[type="text"]:not([data-day]), input[type="number"]';
type Typed = HTMLInputElement | HTMLTextAreaElement;

/** Whether a person typed into a text or number field of `root` and left it different from how it opened. Selects, choices, ticks and dates (also those typed as text, `data-day`) do not
 * count. Text that the app puts in counts only once the person changes that field. `typedIn(selector)` asks the same for the fields inside one part. */
export function useTypedWork(root: RefObject<HTMLElement | null>) {
  const [typed, setTyped] = useState(false);
  const probe = useRef<(inside?: string) => boolean>(() => false);
  useEffect(() => {
    const el = root.current;
    if (!el) return;
    const opened = new Map<Typed, string>(); // what each field held when the form opened or the field appeared
    const touched = new Set<Typed>();
    const note = () => el.querySelectorAll<Typed>(TYPED).forEach((f) => opened.has(f) || opened.set(f, f.value));
    probe.current = (inside) => [...touched].some((f) => f.isConnected && (!inside || f.closest(inside)) && f.value !== (opened.get(f) ?? ""));
    const changed = (e: Event) => {
      const field = e.target instanceof Element && el.contains(e.target) ? e.target.closest<Typed>(TYPED) : null;
      if (!field) return;
      touched.add(field);
      setTyped(probe.current());
    };
    note();
    const watcher = new MutationObserver(() => { note(); setTyped(probe.current()); }); // a part that goes away takes its typed fields with it
    watcher.observe(el, { childList: true, subtree: true });
    // On the document, after React's own listener: a state update before the controlled field's onChange would reset the field and drop the first input.
    const page = el.ownerDocument;
    page.addEventListener("input", changed);
    page.addEventListener("change", changed);
    return () => {
      watcher.disconnect();
      page.removeEventListener("input", changed);
      page.removeEventListener("change", changed);
    };
  }, [root]);
  return { typed, typedIn: (inside: string) => probe.current(inside) };
}
