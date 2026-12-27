import { useContext, useMemo, useState } from "react";
import { PageBar } from "../../../components/PageBar";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { API_BASE, saveBlob } from "../../../api/client";
import { FileLink } from "../../../components/FileLink";
import { Question } from "../../../components/ui/Modal";
import { toCsv } from "../../../lib/board";
import type { S } from "../../../types";
import { harmless } from "../portfolios/exportFile";
import { findInDocument, libraryDocument, libraryValue, setHidden } from "./api";
import { CutText } from "./CutText";
import { counted, LIBRARY } from "./format";
import { Marked } from "./LibraryTables";
import { DetailsButton, DocumentPane } from "./panes";
import { PageReader } from "./PageReader";
import "./library.css";
import { Icon } from "../../../components/Icon";
import { apiMessage } from "../../../lib/apiError";
import { PANEL_DOCKED, PanelHideContext, useContextSelection } from "../../../lib/contextPanel";

type Doc = S["LibraryDocumentPage"];

function exportValues(doc: Doc) {
  const rows = doc.value_rows.map((v) => [v.company, v.field, v.value !== null && typeof v.value === "object" ? JSON.stringify(v.value) : typeof v.value === "boolean" ? String(v.value) : (v.value as string | number | null), v.unit ?? null, v.year ?? null, v.page ?? null, v.status]);
  const csv = toCsv(["Company", "Field", "Value", "Unit", "Year", "Page", "Status"], rows.map((row) => row.map(harmless)));
  saveBlob(new Blob([csv], { type: "text/csv;charset=utf-8" }), `${doc.title.replace(/\.[^.]+$/, "")} values.csv`);
}

/** `#/library/document/<id>?page=N` (spec data-hub, decision 34): the page with the passage marked, and beside it what the document holds. */
export function DocumentPage({ docId }: { docId: string }) {
  const [params, setParams] = useSearchParams();
  const read = useQuery({ queryKey: ["library-document", docId], queryFn: () => libraryDocument(docId) });
  const doc = read.data;
  const page = Math.max(1, Number(params.get("page")) || 1);
  const mark = params.get("mark") ?? undefined;
  const goTo = (to: number, text?: string) => setParams({ page: String(to), ...(text && { mark: text }) }, { replace: true });
  const hidePanel = useContext(PanelHideContext);
  const jump = async (factId: number, at: number | null) => {
    if (!window.matchMedia(PANEL_DOCKED).matches) hidePanel(); // the panel lies over the page and would cover the passage
    const quote = await libraryValue(factId).then((v) => v.quote ?? undefined, () => undefined); // without its quote the page alone opens
    goTo(at ?? page, quote);
  };
  const selection = useMemo(() => doc ? { title: doc.title, panes: [{ id: "document", label: "Document", content: <DocumentPane doc={doc} onJump={(id, at) => void jump(id, at)} /> }], tabs: {} } : null, [doc]); // eslint-disable-line react-hooks/exhaustive-deps
  useContextSelection(selection);

  return (
    <div className="page wb-page lib-page">
      <header><PageBar title={doc?.title ?? "Document"} above={[LIBRARY]} /></header>
      <div className="page-sub">
        <p className="page-what">{doc && <DetailsButton />}</p>
        {doc && <Actions doc={doc} />}
      </div>
      {read.isPending && <p className="muted loading" role="status">Loading…</p>}
      {read.isError && (
        <p className="error-text" role="alert">This document could not be opened. The library itself still works. <button type="button" className="secondary" onClick={() => void read.refetch()}><Icon name="Refresh" />Try again</button></p>
      )}
      {doc?.hidden && <p className="muted">This document is hidden from search. It stays readable behind its values.</p>}
      {doc && doc.read && <FindInDocument docId={docId} onPick={goTo} />}
      {doc && <PageReader doc={doc} page={page} mark={mark} onPage={(to) => goTo(to)} />}
      {doc?.read && <CutText title={doc.title} fileUrl={doc.file_url} pdf={doc.format === "PDF"} />}
    </div>
  );
}

function Actions({ doc }: { doc: Doc }) {
  const client = useQueryClient();
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");
  const change = async (hidden: boolean) => {
    setAsking(false);
    setError("");
    try {
      await setHidden(doc.doc_id, hidden);
      await Promise.all([client.invalidateQueries({ queryKey: ["library-document", doc.doc_id] }), client.invalidateQueries({ queryKey: ["library"] })]);
    } catch (err) {
      setError(apiMessage(err));
    }
  };
  const source = doc.source_url && /^https?:\/\//i.test(doc.source_url) ? doc.source_url : null;
  return (
    <div className="scr-actions">
      {error && <span className="error-text" role="alert">{error}</span>}
      {doc.file_url ? <FileLink url={API_BASE + doc.file_url} name={doc.title} open className="button-link secondary">Original file</FileLink>
        : source && <a className="button-link secondary" href={source} target="_blank" rel="noreferrer">Original file</a>}
      {doc.value_rows.length > 0 && <button type="button" className="secondary" onClick={() => exportValues(doc)}><Icon name="Download" />Export values</button>}
      {doc.hidden ? <button type="button" className="secondary" onClick={() => void change(false)}>Show in search</button>
        : <button type="button" className="secondary" onClick={() => setAsking(true)}>Hide from search</button>}
      {asking && (
        <Question title="Hide this document?" onNo={() => setAsking(false)} foot={(
          <>
            <button type="button" className="secondary" onClick={() => setAsking(false)}>Cancel</button>
            <button type="button" className="btn-primary" onClick={() => void change(true)}>Hide from search</button>
          </>
        )}>
          <p>
            {counted.values(doc.value_rows.length)} and {doc.used_by.length === 1 ? "1 place" : `${doc.used_by.length} places`} use it. It is hidden from search, but stays readable behind these values.
          </p>
        </Question>
      )}
    </div>
  );
}

function FindInDocument({ docId, onPick }: { docId: string; onPick: (page: number, text: string) => void }) {
  const [typed, setTyped] = useState("");
  const [asked, setAsked] = useState("");
  const found = useQuery({ queryKey: ["library-find", docId, asked], queryFn: () => findInDocument(docId, asked), enabled: asked !== "" });
  return (
    <div className="lib-find">
      <form className="wb-toolbar" role="search" onSubmit={(e) => { e.preventDefault(); setAsked(typed.trim()); }}>
        <input className="wb-search" type="search" aria-label="Search in this document" placeholder="Search in this document" maxLength={200} value={typed}
          onChange={(e) => { setTyped(e.target.value); if (!e.target.value) setAsked(""); }} />
        <button type="submit" className="secondary"><Icon name="Search" />Search</button>
        <span className="muted" role="status">
          {asked && (found.isError ? "The document could not be searched." : found.data && (found.data.length === 0 ? "Nothing found in this document." : `${found.data.length === 200 ? "First 200" : found.data.length} ${found.data.length === 1 ? "place" : "places"}`))}
        </span>
      </form>
      {asked && !!found.data?.length && (
        <ul className="wb-lines lib-matches">
          {found.data.map((hit, i) => (
            <li key={i}><button type="button" className="link-button" onClick={() => onPick(hit.page, asked)}><b>p. {hit.page}</b> <Marked text={hit.text} mark={asked} /></button></li>
          ))}
        </ul>
      )}
    </div>
  );
}
