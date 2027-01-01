import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { api } from "../api/client";
import type { PageBox } from "../types";
import { overlaps, sameLine } from "../lib/pageBoxes";
import { ZOOM } from "../lib/pageZoom";
import { FileImg } from "./FileLink";
import "../styles/pdfPageView.css";

const MAX_THUMBS = 20;
const BOX_DELAY_MS = 300;
const PAGE_TO_READ = 560; // px: on a page drawn narrower than this, the print is too small to read
const FIT_MAX = 200; // a short quote keeps what stands around it in view

/** The page numbers of the thumbnail strip: ascending, no duplicates, at most 20. */
const stripPages = (thumbs: number[]) => [...new Set(thumbs)].sort((a, b) => a - b).slice(0, MAX_THUMBS);

/** The boxes around `mark` on the page, asked 300 ms after `mark` or `page` last changed; null until answered. */
function useBoxes(rawUrl: string, page: number, mark: string | undefined): PageBox[] | null {
  const [boxes, setBoxes] = useState<PageBox[] | null>(null);
  useEffect(() => {
    setBoxes(null);
    if (!mark?.trim()) return;
    let live = true; // an answer for an older mark or page is dropped
    const timer = setTimeout(() => {
      api.documentPageBoxes(rawUrl, page, mark).then((r) => live && setBoxes(r.boxes), () => live && setBoxes([]));
    }, BOX_DELAY_MS);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [rawUrl, page, mark]);
  return boxes;
}

const placed = (b: PageBox) => ({ left: `${b.l * 100}%`, top: `${b.t * 100}%`, width: `${(b.r - b.l) * 100}%`, height: `${(b.b - b.t) * 100}%` });

/** A PDF page as an image with the marked text boxed on it, page arrows, zoom and a strip of thumbnails
 * (spec walkthrough-pages, item 12). The page and the zoom belong to the caller. */
export function PdfPageView({ rawUrl, page, pages, onPage, zoom, onZoom, mark, value, fitMark = false, onNoPage, thumbs = [], others = [] }: {
  rawUrl: string;
  page: number;
  /** The page count, null while unknown. */
  pages: number | null;
  onPage: (page: number) => void;
  zoom: number;
  onZoom: (zoom: number) => void;
  mark?: string;
  /** The number inside `mark` that the reader checks: it gets a stronger box than its line. */
  value?: string;
  /** Opens at the zoom where the marked line, with room for its row's name, fills the width: for a window much narrower than a page. */
  fitMark?: boolean;
  /** The page image could not be loaded. */
  onNoPage?: () => void;
  thumbs?: number[];
  /** Other places on the page, outlined; a click picks one. The caller offers the same choice as a list, so they are no tab stops. */
  others?: { id: string; name: string; boxes: PageBox[]; onPick: () => void }[];
}) {
  const boxes = useBoxes(rawUrl, page, mark);
  // The number can stand on the page more than once: only the one in the marked line counts.
  const valueBoxes = (useBoxes(rawUrl, page, value) ?? []).filter((v) => boxes?.some((b) => sameLine(b, v)));
  const own = valueBoxes.length > 0 ? valueBoxes : (boxes ?? []);
  const [loaded, setLoaded] = useState(false);
  useEffect(() => setLoaded(false), [rawUrl, page]);
  // The line of the number, else the whole quote from its first line on, comes into the middle of the page window, which scrolls inside itself.
  const pane = useRef<HTMLDivElement>(null);
  const line = loaded && boxes ? (valueBoxes[0] ? boxes.filter((b) => sameLine(b, valueBoxes[0])) : boxes) : [];
  const [top, left, right] = [line[0]?.t, Math.min(...line.map((b) => b.l)), Math.max(...line.map((b) => b.r))];
  const hasValue = valueBoxes.length > 0;
  useEffect(() => {
    const el = pane.current;
    if (!el || top === undefined) return;
    el.scrollTop = Math.max(0, top * el.scrollHeight - el.clientHeight / 2);
    // The row's name stands left of its numbers; a quote wider than the window starts at its first word.
    const wide = !hasValue && (right - left) * el.scrollWidth > el.clientWidth;
    el.scrollLeft = Math.max(0, wide ? left * el.scrollWidth - 8 : right * el.scrollWidth - el.clientWidth * 0.95);
  }, [top, left, right, zoom, hasValue]);
  const zoomTo = useRef(onZoom);
  zoomTo.current = onZoom;
  useEffect(() => {
    if (!fitMark || top === undefined) return;
    // A number stays in view with the name of its row; words are read from the first one on.
    const least = hasValue ? 100 : Math.max(100, Math.ceil((10 * PAGE_TO_READ) / (pane.current?.clientWidth || PAGE_TO_READ)) * 10);
    zoomTo.current(Math.min(FIT_MAX, Math.max(least, Math.round(6 / (right - left)) * 10)));
  }, [fitMark, top, left, right, hasValue]);
  const last = pages ?? Infinity;
  // Arrows turn the page while focus is on the viewer or in it, but not while someone types in a field.
  const onKey = (e: KeyboardEvent<HTMLElement>) => {
    if ((e.target as HTMLElement).tagName === "INPUT" || (e.key !== "ArrowLeft" && e.key !== "ArrowRight")) return;
    const to = page + (e.key === "ArrowRight" ? 1 : -1);
    if (to >= 1 && to <= last) onPage(to);
  };
  return (
    <section className="pdf-view" tabIndex={0} aria-label="Page viewer" onKeyDown={onKey}>
      <div className="toolbar source-pagebar">
        <button type="button" className="secondary" aria-label="Previous page" disabled={page <= 1} onClick={() => onPage(page - 1)}>‹</button>
        <span className="source-pagebar-page">p. {page}{pages != null ? ` / ${pages}` : ""}</span>
        <button type="button" className="secondary" aria-label="Next page" disabled={page >= last} onClick={() => onPage(page + 1)}>›</button>
        <span className="argus-source-zoom">
          <button type="button" className="secondary" aria-label="Zoom out" disabled={zoom <= ZOOM.min} onClick={() => onZoom(Math.min(ZOOM.max, Math.max(ZOOM.min, zoom - ZOOM.step)))}>−</button>
          <span aria-live="polite">{zoom} %</span>
          <button type="button" className="secondary" aria-label="Zoom in" disabled={zoom >= ZOOM.max} onClick={() => onZoom(Math.min(ZOOM.max, zoom + ZOOM.step))}>+</button>
        </span>
      </div>
      {boxes?.length === 0 && <p className="muted">The text could not be located on this page image.</p>}
      <div ref={pane} className="source-page pdf-view-page">
        <div className="source-page-sheet" style={{ width: `${zoom}%` }}>
          <FileImg url={api.documentPageUrl(rawUrl, page)} alt={`Page ${page}`} className="source-page-img" onLoad={() => setLoaded(true)} onError={onNoPage} />
          {loaded && others.flatMap((o) => o.boxes.filter((b) => !own.some((mine) => overlaps(mine, b))).map((b, i) => (
            <button key={`${o.id} ${i}`} type="button" tabIndex={-1} aria-label={o.name} title={o.name} className="source-page-other" onClick={o.onPick} style={placed(b)} />
          )))}
          {loaded && [...(boxes ?? []), ...valueBoxes].map((b, i) => (
            <div key={i} aria-hidden="true" className={`source-page-box${valueBoxes.length === 0 ? "" : valueBoxes.includes(b) ? " is-value" : " is-line"}`}
              style={placed(b)} />
          ))}
        </div>
      </div>
      {thumbs.length > 0 && (
        <div className="pdf-view-strip">
          {stripPages(thumbs).map((n) => (
            <button key={n} type="button" className="secondary" aria-label={`Page ${n}`} aria-current={n === page ? "page" : undefined} onClick={() => onPage(n)}>
              <FileImg url={api.documentPageUrl(rawUrl, n, "thumb")} alt={`Page ${n}`} lazy />
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
