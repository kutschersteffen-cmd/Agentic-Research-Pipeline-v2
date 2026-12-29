import { useRef, useState } from "react";
import "../styles/originalPage.css";

const PAGE_WIDTH = 816; // a US letter page at 96 dpi, the width SEC filings are laid out for
const MARGIN = 24;

/** An HTML original (an SEC filing) laid out as pages and opened at its marked quote. `html` comes cleaned from the server. */
export function HtmlOriginal({ html, onEnlarge }: { html: string; onEnlarge?: () => void }) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [page, setPage] = useState<{ at: number; of: number } | null>(null);
  const [picturesMissing, setPicturesMissing] = useState(false);
  const loaded = () => {
    const doc = frame.current?.contentDocument;
    if (!doc) return;
    setPicturesMissing(markMissingPictures(doc));
    fit(doc);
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
    picture.style.cssText = "display:inline-block;box-sizing:border-box;width:.8em;height:.8em;overflow:hidden;border:1px solid #888;background:#ddd;color:transparent;vertical-align:middle";
  }
  return missing.length > 0;
}

/** Lay the filing out as a page and scale it to the frame, so that its tables keep their shape in a narrow column. */
function fit(doc: Document): void {
  const style = doc.createElement("style");
  style.textContent = `html{background:#fff;color:#000}body{box-sizing:content-box;width:${PAGE_WIDTH}px;margin:0 auto!important;padding:${MARGIN}px!important}mark{background:rgb(42 111 191 / .3);color:inherit}`;
  doc.head.append(style);
  const root = doc.documentElement;
  const zoom = Math.min(1.25, root.clientWidth / Math.max(PAGE_WIDTH + 2 * MARGIN, root.scrollWidth));
  root.style.setProperty("zoom", String(zoom));
  // Tables that keep their size in pixels can still stick out once the page is small.
  if (root.scrollWidth > root.clientWidth) root.style.setProperty("zoom", String((zoom * root.clientWidth) / root.scrollWidth));
}

/** Scroll only the filing; `scrollIntoView` would move the page around it as well. */
function scrollFrame(doc: Document, id: string, fromTop: number): void {
  const element = doc.getElementById(id);
  const view = doc.defaultView;
  if (element && view) view.scrollTo(0, view.scrollY + element.getBoundingClientRect().top - view.innerHeight * fromTop);
}

const toQuote = (doc: Document): void => scrollFrame(doc, "quote", 0.3);

/** The page a third down the frame is on, and how many there are. */
function pageOf(doc: Document): { at: number; of: number } {
  const pages = [...doc.querySelectorAll<HTMLElement>('a[id^="page-"]')];
  const line = (doc.defaultView?.innerHeight ?? 0) / 3;
  const at = pages.filter((p) => p.getBoundingClientRect().top <= line).length;
  return { at: Math.max(1, at), of: pages.length };
}
