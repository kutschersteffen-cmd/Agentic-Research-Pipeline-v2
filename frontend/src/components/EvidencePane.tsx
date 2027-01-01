import { useState } from "react";
import { API_BASE } from "../api/client";
import { numberInQuote } from "../lib/reviewRows";
import { OriginalPage } from "./OriginalPage";

export type Evidence = {
  quote: string;
  title: string;
  /** The address of the document; none when ARP does not hold it. */
  src?: string | null;
  /** Where the publisher has it, for a document ARP may not hold. */
  web?: string | null;
  page?: number | null;
  /** Where the quote stands, in words. */
  place?: string;
};

/** What a person decides on: the original page with the quote marked, one source at a time. The text ARP read is a press away and says
 * that it is not the original; it is all there is when ARP has no original. `value` is the checked number, marked inside the quote. */
export function EvidencePane({ sources, value }: { sources: Evidence[]; value?: unknown }) {
  const [at, setAt] = useState(0);
  const [readsText, setReadsText] = useState(false);
  const source = sources[Math.min(at, sources.length - 1)];
  const src = source.src?.startsWith("/") ? `${API_BASE}${source.src}` : source.src;
  return (
    <div className="evp">
      {((src && source.quote) || sources.length > 1) && <div className="toolbar">
        {src && source.quote && (
          <span className="seg" role="group" aria-label="Source view">
            <button type="button" aria-pressed={!readsText} onClick={() => setReadsText(false)}>Original</button>
            <button type="button" aria-pressed={readsText} onClick={() => setReadsText(true)}>Passage</button>
          </span>
        )}
        {sources.length > 1 && (
          <span className="evp-steps">
            <button type="button" className="secondary" aria-label="Previous source" disabled={at === 0} onClick={() => setAt(at - 1)}>‹</button>
            <span>{at + 1} of {sources.length}</span>
            <button type="button" className="secondary" aria-label="Next source" disabled={at === sources.length - 1} onClick={() => setAt(at + 1)}>›</button>
          </span>
        )}
      </div>}
      {src && !readsText
        ? <OriginalPage key={at} title={source.title} src={src} web={source.web} quote={source.quote} page={source.page} value={numberInQuote(source.quote, value)?.text} fitMark />
        : (
          <>
            <p className="muted">{src ? "This is the text ARP read, not the original page." : `ARP has no original of this source.${source.quote && " This is the text it read."}`}</p>
            {source.quote && <blockquote data-box="paper">“{source.quote}”</blockquote>}
          </>
        )}
      {source.place && <p className="muted">{source.place}</p>}
    </div>
  );
}

/** One source of several in a list: its original opens under its name. `open`: shown from the start. */
export function EvidenceRow({ source, open = false }: { source: Evidence; open?: boolean }) {
  const [shown, setShown] = useState(open);
  return (
    <div className="evp-row">
      <button type="button" className="link-button" aria-expanded={shown} onClick={() => setShown(!shown)}>{[source.title, source.page != null && `page ${source.page}`].filter(Boolean).join(", ")}</button>
      {shown && <EvidencePane sources={[source]} />}
    </div>
  );
}
