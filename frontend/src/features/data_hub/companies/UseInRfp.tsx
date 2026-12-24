import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../../api/client";
import { insertCaseStudy, rfpCaseStudies } from "./api";
import { apiMessage } from "../../../lib/apiError";
import "./companyPanel.css";

const RFPS = "#/agent?mode=rfp";
const settled = (status: string) => status === "approved" || status === "left blank";
const caseStudyPage = (companyId: string, issueId: string) => `#/stewardiq/reports/case-studies/${encodeURIComponent(companyId)}/${encodeURIComponent(issueId)}`;

type Props = { companyId: string; onCancel: () => void };

/** The panel behind `Use in RFP Q&A` (spec rfp-live-figures, slice 4): a released case study of this company becomes the draft of an open RFP question. */
export function UseInRfp({ companyId, onCancel }: Props) {
  const studies = useQuery({ queryKey: ["rfp", "case-studies", companyId], queryFn: () => rfpCaseStudies(companyId), staleTime: 0 });
  const projects = useQuery({ queryKey: ["rfp", "projects"], queryFn: api.listRfpProjects, staleTime: 0 });
  const error = studies.error ?? projects.error;
  if (error) return <p className="error-text" role="alert">{apiMessage(error)}</p>;
  if (!studies.data || !projects.data) return <p className="muted loading" role="status">Loading…</p>;
  const { released, engagements } = studies.data;
  if (released.length === 0) {
    return (
      <div className="co-form">
        <p>No case study of this company is released yet.</p>
        <ul className="c3-plain">
          {engagements.map((e) => <li key={e.issue_id}><a href={caseStudyPage(e.company_id, e.issue_id)}>{e.theme ? `Case study of ${e.theme}` : `Case study of ${e.issue_id}`}</a></li>)}
        </ul>
        <div className="row-actions"><button type="button" className="secondary" onClick={onCancel}>Close</button></div>
      </div>
    );
  }
  const open = projects.data.filter((p) => p.decided_count < p.question_count).sort((a, b) => b.id - a.id);
  if (open.length === 0) {
    return (
      <div className="co-form">
        <p>No RFP has an open question.</p>
        <p><a href={RFPS}>Open the RFPs</a></p>
        <div className="row-actions"><button type="button" className="secondary" onClick={onCancel}>Close</button></div>
      </div>
    );
  }
  return <Choose released={released} projects={open} onCancel={onCancel} />;
}

type Study = { issue_id: string; title: string; slot: string; released_at: string; content_sha256: string; text: string };
type Summary = { id: number; investor: string };

function Choose({ released, projects, onCancel }: { released: Study[]; projects: Summary[]; onCancel: () => void }) {
  const [issue, setIssue] = useState(released[0].issue_id);
  const [projectId, setProjectId] = useState(projects[0].id);
  const [qid, setQid] = useState<number | null>(null);
  const [find, setFind] = useState("");
  const study = released.find((r) => r.issue_id === issue) ?? released[0];
  const project = useQuery({ queryKey: ["rfp", "project", projectId], queryFn: () => api.getRfpProject(projectId), staleTime: 0 });
  const questions = (project.data?.questions ?? []).filter((q) => !settled(q.status) && q.question.toLowerCase().includes(find.trim().toLowerCase()));
  const chosen = project.data?.questions.find((q) => q.id === qid && !settled(q.status));
  const cache = useQueryClient();
  const insert = useMutation({
    mutationFn: () => insertCaseStudy(projectId, chosen!.id, { issue_id: study.issue_id, content_sha256: study.content_sha256, seen_answer: chosen!.answer }),
    onSuccess: () => cache.invalidateQueries({ queryKey: ["rfp"] }),
  });
  if (insert.isSuccess && chosen) {
    const n = project.data!.questions.findIndex((q) => q.id === chosen.id) + 1;
    return (
      <div className="co-form">
        <p role="status">{`Inserted in Q${n} of ${project.data!.investor}.`}</p>
        <p><a href={`${RFPS}&project=${projectId}&question=${chosen.id}`}>{`Open Q${n}`}</a></p>
        <div className="row-actions"><button type="button" className="secondary" onClick={onCancel}>Close</button></div>
      </div>
    );
  }
  return (
    <form className="co-form" onSubmit={(e) => { e.preventDefault(); insert.mutate(); }}>
      {released.length > 1 && (
        <label className="field-label">Case study
          <select value={issue} onChange={(e) => setIssue(e.target.value)}>{released.map((r) => <option key={r.issue_id} value={r.issue_id}>{r.title}</option>)}</select>
        </label>
      )}
      <label className="field-label">RFP
        <select value={projectId} onChange={(e) => { setProjectId(Number(e.target.value)); setQid(null); setFind(""); }}>
          {projects.map((p) => <option key={p.id} value={p.id}>{p.investor}</option>)}
        </select>
      </label>
      <fieldset className="co-stack">
        <legend>Question</legend>
        <input type="search" aria-label="Find a question" placeholder="Find a question" value={find} onChange={(e) => setFind(e.target.value)} />
        {project.isPending && <p className="muted loading" role="status">Loading…</p>}
        <div className="co-pick">
          {questions.map((q) => (
            <label key={q.id}>
              <input type="radio" name="question" checked={qid === q.id} onChange={() => { setQid(q.id); insert.reset(); }} />
              <span>{q.question}{q.answer.trim() && <small className="muted"><br />Has a draft</small>}</span>
            </label>
          ))}
        </div>
      </fieldset>
      {chosen?.answer.trim() && <p className="muted">This replaces the draft.</p>}
      <div>
        <h3>Preview</h3>
        <p className="co-preview co-pick">{study.text}</p>
      </div>
      {insert.isError && <p className="error-text" role="alert">{apiMessage(insert.error)}</p>}
      <div className="row-actions">
        <button type="submit" disabled={!chosen || insert.isPending} aria-busy={insert.isPending}>Insert as draft</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
