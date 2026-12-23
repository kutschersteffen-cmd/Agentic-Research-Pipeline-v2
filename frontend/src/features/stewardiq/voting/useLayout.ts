import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { randomId } from "../../../lib/randomId";
import { votingApi, votingKeys } from "./api";
import { READY_MADE, copyOf, fromSaved, newWidget, type Page, type Widget } from "./layouts";

/** The layout that is open on a page: a ready-made one from the code, an own one from the server, or an empty one that is not saved.
 * The address names it (`layout`, a name or an id); changes stay in the browser until they are saved. */

export type Draft = {
  /** What the address said when the layout was opened. */
  key: string;
  title: string;
  /** The id of an own layout. */
  own: string | null;
  widgets: Widget[];
  edited: boolean;
  /** The address names a layout that does not exist (any more). */
  missing?: boolean;
};

/** The server takes at most so many. */
export const MOST_WIDGETS = 30;
export const EMPTY = "new";

const firstLayout = (page: Page) => Object.keys(READY_MADE[page])[0];

export function openLayout(page: Page, key: string): Draft | null {
  if (key === EMPTY) return { key, title: "New layout", own: null, widgets: [], edited: false };
  const make = READY_MADE[page][key];
  return make ? { key, title: key, own: null, widgets: make(), edited: false } : null;
}

/** Why a layout cannot be saved under this name, or null when it can. The own layout that is open keeps its name. */
export function nameTaken(name: string, page: Page, own: { id: string; title: string }[], open: string | null): string | null {
  const same = (title: string) => title.trim().toLowerCase() === name.trim().toLowerCase();
  const taken = Object.keys(READY_MADE[page]).some(same) || own.some((o) => o.id !== open && same(o.title));
  return taken ? "A layout with this name exists." : null;
}

/** `My overview` for the ready-made `Overview`; an own layout proposes its own name. */
export function proposedName({ title, own, key }: Draft): string {
  if (own) return title;
  if (key === EMPTY) return "My layout";
  return `My ${/^[A-Z][a-z]/.test(title) ? title.charAt(0).toLowerCase() + title.slice(1) : title}`;
}

export function useLayout(page: Page, asked: string | null, go: (layout: string | null) => void) {
  const client = useQueryClient();
  const [drafts, setDrafts] = useState<Partial<Record<Page, Draft>>>({});
  const list = useQuery({ queryKey: votingKeys.layouts, queryFn: votingApi.layouts });
  const own = (list.data ?? []).filter((l) => l.page === page);

  const key = asked ?? firstLayout(page);
  const kept = drafts[page]?.key === key ? drafts[page]! : null;
  const readyMade = kept ? null : openLayout(page, key);
  const id = kept || readyMade ? null : (own.find((l) => l.id === key || l.title === key)?.id ?? (list.data ? null : key));
  const stored = useQuery({ queryKey: votingKeys.layout(id ?? ""), queryFn: () => votingApi.layout(id!), enabled: id !== null && list.data !== undefined, retry: false });
  const loaded: Draft | null = id && stored.data ? { key, title: stored.data.title, own: id, widgets: stored.data.widgets.map(fromSaved), edited: false } : null;
  const missing = !kept && !readyMade && list.data !== undefined && (id === null || stored.isError);
  const instead = missing ? openLayout(page, firstLayout(page)) : null;
  const fresh = readyMade ?? loaded ?? (instead && { ...instead, missing: true });
  // The widgets get their ids when a layout is opened, so what was opened is kept from the first render on.
  if (!kept && fresh) setDrafts((d) => ({ ...d, [page]: { ...fresh, key } }));
  const draft = kept;

  const put = (next: Draft) => setDrafts((d) => ({ ...d, [page]: next }));
  const change = (widgets: Widget[]) => draft && put({ ...draft, widgets, edited: true });
  const open = (layout: string) => {
    setDrafts((d) => ({ ...d, [page]: undefined }));
    go(layout === firstLayout(page) ? null : layout);
  };

  return {
    draft, own,
    error: list.error as Error | null,
    open,
    change,
    add: () => { const w = newWidget(page); change([...draft!.widgets, w]); return w.id; },
    duplicate: (w: Widget) => { const at = draft!.widgets.indexOf(w) + 1; change([...draft!.widgets.slice(0, at), copyOf(w), ...draft!.widgets.slice(at)]); },
    remove: (w: Widget) => change(draft!.widgets.filter((x) => x !== w)),
    save: async (name: string) => {
      const title = name.trim();
      const target = draft!.own && draft!.title === title ? draft!.own : randomId();
      await votingApi.saveLayout(target, page, title, draft!.widgets);
      put({ key: target, title, own: target, widgets: draft!.widgets, edited: false });
      go(target);
      client.removeQueries({ queryKey: votingKeys.layout(target) });
      await client.invalidateQueries({ queryKey: votingKeys.layouts, exact: true });
    },
    removeOwn: async () => {
      await votingApi.removeLayout(draft!.own!);
      open(firstLayout(page));
      await client.invalidateQueries({ queryKey: votingKeys.layouts, exact: true });
    },
  };
}
export type Layout = ReturnType<typeof useLayout>;
