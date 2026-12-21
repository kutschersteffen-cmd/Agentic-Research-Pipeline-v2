import { useCallback, useSyncExternalStore, type ReactNode } from "react";
import { createPortal } from "react-dom";

/** A pane of the context panel whose content keeps its state in the page that owns it (Theme Lab's inspector: override form, section
 * reader). The page publishes `<PanelHost id>` as the pane's content, which is the same element on every render, so publishing never
 * repeats; the page then draws the real content into the host with `<PanelPortal id>` while the pane is shown. */
const hosts = new Map<string, HTMLElement>();
const listeners = new Set<() => void>();
const notify = () => listeners.forEach((l) => l());

export function PanelHost({ id, className }: { id: string; className?: string }) {
  const ref = useCallback((el: HTMLDivElement | null) => {
    if (el) hosts.set(id, el);
    else hosts.delete(id);
    notify();
  }, [id]);
  return <div className={className} ref={ref} />;
}

function useHost(id: string) {
  return useSyncExternalStore(
    (l) => { listeners.add(l); return () => { listeners.delete(l); }; },
    () => hosts.get(id) ?? null,
  );
}

/** `children`, drawn into the pane `id` of the context panel; nothing while that pane is not shown. */
export function PanelPortal({ id, children }: { id: string; children: ReactNode }) {
  const host = useHost(id);
  return host ? createPortal(children, host) : null;
}
