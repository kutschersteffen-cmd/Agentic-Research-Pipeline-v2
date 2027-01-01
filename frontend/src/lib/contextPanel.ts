import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { modalOpen } from "./keys";
import { dropOverlay, pushOverlay, topOverlay } from "./overlays";
import { PANE_DEFAULT, PANE_MAX, PANE_MIN, usePaneWidth } from "./paneWidth";
import { useNarrow } from "./useNarrow";

/** The context panel on the right of every app page (spec context-panel). From 1101 px it is a column of the page grid that pushes
 * the page; below that it lies over the page and `Escape` closes it. It starts closed: a pick (or the person) opens it, and an open
 * the person did not ask for ends with the route (Steffen 2026-12-15: "closed until a pick, pushes the page, no overlay").
 */
export const PANEL_DOCKED = "(min-width: 1101px)";
export const PANEL_MIN = PANE_MIN;
export const PANEL_MAX = PANE_MAX;
export const PANEL_DEFAULT = PANE_DEFAULT;
const PANEL_KEY = "arp.ctxPanel";

export type PanelTab = "source" | "checks" | "trace" | "thread" | "slide" | "answer" | "library" | "ask";
export const PANEL_TAB_LABEL: Record<PanelTab, string> = {
  source: "Source", checks: "Checks", trace: "Trace", thread: "Thread", slide: "Slide", answer: "Answer", library: "Library", ask: "Ask",
};
/** The order a selection's tabs show in; `Ask` is always last. */
export const PANEL_TAB_ORDER: Exclude<PanelTab, "ask">[] = ["thread", "slide", "answer", "library", "source", "checks", "trace"];

/** What a page's selection shows in the panel: a head and the content of the tabs it has (`Ask` is always there). */
export type PanelSelection = {
  title: string;
  detail?: string;
  /** Decision controls and the like, in the head under the title. */
  actions?: ReactNode;
  /** The actions decide on what the tabs show: they stand below a line under the framed content, always in view. */
  actionsAtFoot?: boolean;
  /** A small chart under the title (the ledger value's years). */
  chart?: ReactNode;
  /** Shown above the chat in the Ask tab (what Ask ARP says about this page's work). */
  ask?: ReactNode;
  tabs: Partial<Record<Exclude<PanelTab, "ask">, ReactNode>>;
  /** Tabs named for what the selection is (`Item`, `Position`, `Run` …; spec research-workbench, decision 9). They come before
   * `Source`, `Checks` and `Trace`, and the first one is open when the person has chosen no tab. */
  panes?: { id: string; label: string; content: ReactNode }[];
  /** The pane a new selection (or a change of this field) opens on instead of the first one. */
  opensOn?: string;
  /** Opt-in: `Escape` (focus outside input, select and textarea, on the page or in the panel) calls this; the page clears its
   * selection. Selections without it ignore `Escape` (spec design-studio-linear decision 6). */
  clearOnEscape?: () => void;
};

type Prefs = { open: boolean };
const DEFAULT: Prefs = { open: false };

/** The button that opened the panel is gone once it shows, and the panel's own buttons are gone once it closes: keyboard focus would
 * fall to the top of the page. When it did, put it on `selector` after the next render. */
function focusIfLost(selector: string) {
  requestAnimationFrame(() => {
    for (const e of document.querySelectorAll<HTMLElement>(selector)) {
      if (document.activeElement && document.activeElement !== document.body) return;
      e.focus(); // does nothing on a button that is hidden at this width
    }
  });
}

const inField = (t: EventTarget | null) => t instanceof HTMLElement && (t.isContentEditable || ["INPUT", "SELECT", "TEXTAREA"].includes(t.tagName));

function readPrefs(): Prefs {
  try {
    const raw = JSON.parse(localStorage.getItem(PANEL_KEY) ?? "null");
    return { open: raw?.open === true };
  } catch {
    return DEFAULT;
  }
}

function store(key: string, value: string | null) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    /* storage blocked: the choice lasts until the tab closes */
  }
}

