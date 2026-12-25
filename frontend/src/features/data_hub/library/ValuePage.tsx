import { useMemo, useState } from "react";
import { PageBar } from "../../../components/PageBar";
import { useQuery } from "@tanstack/react-query";
import { useContextSelection } from "../../../lib/contextPanel";
import { libraryDocument, libraryValue } from "./api";
import { documentHref, LIBRARY, shownValue, valueHref } from "./format";
import { DetailsButton, ValuePane } from "./panes";
import { PageReader } from "./PageReader";
import "./library.css";
import { Icon } from "../../../components/Icon";

/** `#/library/value/<fact_id>` (spec data-hub, decision 34): the page the value was read from with its quote marked, and beside it its source
 * and what uses it. */
export function ValuePage({ factId }: { factId: number }) {
  const read = useQuery({ queryKey: ["library-value", factId], queryFn: () => libraryValue(factId) });
  const value = read.data;
  const doc = useQuery({ queryKey: ["library-document", value?.doc_id], queryFn: () => libraryDocument(value!.doc_id!), enabled: !!value?.doc_id });
  const [turned, setTurned] = useState<number | null>(null);
  const selection = useMemo(() => value ? { title: value.field, detail: value.company, panes: [{ id: "value", label: "Value", content: <ValuePane value={value} /> }], tabs: {} } : null, [value]);
  useContextSelection(selection);

  return (
    <div className="page wb-page lib-page">
      <header><PageBar title={value ? `${value.field}, ${value.company}` : "Value"} above={[{ ...LIBRARY, href: "#/library?kind=values" }]} /></header>
      <p className="page-what">
        {value?.doc_id && <a href={documentHref(value.doc_id, value.page, value.quote ?? undefined)}>Open the document</a>}
        {value && <DetailsButton />}
      </p>
      {read.isPending && <p className="muted loading" role="status">Loading…</p>}
      {read.isError && (
        <p className="error-text" role="alert">This value could not be opened. The library itself still works. <button type="button" className="secondary" onClick={() => void read.refetch()}><Icon name="Refresh" />Try again</button></p>
      )}
      {value && (
        <>
          {value.current_fact_id && <p>This value was replaced. <a href={valueHref(value.current_fact_id)}>Open the current one</a></p>}
          {value.withdrawn && <p>This value was withdrawn. It no longer counts, and no other value took its place.</p>}
          <p className="lib-value"><b>{shownValue(value.value, value.unit)}</b> {value.year && <span className="muted">{value.year}{value.page ? `, p. ${value.page}` : ""}</span>}</p>
          {value.quote && <blockquote className="lib-quote">{value.quote}</blockquote>}
          {!value.doc_id && <p className="muted">This value came without a document, so there is no page to show.</p>}
        </>
      )}
      {doc.isError && <p className="error-text" role="alert">The page could not be read. The value above still holds. <button type="button" className="secondary" onClick={() => void doc.refetch()}><Icon name="Refresh" />Try again</button></p>}
      {value && doc.data && <PageReader doc={doc.data} page={turned ?? value.page ?? 1} mark={(turned ?? value.page) === value.page ? value.quote ?? undefined : undefined} onPage={setTurned} />}
    </div>
  );
}
