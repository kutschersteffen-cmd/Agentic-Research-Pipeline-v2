import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { API_BASE } from "../../../api/client";
import { PdfPageView } from "../../../components/PdfPageView";
import { documentText, type DocumentRow } from "./api";
import { Fold } from "../../../components/workbench/Fold";
import { Marked } from "./LibraryTables";
import { markedParts } from "./format";
import { Icon } from "../../../components/Icon";

/** One page of a document with `mark` marked: the page itself for a stored PDF, else the text ARP read. */
export function PageReader({ doc, page, mark, onPage }: {
  doc: Pick<DocumentRow, "doc_id" | "format"> & { pages: number | null; file_url: string | null };
  page: number;
  mark?: string;
  onPage: (page: number) => void;
}) {
  const [zoom, setZoom] = useState(100);
  if (doc.file_url && doc.format === "PDF") {
    return <PdfPageView rawUrl={API_BASE + doc.file_url} page={page} pages={doc.pages} onPage={onPage} zoom={zoom} onZoom={setZoom} mark={mark} />;
  }
  if (!doc.pages) return <p className="muted">ARP has not read this document, so there is no text to show.</p>;
  return <TextPage docId={doc.doc_id} page={page} pages={doc.pages} mark={mark} onPage={onPage} />;
}

function TextPage({ docId, page, pages, mark, onPage }: { docId: string; page: number; pages: number; mark?: string; onPage: (page: number) => void }) {
  const text = useQuery({ queryKey: ["library-text", docId, page], queryFn: () => documentText(docId, page), staleTime: Infinity });
  return (
    <section className="pdf-view" aria-label="Page viewer">
      <div className="toolbar source-pagebar">
        <button type="button" className="secondary" aria-label="Previous page" disabled={page <= 1} onClick={() => onPage(page - 1)}>‹</button>
        <span className="source-pagebar-page">p. {page} / {pages}</span>
        <button type="button" className="secondary" aria-label="Next page" disabled={page >= pages} onClick={() => onPage(page + 1)}>›</button>
      </div>
      {text.isPending && <p className="muted loading" role="status">Loading…</p>}
      {text.isError && <p className="error-text" role="alert">This page could not be read. <button type="button" className="secondary" onClick={() => void text.refetch()}><Icon name="Refresh" />Try again</button></p>}
      {text.data && <ReadText text={text.data.text} page={page} mark={mark ?? ""} />}
    </section>
  );
}

/** The machine-readable head of a filing stands before these words on its first page. */
const FILING_START = /UNITED STATES SECURITIES AND EXCHANGE COMMISSION/i;

/** The text of a page. On page 1 what stands before `UNITED STATES SECURITIES AND EXCHANGE COMMISSION` is the closed fold `File header`; without
 * these words all text shows. The passage `mark` stands in view, and the fold opens when it is inside it. */
function ReadText({ text, page, mark }: { text: string; page: number; mark: string }) {
  const cut = page === 1 ? text.search(FILING_START) : -1;
  const head = cut > 0 ? text.slice(0, cut).trim() : "";
  const body = cut > 0 ? text.slice(cut) : text;
  const markedInHead = head !== "" && markedParts(head, mark).some((p) => p.marked) && !markedParts(body, mark).some((p) => p.marked);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { box.current?.querySelector("mark")?.scrollIntoView?.({ block: "center" }); }, [text, mark]);
  const missing = mark !== "" && !markedParts(text, mark).some((p) => p.marked);
  return (
    <>
      {missing && <p className="muted" role="status">The passage was not found word for word on this page.</p>}
      {head && <Fold key={`${page}:${markedInHead}`} title="File header" summary="Machine-readable head of the filing" open={markedInHead}><pre className="lib-head">{head}</pre></Fold>}
      <div className="lib-text" ref={box} tabIndex={0} role="region" aria-label={`Text of page ${page}`}><Marked text={body} mark={mark} /></div>
    </>
  );
}
