import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { HtmlOriginal } from "../../../components/HtmlOriginal";
import { Modal } from "../../../components/ui/Modal";
import { factName, reviewKeys, reviewsApi } from "./reviews";
import { errorDetail, voteKeys, votesApi, type MeetingFact } from "./votes";

const NOT_STORED = "The original document is not stored";

/** The filing a fact was read from, open at its quote. */
export function SourceDocument({ fact }: { fact: MeetingFact | null }) {
  const [large, setLarge] = useState(false);
  const id = fact?.document_id ?? "";
  const doc = useQuery({ queryKey: voteKeys.document(id), queryFn: () => votesApi.document(id), enabled: id !== "" });
  return (
    <section className="pd-side pd-source" aria-label="Source document">
      <h2>Source document</h2>
      {!fact && <p className="pd-note">Pick a fact to see the passage it comes from.</p>}
      {fact && !fact.document_id && <><p className="pd-note">This fact names no document.</p><Quote fact={fact} /></>}
      {fact?.document_id && (
        <>
          <p className="pd-note">{doc.data?.title ?? " "}</p>
          <Quote fact={fact} />
          <Filing fact={fact} onEnlarge={() => setLarge(true)} />
          {doc.data?.source_url && <p className="pd-under"><a href={doc.data.source_url} target="_blank" rel="noreferrer">Open the source on the internet</a></p>}
          {large && <Modal title={doc.data?.title ?? "Source document"} onClose={() => setLarge(false)}><div className="pd-large"><Quote fact={fact} /><Filing fact={fact} /></div></Modal>}
        </>
      )}
    </section>
  );
}

function Quote({ fact }: { fact: MeetingFact }) {
  return (
    <p className="pd-quote">
      <span className="pd-quiet">{fact.page != null && `Page ${fact.page}, `}{factName(fact.fact_key).toLowerCase()}</span>
      {fact.quote && <>“{fact.quote}”</>}
    </p>
  );
}

function Filing({ fact, onEnlarge }: { fact: MeetingFact; onEnlarge?: () => void }) {
  const id = fact.document_id!;
  const original = useQuery({ queryKey: reviewKeys.original(id, fact.fact_id), queryFn: () => reviewsApi.original(id, fact.fact_id), retry: false, staleTime: Infinity });
  if (original.isPending) return <div className="pd-paper pd-state loading">Loading the filing…</div>;
  if (original.isError) {
    const missing = errorDetail(original.error).includes(NOT_STORED);
    return <p className="pd-note" role={missing ? undefined : "alert"}>{missing ? "The original filing is not stored in ARP, so only the passage is shown." : `The filing could not be loaded: ${errorDetail(original.error)}`}</p>;
  }
  return <HtmlOriginal html={original.data} onEnlarge={onEnlarge} />;
}
