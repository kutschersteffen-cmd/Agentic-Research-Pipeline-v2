import { useState } from "react";
import { useShowPanel } from "../../../lib/contextPanel";
import { dateText } from "../../../lib/runs";
import type { S } from "../../../types";
import { Status } from "./LibraryTables";
import type { Use } from "./api";
import { documentHref, entryWords, fieldWords, kindLabel, shownValue, hrefOf, valueHref, valueWords } from "./format";
import { GAP } from "../../../lib/gap";

/** Where the panel does not stand beside the page (below 1101 px), this opens it. */
export function DetailsButton() {
  const show = useShowPanel();
  return <button type="button" className="link-button lib-details" data-opens-panel="" onClick={show}>Details and use</button>;
}

function UsedBy({ uses }: { uses: Use[] }) {
  return (
    <section className="wb-section">
      <h3>Used by</h3>
      <ul className="wb-lines">
        {uses.map((u) => {
          const href = hrefOf(u);
          const what = u.kind === "company" ? `Company page: ${u.label}` : u.label;
          return <li key={`${u.kind} ${u.id}`}>{href ? <a href={href}>{what}</a> : what}</li>;
        })}
      </ul>
    </section>
  );
}

const entryLine = (v: S["LibraryDocumentPage"]["value_rows"][number]) => [fieldWords(v.field), entryWords(v.basis)].filter(Boolean).join(", ");

/** The right panel of a document: what it is, the values from it, and what uses it. */
export function DocumentPane({ doc, onJump }: { doc: S["LibraryDocumentPage"]; onJump: (factId: number, page: number | null) => void }) {
  const [pressed, setPressed] = useState<number | null>(null);
  return (
    <div className="lib-pane">
      <dl className="lib-facts">
        <dt>Company</dt><dd>{doc.company}</dd>
        <dt>Kind</dt><dd>{[kindLabel(doc.kind), doc.format].filter(Boolean).join(", ")}</dd>
        <dt>Published</dt><dd>{doc.published_at ? dateText(doc.published_at) : "Not known"}</dd>
        <dt>Added</dt><dd>{dateText(doc.added_at)}</dd>
        <dt>Pages</dt><dd>{doc.pages ?? "Not known"}</dd>
        <dt>Read by ARP</dt><dd>{doc.read ? "Yes" : "Not yet"}</dd>
      </dl>
      <section className="wb-section">
        <h3>Values from it ({doc.value_rows.length})</h3>
        {doc.value_rows.length === 0 ? <p className="muted">No value quotes this document yet.</p> : (
          <>
            {doc.read && <p className="muted">Press one and the text shows its place.</p>}
            <ul className="wb-lines lib-values">
              {doc.value_rows.map((v) => (
                <li key={v.fact_id} data-pressed={pressed === v.fact_id || undefined}>
                  <button type="button" className="lib-value" aria-pressed={pressed === v.fact_id} onClick={() => { setPressed(v.fact_id); onJump(v.fact_id, v.page); }}>
                    <strong>{typeof v.value === "string" ? valueWords(shownValue(v.value, v.unit)) : shownValue(v.value, v.unit)}</strong>
                    <span className="lib-entry" title={entryLine(v)}>{entryLine(v)}</span>
                    <span className="muted">{[v.year, v.page && `p. ${v.page}`].filter(Boolean).join(GAP)}</span>
                  </button>
                  <a href={valueHref(v.fact_id)} aria-label={`Value page: ${v.field}${v.year ? `, ${v.year}` : ""}`}>Details</a>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
      <UsedBy uses={doc.used_by} />
    </div>
  );
}

/** The right panel of a value: what it reads, where it comes from, and what uses it. */
export function ValuePane({ value }: { value: S["LibraryValuePage"] }) {
  const correct = value.review && `#/argus/review/${encodeURIComponent(value.review.run_id)}/${encodeURIComponent(value.review.item_key)}`;
  return (
    <div className="lib-pane">
      <dl className="lib-facts">
        <dt>Company</dt><dd>{value.company}</dd>
        <dt>Value</dt><dd>{shownValue(value.value, value.unit)}</dd>
        <dt>Year</dt><dd>{value.year ?? "Not known"}</dd>
        <dt>Status</dt><dd><Status status={value.status} /></dd>
        <dt>Source</dt>
        <dd>
          {value.doc_id ? <a href={documentHref(value.doc_id, value.page, value.quote ?? undefined)}>{value.document}{value.page ? `, p. ${value.page}` : ""}</a> : value.source ?? "Entered without a document"}
        </dd>
      </dl>
      <UsedBy uses={value.used_by} />
      {correct && <p><a href={correct}>Correct in Argus View</a></p>}
    </div>
  );
}
