import { OriginalLink } from "../OriginalPage";
import { useEffect, useRef } from "react";
import { decodeEntities } from "../../lib/entities";
import type { DeskCitation, DeskSentence, DeskSource } from "../../types";
import { GAP } from "../../lib/gap";

const KIND: Record<string, string> = { review_value: "Reviewed value", xbrl_fact: "XBRL fact", risk_factor: "10-K risk factor", upload: "Attached report" };

/** The right panel of a picked company: its whole answer, then each cited passage with the quote marked. */
export function RowSource({ sentences, sources, onOpen }: { sentences: DeskSentence[]; sources: DeskSource[]; onOpen?: () => void }) {
  const citations = sentences.flatMap((s) => s.citations);
  const once = citations.filter((c, i) => citations.findIndex((d) => d.source === c.source && d.quote === c.quote) === i);
  return (
    <div className="desk-source">
      {sentences.map((s) => <p key={s.n} data-check={s.status === "to_check" || undefined}>{s.text}</p>)}
      {sentences.some((s) => s.status === "to_check" && s.citations.length > 0) && <p className="desk-check">A quote was not found word for word in the report. Check it before you use it.</p>}
      {once.map((c, i) => <Passage key={i} citation={c} source={sources.find((s) => s.n === c.source)} />)}
      {onOpen && <button type="button" className="secondary" onClick={onOpen}>Open the report</button>}
    </div>
  );
}

function Passage({ citation, source }: { citation: DeskCitation; source?: DeskSource }) {
  const mark = useRef<HTMLElement>(null);
  useEffect(() => { // the quote in view inside the passage's own box
    const box = mark.current?.parentElement;
    if (box && mark.current) box.scrollTop = mark.current.offsetTop - 40;
  }, []);
  const at = source ? source.text.indexOf(citation.quote) : -1;
  return (
    <figure data-box="card">
      <figcaption>
        {source?.filename ?? KIND[source?.kind ?? ""] ?? "Source"}{citation.page !== null && `, page ${citation.page}`}
        {source?.kind === "risk_factor" && source.source_url && <>{GAP}<OriginalLink title="10-K" src={source.source_url} quote={citation.quote} page={citation.page}>Open the 10-K</OriginalLink></>}
      </figcaption>
      <blockquote>
        {source && at >= 0
          ? <>{decodeEntities(source.text.slice(0, at))}<mark ref={mark}>{decodeEntities(citation.quote)}</mark>{decodeEntities(source.text.slice(at + citation.quote.length))}</>
          : decodeEntities(citation.quote)}
      </blockquote>
    </figure>
  );
}
