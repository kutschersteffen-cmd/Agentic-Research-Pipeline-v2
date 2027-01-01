import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { dateText, errorDetail, IN_FLIGHT, voteKeys, votesApi } from "./votes";
import { EvidenceRow } from "../../../components/EvidencePane";
import { filingSrc } from "./reviews";
import { LoadError } from "../../../components/LoadError";

/** The questions of an item's kind, answered from the company's documents; every answer has a quote. It never changes a recommendation. */
export function Analysis({ itemId, canWrite }: { itemId: string; canWrite: boolean }) {
  const qc = useQueryClient();
  const key = voteKeys.analysis(itemId);
  const analysis = useQuery({ queryKey: key, queryFn: () => votesApi.analysis(itemId), refetchInterval: (q) => (IN_FLIGHT.includes(q.state.data?.status ?? "") ? 2000 : false) });
  const write = useMutation({ mutationFn: () => votesApi.writeAnalysis(itemId), onSuccess: () => qc.invalidateQueries({ queryKey: key }) });
  const status = analysis.data?.status ?? null;
  const going = write.isPending || IN_FLIGHT.includes(status ?? "");
  const answers = analysis.data?.answers ?? []; // those of the last run that ended well, also while a new one runs or after it failed
  const none = analysis.data?.questions === 0;
  return (
    <div className="pd-part">
      <h3>Analysis</h3>
      <p className="pd-note">
        {none && !answers.length ? "There are no questions for this kind of item." : answers.length > 0 && analysis.data?.finished_at
          ? `Written by ${analysis.data.model ?? "the model"} on ${dateText(analysis.data.finished_at)} from the company's documents. It does not change the recommendation.`
          : "The model answers the questions an analyst asks about this kind of item, each with a quote from the company's documents."}
      </p>
      {answers.length > 0 && (
        <dl className="pd-answers">
          {answers.map((a, n) => (
            <div key={a.question_id}>
              <dt>{a.question}</dt>
              <dd>{a.status === "answered" ? a.text : <span className="pd-quiet">{a.status === "error" ? "Could not be read. Try again." : "Not found in the documents."}</span>}</dd>
              {a.quote && <dd><EvidenceRow open={n === answers.findIndex((x) => x.quote)} source={{ title: a.document ?? "Document", src: filingSrc(a.document_id), quote: a.quote }} /></dd>}
            </div>
          ))}
        </dl>
      )}
      {status === "failed" && <p className="error-text" role="alert">{answers.length > 0 ? "The new analysis" : "The analysis"} failed: {analysis.data?.error ?? "unknown reason"}</p>}
      {analysis.isError && <LoadError what="The analysis" error={analysis.error} />}
      {canWrite && !none && <button type="button" className="secondary" disabled={going} aria-busy={going} onClick={() => write.mutate()}>{answers.length > 0 ? "Write the analysis again" : "Write the analysis"}</button>}
      {!canWrite && !none && status === null && analysis.isSuccess && <p className="pd-quiet">No analysis yet.</p>}
      {write.isError && <p className="error-text" role="alert">{errorDetail(write.error)}</p>}
    </div>
  );
}
