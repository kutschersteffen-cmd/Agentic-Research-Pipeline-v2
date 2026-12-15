import { cloneElement, useState, type ReactElement } from "react";
import { PanelSelectionContext, type PanelSelection } from "../src/lib/contextPanel";

/** Stands in for the app shell's context panel in a page test: it takes the page's selection and shows the content of its named tabs and
 * of its Source, Checks and Trace tabs in one `aside`, so a test finds what a click opened without the shell. */
export function WithPanel({ children }: { children: ReactElement }) {
  const [selection, setSelection] = useState<PanelSelection | null>(null);
  return (
    <PanelSelectionContext.Provider value={setSelection}>
      {cloneElement(children) /* a new element: the page renders again whenever the selection changes, as under the app shell */}
      <aside aria-label="Panel">
        {selection && <h2>{selection.title}</h2>}
        {selection?.detail && <p>{selection.detail}</p>}
        {selection?.panes?.map((p) => <section key={p.id} aria-label={p.label}>{p.content}</section>)}
        {selection && Object.entries(selection.tabs).map(([id, content]) => <section key={id} aria-label={id}>{content}</section>)}
      </aside>
    </PanelSelectionContext.Provider>
  );
}
