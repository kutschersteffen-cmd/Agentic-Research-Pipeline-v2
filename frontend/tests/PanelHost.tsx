import { useEffect, useState, type ReactNode } from "react";
import { AskPanelContext } from "../src/lib/useAskChat";
import { PanelSelectionContext, type PanelSelection } from "../src/lib/contextPanel";
import type { TurnContext } from "../src/types";

/** Stands in for the app shell's context panel: shows what a page publishes (head, every tab at once, the Ask tab's card). */
export function PanelHost({ children, about = () => undefined }: { children: ReactNode; about?: (context: TurnContext, text: string) => void }) {
  const [selection, setSelection] = useState<PanelSelection | null>(null);
  // The shell's `Escape` for a selection that opted in (`clearOnEscape`).
  useEffect(() => {
    const clear = selection?.clearOnEscape;
    if (!clear) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && clear();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [selection]);
  return (
    <AskPanelContext.Provider value={{ show: () => undefined, about }}>
      <PanelSelectionContext.Provider value={setSelection}>
        {children}
        {selection && (
          <aside className="ctx-panel" aria-label="Context">
            <header className="ctx-head">
              <h2>{selection.title}</h2>
              <p>{selection.detail}</p>
              {selection.actions}
              {selection.chart}
            </header>
            {Object.entries(selection.tabs).map(([tab, content]) => <div key={tab} role="tabpanel" aria-label={tab}>{content}</div>)}
            {selection.ask}
          </aside>
        )}
      </PanelSelectionContext.Provider>
    </AskPanelContext.Provider>
  );
}
