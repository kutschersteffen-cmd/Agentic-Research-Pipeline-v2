import { useState, type MouseEvent, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { openFile } from "../api/client";
import { detailOf } from "../lib/board";
import { htmlQuery, originalBase, originalOf, placeQuery, type OriginalPlace, type OriginalRef } from "../lib/originals";
import { ZOOM } from "../lib/pageZoom";
import { useNarrow } from "../lib/useNarrow";
import { FileLink } from "./FileLink";
import { HtmlOriginal } from "./HtmlOriginal";
import { LoadError } from "./LoadError";
import { PdfPageView } from "./PdfPageView";
import { Modal } from "./ui/Modal";
import "../styles/originalPage.css";

export type Original = {
  title: string;
  /** Any address of the document: ARP's own or the publisher's. */
  src: string;
  quote?: string | null;
  /** The cited page, where one is known; the server looks for the quote first. */
  page?: number | null;
  /** Where the publisher has it, for a document ARP may not hold. */
  web?: string | null;
  /** The number inside the quote that the reader checks. */
  value?: string;
  /** For a pane much narrower than a page: opens zoomed to the marked line. */
  fitMark?: boolean;
};

const idOf = (src: string) => src.split("/").at(-2); // /api/data-hub/library/documents/<id>/file
const isWeb = (src: string) => originalOf(src)?.kind === "web";

/** The page of the original document a value was read from, with the quote marked: a PDF as its page image, a filing laid out as
 * pages. What ARP does not hold, or a file that has no pages, says so and offers the way that is left. */
export function OriginalPage(original: Original) {
  const of = originalOf(original.src);
  return of ? <Known of={of} {...original} /> : <div className="orig"><p className="muted">This source has no document to show.</p></div>;
}

function Known({ of, title, src, quote, page, web, value, fitMark }: Original & { of: OriginalRef }) {
  const place = useQuery(placeQuery(of, quote ?? undefined, page));
  const publisher = isWeb(src) ? src : web && isWeb(web) ? web : null;
  const outside = publisher && <a href={publisher} target="_blank" rel="noopener noreferrer">Open it at the publisher</a>;
  const open = outside || (of.kind !== "bond" && <FileLink url={src} name={title} open>Open full document</FileLink>);
  if (place.isPending) return <div className="orig"><p className="muted loading" role="status">Looking for the page…</p></div>;
  if (place.isError) {
    if (!(place.error as Error).message.startsWith("404:")) return <div className="orig"><LoadError what="The original page" error={place.error} onRetry={() => void place.refetch()} />{open && <p>{open}</p>}</div>;
    return <div className="orig"><p>ARP does not hold this document, so its page cannot be shown here.</p>{quote && <blockquote className="source-excerpt-page" data-box="paper">{quote}</blockquote>}{outside ? <p>{outside}</p> : of.kind === "library" && <p><a href={`#/library/document/${idOf(src)}`}>Open in the Data Library</a></p>}</div>;
  }
  return <Held key={`${of.ref} ${place.data.page} ${quote}`} of={of} place={place.data} quote={quote ?? undefined} open={open} value={value} fitMark={fitMark} />;
}

function Held({ of, place, quote, open, value, fitMark }: { of: OriginalRef; place: OriginalPlace; quote?: string; open: ReactNode; value?: string; fitMark?: boolean }) {
  const [page, setPage] = useState(place.page ?? 1);
  const narrow = useNarrow("(max-width: 759px)"); // a whole page is too small to read there
  const [zoom, setZoom] = useState<number>(narrow ? ZOOM.max : ZOOM.start);
  const missed = quote && !place.found && place.kind !== "other";
  return (
    <div className="orig">
      {missed && <p className="muted">The quote was not found word for word{place.kind === "pdf" ? `. This is ${place.page === 1 ? "the first" : "the cited"} page` : " in this document"}.</p>}
      {place.kind === "pdf" && <PdfPageView rawUrl={originalBase(of)} page={page} pages={place.pages ?? null} onPage={setPage} zoom={zoom} onZoom={setZoom} fitMark={fitMark} value={page === place.page ? value : undefined} mark={place.found && page === place.page ? quote : undefined} />}
      {place.kind === "html" && <Filing of={of} quote={quote} fitMark={fitMark} />}
      {place.kind === "other" && <p>This file has no pages to show. {quote && <>The passage reads: “{quote}”</>}</p>}
      {open && <p>{open}</p>}
    </div>
  );
}

function Filing({ of, quote, fitMark }: { of: OriginalRef; quote?: string; fitMark?: boolean }) {
  const html = useQuery(htmlQuery(of, quote));
  if (html.isPending) return <p className="muted loading" role="status">Loading the filing…</p>;
  if (html.isError) return <p className="error-text" role="alert">{detailOf(html.error)}</p>;
  return <HtmlOriginal html={html.data} fitMark={fitMark} />;
}

export const OriginalWindow = ({ onClose, ...original }: Original & { onClose: () => void }) => (
  <Modal title={original.title} onClose={onClose}><OriginalPage {...original} /></Modal>
);

/** A link to a source that opens its original page here. Ctrl or the middle button opens a tab: the browser does it for a web address,
 * `openFile` for a file of ARP, which the browser alone would ask for without the sign-in. */
export function OriginalLink({ children, className, ...original }: Original & { children: ReactNode; className?: string }) {
  const [shown, setShown] = useState(false);
  const href = original.web ?? original.src;
  const inTab = (e: MouseEvent) => {
    if (isWeb(href)) return;
    e.preventDefault();
    openFile(href, original.title).catch(() => setShown(true)); // the window says what is wrong
  };
  return (
    <>
      <a href={href} className={className} target="_blank" rel="noopener noreferrer" onAuxClick={(e) => { if (e.button === 1) inTab(e); }} onClick={(e) => {
        e.stopPropagation(); // the row around it has a click of its own
        if (e.ctrlKey || e.metaKey || e.shiftKey) return inTab(e);
        e.preventDefault();
        setShown(true);
      }}>{children}</a>
      {shown && <OriginalWindow {...original} onClose={() => setShown(false)} />}
    </>
  );
}
