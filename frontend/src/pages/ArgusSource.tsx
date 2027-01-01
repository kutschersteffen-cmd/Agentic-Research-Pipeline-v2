import { OriginalPage } from "../components/OriginalPage";
import { fieldTitle } from "../lib/fieldNames";
import { useEffect, useState } from "react";
import { api } from "../api/client";
import { PdfPageView } from "../components/PdfPageView";
import { reviewHref } from "../lib/argusFlow";
import { ZOOM } from "../lib/pageZoom";
import type { ArgusFlow as Flow, ItemContext, ItemPassages, ItemSource } from "../types";
import { apiMessage } from "../lib/apiError";
import { GAP } from "../lib/gap";

/** The passage as the list shows it: "p. 102 · score 0.91 · used". */
export const passageLabel = (p: { page: number; score: number | null; used: boolean }) =>
  [`p. ${p.page}`, p.score != null && `score ${p.score.toFixed(2)}`, p.used && "used"].filter(Boolean).join(GAP);

/** Page text with every match of `q` marked; `current` is the match (counted within this page) to stress. */
function Marked({ text, q, current }: { text: string; q: string; current: number | null }) {
  const needle = q.trim().toLowerCase();
  if (!needle) return <>{text}</>;
  const parts: React.ReactNode[] = [];
  const low = text.toLowerCase();
  let at = 0;
  let n = 0;
  for (let i = low.indexOf(needle); i >= 0; i = low.indexOf(needle, at)) {
    parts.push(text.slice(at, i));
    parts.push(<mark key={i} className={n === current ? "source-mark-current" : undefined} data-current={n === current ? "true" : undefined}>{text.slice(i, i + needle.length)}</mark>);
    at = i + needle.length;
    n += 1;
  }
  parts.push(text.slice(at));
  return <>{parts}</>;
}

/** #/argus/<flow>/5/<item>/source/<run>: the value's document on a page of its own, with the pages the run found passages on.
 * `run` is the run the value was found in (a company kept from an earlier run has its values there); an address without it is the flow's run. */
