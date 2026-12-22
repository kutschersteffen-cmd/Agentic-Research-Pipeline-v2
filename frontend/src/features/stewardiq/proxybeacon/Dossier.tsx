import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { dateText, dateTimeText, errorDetail, pct, voteKeys, votesApi, type Analysis, type Dossier as DossierData, type TraceEntry } from "./votes";

const IN_FLIGHT = ["queued", "running"];

const valueText = (v: string | number | boolean | null) => (v === null ? "–" : typeof v === "boolean" ? (v ? "yes" : "no") : String(v));
const entryText = (e: TraceEntry) => `${e.rule_id ?? e.issue_id}: ${e.reason}${e.value != null ? ` (value ${e.value}${e.limit != null ? `, limit ${e.limit}` : ""})` : ""}`;

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return <section aria-label={title} className="pb-dossier-part"><h3>{title}</h3>{children}</section>;
}

function Entries({ list, none }: { list: TraceEntry[]; none: string }) {
  return list.length === 0 ? <p className="muted">{none}</p> : <ul>{list.map((e, i) => <li key={`${e.rule_id ?? e.issue_id}-${i}`}>{entryText(e)}</li>)}</ul>;
}

/** The sections of an item's dossier, in the order of the spec: what the recommendation rests on, what is open, what the past and the peers show. */
function Body({ d }: { d: DossierData }) {
  const q = d.question;
  return (
    <>
      <Section title="Question">
        <p>{q.text}</p>
        <p className="muted">{[q.company, q.kind.replaceAll("_", " "), q.director_name, q.meeting_date && dateText(q.meeting_date)].filter(Boolean).join(" · ")}</p>
      </Section>
      <Section title="Decision">
        {d.decision ? <p>{d.decision.final_direction}{d.decision.final_direction !== d.decision.direction ? ` (the rules said ${d.decision.direction})` : ""} · {d.decision.status.replaceAll("_", " ")}. {d.decision.reason}</p> : <p className="muted">Not evaluated yet.</p>}
      </Section>
      <Section title="Proposal">{d.proposal ? <p>{d.proposal}</p> : <p className="muted">None: a person decides.</p>}</Section>
      <Section title="Confidence"><p>{d.confidence ?? "–"}</p></Section>
      <Section title="Against"><Entries list={d.against} none="No rule argues against." /></Section>
      <Section title="For"><Entries list={d.for} none="No rule argues for." /></Section>
      <Section title="Open">
        {d.open.length === 0 ? <p className="muted">Nothing is open.</p> : (
          <ul>{d.open.map((o) => <li key={o.issue_id}>{o.issue_id}{o.basis ? ` (${o.basis})` : ""}. Documents searched: {o.documents.length > 0 ? o.documents.join(", ") : "none"}</li>)}</ul>
        )}
      </Section>
      <Section title="Facts">
        {d.facts.length === 0 ? <p className="muted">No facts.</p> : (
          <ul>{d.facts.map((f) => (
            <li key={f.fact_id}>{f.fact_key}{f.director_name ? ` (${f.director_name})` : ""}: {valueText(f.value)}{f.document ? ` · ${f.document}` : ""}{f.page != null ? `, page ${f.page}` : ""}{f.quote ? ` · "${f.quote}"` : ""}</li>
          ))}</ul>
        )}
      </Section>
      <Section title="Prior year">
        {d.prior_year ? <p>{d.prior_year.description ?? d.prior_year.item_id}{d.prior_year.meeting_date ? ` · ${dateText(d.prior_year.meeting_date)}` : ""}{d.prior_year.support_pct != null ? ` · support ${pct(d.prior_year.support_pct)} %` : ""}{d.prior_year.votes.length > 0 ? ` · filed: ${d.prior_year.votes.map((v) => v.vote).join(", ")}` : ""}</p> : <p className="muted">No earlier meeting of this kind.</p>}
      </Section>
      <Section title="Peers">
        {d.peers.length === 0 ? <p className="muted">No peer figures.</p> : <ul>{d.peers.map((p) => <li key={p.fact_key}>{p.fact_key}: {p.value}, median {p.median} of {p.peers} peers, percentile {pct(p.percentile)}</li>)}</ul>}
      </Section>
      <Section title="Engagement">
        <p>{d.engagement.missed_commitments} missed commitments</p>
        {d.engagement.issues.length > 0 && <ul>{d.engagement.issues.map((i) => <li key={i.engagement_id}>{[i.theme, i.status, i.escalation_stage].filter(Boolean).join(" · ")}</li>)}</ul>}
      </Section>
      <Section title="Deadline"><p>{d.deadline ? `${dateTimeText(d.deadline)} UTC` : "No deadline set."}</p></Section>
    </>
  );
}

/** The analysis the model wrote from the meeting's documents, and the button that starts one. It never changes the direction. */
function AnalysisPart({ itemId, canWrite }: { itemId: string; canWrite: boolean }) {
  const qc = useQueryClient();
  const log = useQuery({
    queryKey: voteKeys.analysis(itemId), queryFn: () => votesApi.analysis(itemId),
    refetchInterval: (q) => (q.state.data && IN_FLIGHT.includes(q.state.data.status ?? "") ? 2000 : false),
  });
  const start = useMutation({ mutationFn: () => votesApi.writeAnalysis(itemId), onSuccess: () => qc.invalidateQueries({ queryKey: voteKeys.analysis(itemId) }) });
  const a: Analysis | undefined = log.data;
  const going = a?.status != null && IN_FLIGHT.includes(a.status);
  return (
    <Section title="Analysis">
      {canWrite && <button type="button" className="secondary" disabled={going || start.isPending} onClick={() => start.mutate()}>Write the analysis</button>}
      {going && <p role="status" className="muted">Reading the documents …</p>}
      {a?.status === "failed" && <p role="alert" className="error-text">{a.error ?? "The analysis failed."}</p>}
      {start.isError && <p role="alert" className="error-text">{errorDetail(start.error)}</p>}
      {a?.status === "done" && (
        <>
          <ul>
            {a.answers.map((r) => (
              <li key={r.question_id}>
                <strong>{r.question}</strong> {r.status === "answered" ? <>{r.value}. {r.text}{r.quote && <blockquote>"{r.quote}"{r.document ? ` · ${r.document}` : ""}</blockquote>}</> : <span className="muted">Not found in the documents.</span>}
              </li>
            ))}
          </ul>
          <p className="muted">Written by {a.model ?? "the model"}{a.finished_at ? ` · ${dateText(a.finished_at)}` : ""}. It does not change the recommendation.</p>
        </>
      )}
    </Section>
  );
}

/** The "Dossier" view of an item in the context panel. */
export function Dossier({ itemId, canWrite }: { itemId: string; canWrite: boolean }) {
  const dossier = useQuery({ queryKey: voteKeys.dossier(itemId), queryFn: () => votesApi.dossier(itemId) });
  if (dossier.isError) return <p className="error-text" role="alert">{errorDetail(dossier.error)}</p>;
  if (!dossier.data) return <p className="muted">Loading the dossier …</p>;
  return (
    <div className="pb-dossier">
      <div className="pb-bar2 pb-noprint"><button type="button" className="secondary" onClick={() => window.print()}>Print</button></div>
      <Body d={dossier.data} />
      <AnalysisPart itemId={itemId} canWrite={canWrite} />
    </div>
  );
}
