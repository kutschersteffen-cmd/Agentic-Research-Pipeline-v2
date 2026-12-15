import { useLayoutEffect, useSyncExternalStore, type ReactNode } from "react";

// The list pane of an object area (spec research-workbench, slice 8): the page owns the data, so the page publishes the pane's content
// and the app shell draws it in the pane's column. Same hand-over as the Agent's stage in the context panel.
const slot: { node: ReactNode; subs: Set<() => void> } = { node: null, subs: new Set() };
const publish = (node: ReactNode) => {
  slot.node = node; // a new element each time, so it is its own snapshot
  slot.subs.forEach((cb) => cb());
};
const subscribe = (cb: () => void) => {
  slot.subs.add(cb);
  return () => void slot.subs.delete(cb);
};

/** Show `node` in the list pane while the page is mounted. A layout effect, so the pane is never a render behind the page. */
export function usePublishList(node: ReactNode) {
  useLayoutEffect(() => publish(node));
  useLayoutEffect(() => () => publish(null), []);
}

/** The list pane of an area whose page publishes its content: the area's name, then what the page published. `onPick` runs when a link
 * is followed (a phone then shows the page, not the list). */
export function SlotListPane({ name, onPick }: { name: string; onPick: () => void }) {
  const node = useSyncExternalStore(subscribe, () => slot.node);
  return (
    <aside className="wb-list" aria-label={name} onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <h2>{name}</h2>
      {node}
    </aside>
  );
}
