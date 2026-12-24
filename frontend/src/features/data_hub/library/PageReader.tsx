import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { API_BASE } from "../../../api/client";
import { PdfPageView } from "../../../components/PdfPageView";
import { documentText, type DocumentRow } from "./api";
import { Marked } from "./LibraryTables";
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
      {text.data && <div className="lib-text" tabIndex={0} role="region" aria-label={`Text of page ${page}`}><Marked text={text.data.text} mark={mark ?? ""} /></div>}
    </section>
  );
}
