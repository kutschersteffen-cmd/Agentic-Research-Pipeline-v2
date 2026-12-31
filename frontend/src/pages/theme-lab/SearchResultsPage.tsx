import { useEffect, useRef } from "react";
import type { SendUniverse } from "../../components/SendPanel";
import { PAGES, machineHref, searchHref, type TabId } from "../theme-builder/address";
import { Note, StepPage, TabBarContext } from "../theme-builder/parts";
import { refOf, type ThemeState } from "../theme-builder/themeApi";
import { TABS, isShown, resolveTab, waitingTab, type TabDef } from "./tabs";

const TITLE = PAGES[2][1];

function Badge({ tab, theme }: { tab: TabDef; theme: ThemeState }) {
  const n = tab.useBadge?.(theme) ?? 0; // a hook: this small component is why it may read the server
  return n > 0 ? <span className="tab-badge">{n}</span> : null;
}

/** The tabs of Search & Results as links, so each has its own address. */
function TabBar({ theme, active }: { theme: ThemeState; active: TabId }) {
  const ref = refOf(theme);
  const bar = useRef<HTMLElement>(null);
  // On a phone the bar scrolls sideways: the open tab is brought into view, and the page does not move (scrollIntoView would).
  useEffect(() => {
    const nav = bar.current, tab = nav?.querySelector<HTMLElement>('[aria-selected="true"]');
    if (!nav || !tab) return;
    const [at, box] = [tab.getBoundingClientRect(), nav.getBoundingClientRect()];
    if (at.right > box.right) nav.scrollLeft += at.right - box.right + 16;
    else if (at.left < box.left) nav.scrollLeft -= box.left - at.left + 16;
  }, [active]);
  return (
    <nav ref={bar} className="tabs" role="tablist" aria-label="Search & Results">
      {TABS.filter((t) => isShown(t, theme)).map((t) => (
        <a key={t.id} role="tab" href={searchHref(ref, t.id)} aria-selected={t.id === active} aria-current={t.id === active ? "page" : undefined}>
          {t.label}<Badge tab={t} theme={theme} />
        </a>
      ))}
    </nav>
  );
}

/** Page 3 of a theme: the search, the run, the review of its results and their delivery, one tab each. `tab` is the one of the address; without one, or when it is not built yet, the page opens the one that stands for it. */
export function SearchResultsPage({ theme, tab, onSendUniverse }: { theme: ThemeState | null; tab: TabId | null; onSendUniverse: SendUniverse }) {
  if (theme?.status !== "approved") {
    return (
      <StepPage title={TITLE} theme={theme ?? undefined}>
        <Note action={<a className="button-link" href={machineHref(theme && refOf(theme))}>Go to Theme Machine</a>}>The theme is not approved yet. A run needs the schema, and that comes from the approved graph.</Note>
      </StepPage>
    );
  }
  const active = tab ? resolveTab(tab, theme) : waitingTab(theme);
  const Content = TABS.find((t) => t.id === active)!.Content!;
  return (
    <TabBarContext.Provider value={<TabBar theme={theme} active={active} />}>
      <Content key={refOf(theme).taxonomyId + refOf(theme).version + active} theme={theme} onSendUniverse={onSendUniverse} />
    </TabBarContext.Provider>
  );
}