export function ArgusSource({ flow, itemKey, run }: { flow: Flow; itemKey: string; run?: string }) {
  const runId = run ?? flow.run_id!;
  const [ctx, setCtx] = useState<ItemContext | null>(null);
  const [found, setFound] = useState<ItemPassages | null>(null);
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [text, setText] = useState<ItemSource | null>(null);
  const [zoom, setZoom] = useState(ZOOM.start);
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<{ page: number; offset: number }[]>([]);
  const [at, setAt] = useState(0);
  const [view, setView] = useState<"page" | "text">("page");
  const docId = found?.doc_id;
  const isPdf = !!found?.source_filename?.toLowerCase().endsWith(".pdf");
  const isFiling = /\.html?$/i.test(found?.source_filename ?? "");
  const searching = query.trim() !== "";
  // A Word or Excel file has no page to show, and a search in a filing steps through its text.
  const showPage = (isPdf || (isFiling && !searching)) && view === "page";

  useEffect(() => {
    let live = true;
    api.getItemContext(runId, itemKey).then((c) => live && setCtx(c), (e: Error) => live && setError(apiMessage(e)));
    api.getItemPassages(runId, itemKey).then((p) => {
      if (!live) return;
      setFound(p);
      setPage(p.used_page ?? p.passages[0]?.page ?? 1);
    }, (e: Error) => live && setError(apiMessage(e)));
    return () => {
      live = false;
    };
  }, [runId, itemKey]);

  useEffect(() => {
    if (!docId || showPage) return;
    let live = true;
    api.getItemSource(runId, itemKey, docId, page).then((t) => live && setText(t), (e: Error) => live && setError(apiMessage(e)));
    return () => {
      live = false;
    };
  }, [runId, itemKey, docId, page, showPage]);

  useEffect(() => {
    if (!docId || !query.trim()) {
      setMatches([]);
      return;
    }
    let live = true;
    const t = setTimeout(() => {
      api.searchItemDocument(runId, itemKey, docId, query).then((r) => {
        if (!live) return;
        setMatches(r.matches);
        setAt(0);
        if (r.matches[0]) setPage(r.matches[0].page);
      }, () => live && setMatches([]));
    }, 200);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [runId, itemKey, docId, query]);

  const back = <a className="argus-detail-back" href={reviewHref(runId, itemKey)}>← Value</a>;
  if (error || !found || !ctx) return <section className="argus-source-page-view" aria-label="Source"><p>{back}</p><p className={error ? "error-text" : "muted loading"} role={error ? "alert" : "status"}>{error || "Loading…"}</p></section>;
  const company = flow.companies.find((c) => c.company_id === ctx.item.payload.company_id)?.name ?? "";
  const period = ctx.value?.period_end;

  const move = (to: number) => {
    setAt(to);
    if (matches[to]) setPage(matches[to].page);
  };
  const onPage = (matches.slice(0, at).filter((m) => m.page === page).length);
  const pages = found.pages ?? text?.pages ?? null;

  return (
    <section className="argus-source-page-view" aria-label="Source">
      <div className="argus-detail-bar">
        {back}
        <span className="argus-detail-sep" aria-hidden="true">|</span>
        <span className="argus-detail-crumb">{company} / <strong>{ctx.value ? fieldTitle(ctx.value.field_name) : itemKey}</strong>{period ? `${GAP}${period}` : ""} / {found.title ?? found.source_filename}</span>
      </div>
      <div className="argus-source-grid">
        <aside className="argus-source-list" aria-label="Passages found">
          <h2 className="argus-ask-head">Passages found <span className="muted">{found.passages.length}</span></h2>
          <ul>
            {found.passages.map((p) => (
              <li key={p.page}>
                <button type="button" className="secondary" aria-pressed={p.page === page} onClick={() => setPage(p.page)}>{passageLabel(p)}</button>
              </li>
            ))}
          </ul>
        </aside>
        <div className="argus-source-viewer">
          <div className="toolbar source-pagebar">
            {!showPage && (
              <>
                <button type="button" className="secondary" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}>‹</button>
                <span className="source-pagebar-page">p. {page}{pages ? ` / ${pages}` : ""}</span>
                <button type="button" className="secondary" aria-label="Next page" disabled={pages != null && page >= pages} onClick={() => setPage(page + 1)}>›</button>
                <span className="argus-source-zoom">
                  <button type="button" className="secondary" aria-label="Zoom out" disabled={zoom <= ZOOM.min} onClick={() => setZoom(Math.max(ZOOM.min, zoom - ZOOM.step))}>−</button>
                  <span aria-live="polite">{zoom} %</span>
                  <button type="button" className="secondary" aria-label="Zoom in" disabled={zoom >= ZOOM.max} onClick={() => setZoom(Math.min(ZOOM.max, zoom + ZOOM.step))}>+</button>
                </span>
              </>
            )}
            {(isPdf || (isFiling && !searching)) && <button type="button" className="secondary argus-source-toggle" onClick={() => setView(showPage ? "text" : "page")}>{showPage ? "Show text" : "Show page"}</button>}
            <label className="argus-filter">
              <input type="search" aria-label="Search the document" placeholder="Search the document…" value={query} onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && matches.length > 0 && (e.preventDefault(), move((at + 1) % matches.length))} />
            </label>
            {searching && <span className="muted" aria-live="polite">{matches.length > 0 ? `${at + 1} of ${matches.length}` : "no match"}</span>}
          </div>
          {showPage && isFiling ? (
            <OriginalPage title={found.title ?? found.source_filename ?? ""} src={api.documentRawUrl(found.company_id ?? "", found.doc_type ?? "", found.source_filename ?? "")}
              quote={(found.passages.find((p) => p.page === page) ?? found.passages[0])?.quote} />
          ) : showPage ? (
            <PdfPageView
              rawUrl={api.documentRawUrl(found.company_id ?? "", found.doc_type ?? "", found.source_filename ?? "")}
              page={page} pages={pages} onPage={setPage} zoom={zoom} onZoom={setZoom}
              mark={query.trim() || found.passages.find((p) => p.page === page)?.quote} // a page with no passage has nothing to box
              thumbs={found.passages.map((p) => p.page)}
            />
          ) : (
            <pre className="argus-source-page" style={{ fontSize: `${zoom / 100}em` }} aria-label={`Page ${page}`}>
              {text && text.page === page ? <Marked text={text.page_text} q={query} current={matches[at]?.page === page ? onPage : null} /> : <span className="loading">Loading…</span>}
            </pre>
          )}
        </div>
      </div>
    </section>
  );
}
