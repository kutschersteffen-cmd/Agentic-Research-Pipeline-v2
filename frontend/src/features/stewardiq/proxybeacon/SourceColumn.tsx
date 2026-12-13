import { useQuery } from "@tanstack/react-query";
import { around, errorDetail, factValue, isCompanyNumber, ordinal, voteKeys, votesApi, withUnit, type MeetingDetail, type MeetingFact } from "./votes";

const PICK = "Pick a fact in an item's trace to see the page it comes from.";

/** The right column: the page and quote of the picked fact, or the peer table of the meeting. */
export function SourceColumn({ meeting, fact }: { meeting: MeetingDetail | null; fact: MeetingFact | null }) {
  return (
    <section className="pb-col pb-source" aria-label="Source">
      <h2>Source</h2>
      {fact ? <Quote fact={fact} /> : <p className="muted">{PICK}</p>}
      {!fact && meeting && <Peers meeting={meeting} />}
    </section>
  );
}

function Quote({ fact }: { fact: MeetingFact }) {
  const doc = useQuery({ queryKey: voteKeys.document(fact.document_id ?? ""), queryFn: () => votesApi.document(fact.document_id!), enabled: !!fact.document_id });
  const quote = fact.quote ?? "";
  const text = doc.data ? around(doc.data.text, quote) : null;
  return (
    <div className="pb-quote">
      {!fact.grounded && <p className="pb-amber">Not grounded, not used</p>}
      {doc.data && <p className="pb-doc">{doc.data.title}</p>}
      {doc.isError && <p className="error-text" role="alert">{errorDetail(doc.error)}</p>}
      {fact.page != null && <p className="muted">Page {fact.page}</p>}
      <p className="pb-key">{fact.fact_key}{fact.director_name ? ` · ${fact.director_name}` : ""}: {factValue(fact)}</p>
      {quote && fact.grounded ? (
        <blockquote>
          {text?.before && <span className="muted">…{text.before}</span>}
          <mark>{quote}</mark>
          {text?.after && <span className="muted">{text.after}…</span>}
        </blockquote>
      ) : (
        quote && <blockquote>{quote}</blockquote>
      )}
    </div>
  );
}

/** "<company> against sector peers": the company's grounded numbers with the sector median and percentile. */
function Peers({ meeting }: { meeting: MeetingDetail }) {
  const latest = new Map<string, MeetingFact>();
  for (const f of meeting.facts) if (isCompanyNumber(f) && f.grounded) latest.set(f.fact_key, f);
  const rows = [...latest.values()];
  if (rows.length === 0) return null;
  return (
    <div>
      <h3>{meeting.company_name ?? meeting.meeting_id} against sector peers</h3>
      <div className="table-wrap">
        <table className="data-table pb-peers">
          <thead><tr><th>Metric</th><th>Value</th><th>Median</th><th>Pctl</th></tr></thead>
          <tbody>
            {rows.map((f) => (
              <tr key={f.fact_key}>
                <td>{f.fact_key}</td>
                <td>{factValue(f)}</td>
                <td>{f.benchmark ? withUnit(f.benchmark.median, f.fact_key) : "Too few peers"}</td>
                <td>{f.benchmark ? ordinal(f.benchmark.percentile) : "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
