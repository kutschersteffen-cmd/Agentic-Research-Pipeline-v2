import { useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import { FileFrame } from "../../components/FileLink";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../../lib/contextPanel";
import { documentUrl, type Citation } from "../../lib/transitionWorkbench";
import { GAP } from "../../lib/gap";

/** The Doc/PDF viewer lives in the context panel's Source tab (spec design-studio-linear decision 6): the cited document opened
 * on the cited page, the quoted passage shown highlighted above it, page stepping and a jump box. `open` publishes the selection
 * and opens the panel on Source; `Close source` and `Escape` clear it. `docs` are the other citations of the page, for the
 * document select. The page and document shown live here, so they survive a switch to the Ask tab and back. `base` is what the page shows
 * in the panel while no source is open: one hook publishes both, so closing the source brings it back. */
export function useSourceViewer(docs: Citation[] = [], base: PanelSelection | null = null) {
  const show = useContext(PanelShowContext);
  const [view, setView] = useState<{ doc: Citation; page: number } | null>(null);
  const docsRef = useRef(docs);
  docsRef.current = docs;
  const docsKey = docs.map((d) => d.doc_id).join("|"); // `docs` is a new array on every render; the selection must not be rebuilt (and published) on every render
  const open = useCallback((c: Citation) => { setView({ doc: c, page: c.page }); show("source"); }, [show]);
  const close = useCallback(() => setView(null), []);
  const goTo = useCallback((page: number) => setView((v) => (v ? { ...v, page } : v)), []);
  const pick = useCallback((doc: Citation) => setView({ doc, page: doc.page }), []);
  const selection = useMemo<PanelSelection | null>(() => view ? {
    title: view.doc.title,
    detail: `Page ${view.page}`,
    clearOnEscape: close,
    tabs: { source: <SourceTab doc={view.doc} page={view.page} docs={docsRef.current} goTo={goTo} pick={pick} close={close} /> },
  } : base,
  // eslint-disable-next-line react-hooks/exhaustive-deps -- docsKey stands for the docs list, which is a new array every render
  [view, docsKey, goTo, pick, close, base]);
  useContextSelection(selection);
  return open;
}

function SourceTab({ doc, page, docs, goTo, pick, close }: {
  doc: Citation; page: number; docs: Citation[]; goTo: (page: number) => void; pick: (doc: Citation) => void; close: () => void;
}): ReactNode {
  const [jump, setJump] = useState("");
  const shown: Citation = { ...doc, page, quote: page === doc.page ? doc.quote : "" };
  return (
    <div className="ti-source">
      {docs.length > 1 && (
        <select aria-label="Document" value={doc.doc_id} onChange={(e) => { const d = docs.find((x) => x.doc_id === e.target.value); if (d) pick(d); }}>
          {docs.map((d) => <option key={d.doc_id} value={d.doc_id}>{d.title}</option>)}
        </select>
      )}
      <div className="toolbar ti-viewer-nav">
        <button type="button" className="secondary" onClick={() => goTo(Math.max(1, page - 1))} disabled={page <= 1}>Prev</button>
        <span className="mono" data-testid="viewer-page">Page {page}</span>
        <button type="button" className="secondary" onClick={() => goTo(page + 1)}>Next</button>
        <form onSubmit={(e) => { e.preventDefault(); const n = Number(jump); if (Number.isInteger(n) && n >= 1) goTo(n); setJump(""); }}>
          <input aria-label="Go to page" inputMode="numeric" placeholder="Page" value={jump} onChange={(e) => setJump(e.target.value)} className="ti-jump" />
        </form>
      </div>
      {shown.quote && (
        <figure className="source-excerpt">
          <figcaption className="source-excerpt-meta">Cited passage{GAP}p. {doc.page}</figcaption>
          <blockquote className="source-excerpt-page cite-highlight" data-box="paper"><mark>{shown.quote}</mark></blockquote>
        </figure>
      )}
      <FileFrame key={`${doc.doc_id}:${page}`} className="ti-viewer-frame" url={documentUrl(shown)} title={`${doc.title}, page ${page}`} />
      <button type="button" className="secondary" onClick={close}>Close source</button>
    </div>
  );
}
