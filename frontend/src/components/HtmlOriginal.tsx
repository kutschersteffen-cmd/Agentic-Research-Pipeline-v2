import { useRef, useState } from "react";
import "../styles/originalPage.css";
import paper from "../styles/filingFrame.css?raw";

const PAGE_WIDTH = 816; // a US letter page at 96 dpi, the width SEC filings are laid out for
const MARGIN = 24;
const PAGE_TO_READ = 560; // px: as in PdfPageView, a page drawn narrower than this is too small to read

/** An HTML original (an SEC filing) laid out as pages and opened at its marked quote. `html` comes cleaned from the server.
 * `fitMark`: for a pane much narrower than a page, which then shows a readable part of it and scrolls sideways. */
export function HtmlOriginal({ html, onEnlarge, fitMark = false }: { html: string; onEnlarge?: () => void; fitMark?: boolean }) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [page, setPage] = useState<{ at: number; of: number } | null>(null);
  const [picturesMissing, setPicturesMissing] = useState(false);
  const loaded = () => {
    const doc = frame.current?.contentDocument;
    if (!doc) return;
    setPicturesMissing(markMissingPictures(doc));
    fit(doc, fitMark ? PAGE_TO_READ / (PAGE_WIDTH + 2 * MARGIN) : 0);
    toQuote(doc);
    const update = () => setPage(pageOf(doc));
    doc.addEventListener("scroll", update, { passive: true });
    update();
  };
  const go = (step: number) => { const doc = frame.current?.contentDocument; if (doc && page) scrollFrame(doc, `page-${page.at + step}`, 0); };
  return (
    <>
      <div className="pd-pages">
        <button type="button" className="secondary" aria-label="Previous page" disabled={!page || page.at <= 1} onClick={() => go(-1)}>‹</button>
        <span>{page ? `Page ${page.at} of ${page.of}` : "Page"}</span>
        <button type="button" className="secondary" aria-label="Next page" disabled={!page || page.at >= page.of} onClick={() => go(1)}>›</button>
        <button type="button" className="secondary pd-end" onClick={() => { const doc = frame.current?.contentDocument; if (doc) toQuote(doc); }}>To the passage</button>
        {onEnlarge && <button type="button" className="secondary" onClick={onEnlarge}>Enlarge</button>}
      </div>
      {/* Same origin so that this page can scroll it to the quote; without `allow-scripts` nothing in the filing can run. */}
      <iframe ref={frame} className="pd-paper" title="Original filing" sandbox="allow-same-origin" srcDoc={html} onLoad={loaded} />
      {picturesMissing && <p className="pd-note">Pictures are not stored. A grey box marks a missing one, for example a tick or a cross in a table.</p>}
    </>
  );
}

/** The pictures of a filing are not stored. Their alternative text ("[MISSING IMAGE: …]") would make a table of icons
 *  several times wider than the page, and an empty cell would read as "no", so a small box stands for each. */
function markMissingPictures(doc: Document): boolean {
  const missing = doc.querySelectorAll<HTMLImageElement>("img:not([src])");
  for (const picture of missing) {
    picture.title = picture.alt;
    picture.removeAttribute("style"); // its own size would win over the box
  }
  return missing.length > 0;
}

/** Lay the filing out as a page and scale it to the frame, so that its tables keep their shape in a narrow column,
 * but never below `least`. */
function fit(doc: Document, least: number): void {
  const style = doc.createElement("style");
  style.textContent = `${paper}body{width:${PAGE_WIDTH}px;padding:${MARGIN}px!important}`;
  doc.head.append(style);
  const root = doc.documentElement;
  const zoom = Math.max(least, Math.min(1.25, root.clientWidth / Math.max(PAGE_WIDTH + 2 * MARGIN, root.scrollWidth)));
  root.style.setProperty("zoom", String(zoom));
  // Tables that keep their size in pixels can still stick out once the page is small.
  if (root.scrollWidth > root.clientWidth) root.style.setProperty("zoom", String(Math.max(least, (zoom * root.clientWidth) / root.scrollWidth)));
}

/** Scroll only the filing; `scrollIntoView` would move the page around it as well. */
function scrollFrame(doc: Document, id: string, fromTop: number): void {
  const element = doc.getElementById(id);
  const view = doc.defaultView;
  if (!element || !view) return;
  const at = element.getBoundingClientRect();
  const left = at.right > view.innerWidth ? view.scrollX + at.left - 8 : view.scrollX; // words are read from the first one on
  view.scrollTo(left, view.scrollY + at.top - view.innerHeight * fromTop);
}

const toQuote = (doc: Document): void => scrollFrame(doc, "quote", 0.3);

/** The page a third down the frame is on, and how many there are. */
function pageOf(doc: Document): { at: number; of: number } {
  const pages = [...doc.querySelectorAll<HTMLElement>('a[id^="page-"]')];
  const line = (doc.defaultView?.innerHeight ?? 0) / 3;
  const at = pages.filter((p) => p.getBoundingClientRect().top <= line).length;
  return { at: Math.max(1, at), of: pages.length };
}