export type ContextPanelState = ReturnType<typeof useContextPanel>;

/** The panel's width (kept per `workspace`), open state, tab and selection, kept in the app shell so they survive page changes. */
export function useContextPanel(workspace = "app") {
  const { width, setWidth, reset: resetWidth } = usePaneWidth(workspace);
  const docked = useNarrow(PANEL_DOCKED);
  const [prefs, setPrefs] = useState(readPrefs);
  const [overlay, setOverlay] = useState(false); // below 1101 px: open now, never remembered
  const [byPage, setByPage] = useState(false); // docked: a pick opened it; it lasts until the route changes, never remembered
  const [chosen, setChosen] = useState<string | null>(null);
  const [selection, setSelection] = useState<PanelSelection | null>(null);
  const shown = docked ? prefs.open || byPage : overlay;
  // A new selection with named tabs opens on its first one, whatever tab the last selection had open.
  const paneKey = selection?.panes?.length ? selection.title : null;
  const opensOn = selection?.opensOn ?? null;
  useEffect(() => { if (paneKey !== null) setChosen(opensOn); }, [paneKey, opensOn]);
  const returnTo = useRef<HTMLElement | null>(null);
  const pageOpened = useRef(false); // the overlay was opened by a page's pick, not by a person

  const update = useCallback((next: Partial<Prefs>) => {
    setPrefs((p) => {
      const merged = { ...p, ...next };
      store(PANEL_KEY, JSON.stringify(merged));
      return merged;
    });
  }, []);
  const setOpen = useCallback((open: boolean, byPerson = true) => {
    if (!docked) { setOverlay(open); pageOpened.current = open && !byPerson; }
    else if (byPerson || !open) { update({ open }); setByPage(false); }
    else setByPage(true);
  }, [docked, update]);

  /** `byPerson`: the rail button, the key or an Ask button (remembered while docked). A page's pick opens it for the route only. */
  const show = useCallback((tab?: string, byPerson = true) => {
    if (tab) setChosen(tab);
    if (shown) { // another pick beside the open panel: closing goes back to this one, not to the first
      const from = document.activeElement;
      if (from instanceof HTMLElement && from !== document.body && !from.closest(".ctx-panel")) returnTo.current = from;
      return;
    }
    returnTo.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setOpen(true, byPerson);
    // A panel the page opens on load took no button away, so it takes no focus either.
    if (returnTo.current && returnTo.current !== document.body) focusIfLost('.ctx-tabs [aria-selected="true"]');
  }, [shown, setOpen]);
  const showForPage = useCallback((tab?: string) => show(tab, false), [show]);
  /** A route change ends an open no person asked for; `keepColumn`: only the one lying over the page. */
  const closeForRoute = useCallback((keepColumn = false) => {
    if (!keepColumn) setByPage(false);
    if (pageOpened.current) { setOverlay(false); pageOpened.current = false; }
  }, []);
  /** A page that is read with its panel beside it opens it as a column; below 1101 px it stays closed until asked for. */
  const openForRoute = useCallback(() => setByPage(true), []);
  const hide = useCallback(() => {
    setOpen(false);
    if (returnTo.current?.isConnected) returnTo.current.focus();
    returnTo.current = null;
    focusIfLost("[data-opens-panel], .wb-rail-more > button");
  }, [setOpen]);

  // Ctrl+Alt+B closes or opens the panel.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey && e.altKey && (e.code === "KeyB" || e.key.toLowerCase() === "b")) || modalOpen()) return;
      e.preventDefault();
      if (shown) hide();
      else show();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [shown, show, hide]);

  // A selection that opted in (`clearOnEscape`) is cleared by Esc from anywhere but a field. Over the page, Esc closes the panel too.
  const clearOnEscape = selection?.clearOnEscape;
  const lying = shown && !docked;
  useEffect(() => {
    if (!clearOnEscape || lying) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || modalOpen() || topOverlay() || inField(e.target)) return;
      e.preventDefault();
      clearOnEscape();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [clearOnEscape, lying]);

  // Over the page, Esc closes it, but only when it is the overlay opened last (the wait chart may sit above it).
  useEffect(() => {
    if (!lying) return;
    pushOverlay("panel");
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || topOverlay() !== "panel" || modalOpen()) return;
      e.preventDefault(); // one Esc closes one panel
      if (clearOnEscape && !inField(e.target)) clearOnEscape();
      hide();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      dropOverlay("panel");
    };
  }, [lying, hide, clearOnEscape]);

  return {
    docked, shown, width, chosen, selection,
    show, showForPage, hide, closeForRoute, openForRoute, setSelection,
    setTab: setChosen,
    setWidth, resetWidth,
  };
}

