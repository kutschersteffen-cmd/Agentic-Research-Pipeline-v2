import { useQueries, useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useMe } from "../../../lib/reviewer";
import { queryKeys } from "../../../lib/queryClient";
import { dateText, errorDetail, factLabel, factValue, voteKeys, votesApi, type MeetingDetail, type MeetingFact } from "./votes";

const VERDICT: Record<string, string> = { fired: "Fired", passed: "Passed", missing: "Missing fact", skipped: "Skipped" };

/** `#/proxybeacon/lab`: fetch a proxy statement, read its facts with quotes and see what the guidelines make of them. */
export function SecLab({ meetingId, onPick }: { meetingId: string | null; onPick: (id: string) => void }) {
  const me = useMe();
  const qc = useQueryClient();
  const list = useQuery({ queryKey: voteKeys.meetings, queryFn: votesApi.meetings });
  const picked = useQuery({ queryKey: voteKeys.meeting(meetingId ?? ""), queryFn: () => votesApi.meeting(meetingId!), enabled: meetingId !== null });
  const meeting = picked.data ?? null;
  const options = [...(list.data ?? [])];
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] });
    void qc.invalidateQueries({ queryKey: queryKeys.waiting });
  };
  const fetchFacts = useMutation({ mutationFn: () => votesApi.lab(meetingId!), onSuccess: refresh });
  const evaluate = useMutation({ mutationFn: () => votesApi.evaluate(meetingId!), onSuccess: refresh });
  const canWrite = me != null && me.role !== "viewer";
  const label = (name: string | null, date: string | null) => `${name ?? "Meeting"} · ${date ? dateText(date) : "no date"}`;
  const extra = meeting && !options.some((m) => m.meeting_id === meeting.meeting_id) ? meeting : null;

  return (
    <div className="pb-lab">
      <p className="muted">Fetch a proxy statement, extract governance facts with their quotes, check each quote against the document and run the guidelines on them.</p>
      <div className="pb-bar2">
        <label>Meeting
          <select value={meetingId ?? ""} onChange={(e) => e.target.value && onPick(e.target.value)}>
            <option value="">Pick a meeting</option>
            {extra && <option value={extra.meeting_id}>{label(extra.company_name, extra.meeting_date)}</option>}
            {options.map((m) => <option key={m.meeting_id} value={m.meeting_id}>{label(m.company_name, m.meeting_date)}</option>)}
          </select>
        </label>
        {canWrite && (
          <button type="button" disabled={!meetingId || fetchFacts.isPending} onClick={() => fetchFacts.mutate()}>
            {fetchFacts.isPending ? "Fetching and extracting…" : "Fetch and extract"}
          </button>
        )}
      </div>
      {fetchFacts.error && <p className="error-text" role="alert">{errorDetail(fetchFacts.error)}</p>}
      {picked.isError && <p className="error-text" role="alert">{errorDetail(picked.error)}</p>}
      {meeting && (
        <>
          <Documents meeting={meeting} />
          <Facts meeting={meeting} />
          <Verdicts meeting={meeting} />
          <p className="muted">
            {canWrite && !meeting.frozen_at && <button type="button" disabled={evaluate.isPending} onClick={() => evaluate.mutate()}>Evaluate meeting</button>}{" "}
            Ungrounded facts are stored but never used by the guidelines.
          </p>
          {evaluate.error && <p className="error-text" role="alert">{errorDetail(evaluate.error)}</p>}
        </>
      )}
    </div>
  );
}

/** One line per document the facts come from: its title, how many facts it gave and how many are grounded. */
function Documents({ meeting }: { meeting: MeetingDetail }) {
  const ids = [...new Set(meeting.facts.map((f) => f.document_id).filter((id): id is string => !!id))];
  const docs = useQueries({ queries: ids.map((id) => ({ queryKey: voteKeys.document(id), queryFn: () => votesApi.document(id) })) });
  return (
    <>
      {ids.map((id, n) => {
        const facts = meeting.facts.filter((f) => f.document_id === id);
        return <p key={id} className="pb-doc">{docs[n].data?.title ?? id} · {facts.length} facts · {facts.filter((f) => f.grounded).length} grounded</p>;
      })}
    </>
  );
}

function Facts({ meeting }: { meeting: MeetingDetail }) {
  return (
    <section>
      <h3>Extracted facts with verbatim quotes</h3>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>Fact</th><th>Value</th><th>Page</th><th>Quote</th><th>Grounded</th></tr></thead>
          <tbody>
            {meeting.facts.map((f) => (
              <tr key={f.fact_id}>
                <td>{factLabel(f)}</td>
                <td>{factValue(f)}</td>
                <td>{f.page ?? "–"}</td>
                <td>{f.quote ? `“${f.quote}”` : "–"}</td>
                <td>{f.grounded ? <span><i className="pb-dot" aria-hidden="true" /> Verified</span> : <span className="pb-amber">Not grounded</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** One row per trace entry of the meeting's recommendations that used one of the facts above. */
function Verdicts({ meeting }: { meeting: MeetingDetail }) {
  const ids = new Set(meeting.facts.map((f: MeetingFact) => f.fact_id));
  const rows = meeting.items.flatMap((item) =>
    (item.recommendation?.trace ?? []).filter((t) => t.issue_id !== "pilot.scope" && t.fact_ids.some((id) => ids.has(id))).map((t) => ({ item, t })),
  );
  const evaluated = meeting.items.some((i) => i.recommendation);
  return (
    <section>
      <h3>Guideline verdicts on these facts</h3>
      {!evaluated ? (
        <p className="muted">Evaluate the meeting to see verdicts.</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Position</th><th>Item</th><th>Verdict</th></tr></thead>
            <tbody>
              {rows.map(({ item, t }) => (
                <tr key={`${item.item_id}/${t.issue_id}`}>
                  <td>{t.issue_id}</td>
                  <td>{item.item_number} · {item.director_name ?? item.description}</td>
                  <td className={t.outcome === "missing" ? "pb-amber" : undefined}>{VERDICT[t.outcome] ?? t.outcome}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
