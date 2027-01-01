import { useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import { EvidencePane } from "../../components/EvidencePane";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../../lib/contextPanel";
import { documentUrl, type Citation } from "../../lib/transitionWorkbench";

/** The cited document in the context panel's Source tab (spec design-studio-linear decision 6): its original page with the quote
 * marked. `open` publishes the selection and opens the panel on Source; `Close source` and `Escape` clear it. `docs` are the other
 * citations of the page, for the document select. `base` is what the page shows in the panel while no source is open: one hook
 * publishes both, so closing the source brings it back. */
export function useSourceViewer(docs: Citation[] = [], base: PanelSelection | null = null) {
  const show = useContext(PanelShowContext);
  const [view, setView] = useState<Citation | null>(null);
  const docsRef = useRef(docs);
  docsRef.current = docs;
  const docsKey = docs.map((d) => d.doc_id).join("|"); // `docs` is a new array on every render; the selection must not be rebuilt (and published) on every render
  const open = useCallback((c: Citation) => { setView(c); show("source"); }, [show]);
  const close = useCallback(() => setView(null), []);
  const selection = useMemo<PanelSelection | null>(() => view ? {
    title: view.title,
    detail: `Page ${view.page}`,
    clearOnEscape: close,
    tabs: { source: <SourceTab doc={view} docs={docsRef.current} open={setView} close={close} /> },
  } : base,
  // eslint-disable-next-line react-hooks/exhaustive-deps -- docsKey stands for the docs list, which is a new array every render
  [view, docsKey, close, base]);
  useContextSelection(selection);
  return open;
}

function SourceTab({ doc, docs, open, close }: { doc: Citation; docs: Citation[]; open: (doc: Citation) => void; close: () => void }): ReactNode {
  return (
    <div className="ti-source">
      {docs.length > 1 && (
        <select aria-label="Document" value={doc.doc_id} onChange={(e) => { const d = docs.find((x) => x.doc_id === e.target.value); if (d) open(d); }}>
          {docs.map((d) => <option key={d.doc_id} value={d.doc_id}>{d.title}</option>)}
        </select>
      )}
      <EvidencePane key={`${doc.doc_id} ${doc.page} ${doc.quote}`} sources={[{ title: doc.title, src: documentUrl(doc), page: doc.page, quote: doc.quote }]} />
      <button type="button" className="secondary" onClick={close}>Close source</button>
    </div>
  );
}