/** What a page needs from the panel: to publish its selection. Pages rendered without the app shell publish into nothing. */
export const PanelSelectionContext = createContext<(selection: PanelSelection | null) => void>(() => undefined);

/** Lets a page open the panel on one of its tabs (the verdict screen's `source` button). */
export const PanelShowContext = createContext<(tab?: string) => void>(() => undefined);

/** Lets a page close the panel lying over it (the Agent's Ask chip, which sends text to the composer underneath). */
export const PanelHideContext = createContext<() => void>(() => undefined);

/** Publish this page's selection to the panel while the page is shown (`null`: nothing selected). Memoise the selection:
 * a new object on every render would publish on every render. */
export function useContextSelection(selection: PanelSelection | null) {
  const publish = useContext(PanelSelectionContext);
  const burst = useRef(0);
  // A layout effect, so the shell shows the selection in the same frame as the click that made it: an `Escape` pressed right after
  // the click would otherwise close the panel before the selection arrived, and the page would keep its selection.
  useLayoutEffect(() => {
    // The shell renders the page inline, so each publish re-renders it. A memo with a new array, Map or object among its inputs
    // then publishes again and again, all within one task, until React stops the screen ("Maximum update depth", audit F1-01 to
    // F1-03). A person changes a selection a few times per task at most: past PUBLISH_BURST_LIMIT the page has a loop, so stop
    // publishing (the panel shows nothing for this page) and say which page it was, instead of crashing the screen.
    if (selection && burst.current++ === 0) setTimeout(() => { burst.current = 0; }, 0);
    if (selection && burst.current > PUBLISH_BURST_LIMIT) {
      if (burst.current === PUBLISH_BURST_LIMIT + 1) console.error(`Context panel: "${selection.title}" is published on every render; a memo it depends on has an unstable input. Not publishing it.`);
      return () => publish(null);
    }
    publish(selection);
    return () => publish(null);
  }, [publish, selection]);
}

const PUBLISH_BURST_LIMIT = 15;

/** Whether the panel is open now (a page that toggles its selection must reopen a closed panel instead). */
export const PanelShownContext = createContext(true);

/** A stable function that opens the panel on its `Source` tab: call it from every action that opens a source, also for
 * the one already open (the person may have closed the panel with its ×). */
export function useShowSource() {
  const show = useContext(PanelShowContext);
  const latest = useRef(show); // `show` changes whenever the panel opens or closes
  latest.current = show;
  return useCallback(() => latest.current("source"), []);
}

/** A stable function that opens the panel on the tab it shows: call it when a row is picked, so a panel that is closed (below
 * 1600 px it starts closed) shows the row's details. */
export function useShowPanel() {
  const show = useContext(PanelShowContext);
  const latest = useRef(show);
  latest.current = show;
  return useCallback(() => latest.current(), []);
}

/** A table row's click for a page whose picked row opens in the panel: the pick opens the panel (it starts closed),
 * and a click on the picked row clears it, unless the panel is closed: then it opens again on that row. */
export function useRowPick() {
  const show = useShowPanel();
  const shown = useContext(PanelShownContext);
  return useCallback((on: boolean, select: () => void, clear: () => void) => {
    if (on && shown) clear();
    else { select(); show(); }
  }, [shown, show]);
}
