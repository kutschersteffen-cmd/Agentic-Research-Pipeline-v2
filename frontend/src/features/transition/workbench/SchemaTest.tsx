import { useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../../../api/client";
import { apiMessage } from "../../../lib/apiError";
import { schemaPath } from "../../../lib/schemaAddress";
import type { DataPointSchema, DocType, TrialCompany } from "../../../types";
import { docTypesText } from "./fieldForm";
import { answersQuery, stopTest } from "./queries";
import { countOf } from "./tables";
import { TestResults } from "./TestResults";
import { companyState, type Answers } from "./testTexts";
import { useMayEdit } from "./useSchemaWork";

const MOST = 25; // companies in one test; the server refuses more
const AT_FIRST = 3;

/** `#/transition/workbench/<schema id>/test`: choose companies, watch the test, read its answers. The latest test of the version is shown when there is one. */
export function SchemaTest({ schema }: { schema: DataPointSchema }) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const mayEdit = useMayEdit(schema.schema_id);
  const query = answersQuery(schema.schema_id, schema.version ?? 1);
  const latest = useQuery(query);
  const [picking, setPicking] = useState(false);
  const [showsEarly, setShowsEarly] = useState(false); // the answers of a test that is still running
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const answers = latest.data;

  async function act(what: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await what();
      await client.invalidateQueries({ queryKey: query.queryKey });
      setPicking(false);
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }
  const run = (companies: string[]) => void act(async () => { await api.startTrial(schema.schema_id, schema.version ?? 1, companies); setShowsEarly(false); });
  const toSchema = () => void navigate(schemaPath(schema.schema_id));
  const problem = error && <p className="error-text" role="alert">{error}</p>;

  if (latest.isPending) return <p className="muted" role="status">Loading…</p>;
  if (latest.isError) return <p className="error-text" role="alert">{apiMessage(latest.error)}</p>;
  if (picking || !answers) {
    if (!mayEdit) return <p className="muted">There is no test of v{schema.version} yet.</p>;
    return <PickCompanies schema={schema} busy={busy} problem={problem} onRun={run} onCancel={() => (answers ? setPicking(false) : toSchema())} />;
  }
  if (answers.state === "running" && !showsEarly) {
    return (
      <RunningTest schema={schema} answers={answers}>
        {problem}
        <div className="toolbar">
          <button type="button" onClick={() => setShowsEarly(true)}>Show results</button>
          {mayEdit && <button type="button" className="secondary" disabled={busy} onClick={() => void act(() => stopTest(schema.schema_id, schema.version ?? 1))}>Stop</button>}
        </div>
      </RunningTest>
    );
  }
  return (
    <TestResults schema={schema} answers={answers} mayEdit={mayEdit}>
      {answers.state === "running"
        ? <button type="button" className="secondary" onClick={() => setShowsEarly(false)}>Progress</button>
        : mayEdit && <button type="button" className="secondary" disabled={busy} onClick={() => run(answers.companies.map((c) => c.company_id))}>Run again</button>}
      {mayEdit && !schema.release_flag && <button type="button" className="secondary" onClick={() => void navigate(`${schemaPath(schema.schema_id)}/release`)}>Release</button>}
      {mayEdit && answers.state !== "running" && <button type="button" className="link-button" disabled={busy} onClick={() => setPicking(true)}>Test other companies</button>}
      {problem}
    </TestResults>
  );
}

function RunningTest({ schema, answers, children }: { schema: DataPointSchema; answers: Answers; children: ReactNode }) {
  return (
    <div className="swb-split swb-split-wide">
      <section className="swb-left" aria-label="Test">
        <h2>Test is running</h2>
        <p className="swb-line">{schema.name}, {answers.companies.length === 1 ? "1 company" : `${answers.companies.length} companies`}, {countOf(schema.fields.length, "field")} each</p>
        <div className="swb-steps">
          <table className="plain-table" aria-label="Progress">
            <thead><tr><th scope="col">Company</th><th scope="col">State</th></tr></thead>
            <tbody>
              {answers.companies.map((c) => {
                const [text, tone] = companyState(c);
                return <tr key={c.company_id}><td>{c.name}</td><td data-tone={tone}>{text}</td></tr>;
              })}
            </tbody>
          </table>
        </div>
        {children}
      </section>
      <section className="swb-right"><h2>What happens next</h2><p className="muted">Results appear company by company.</p></section>
    </div>
  );
}

function PickCompanies({ schema, busy, problem, onRun, onCancel }: {
  schema: DataPointSchema; busy: boolean; problem: ReactNode; onRun: (companies: string[]) => void; onCancel: () => void;
}) {
  const [picked, setPicked] = useState<TrialCompany[] | null>(null); // null: the first of the proposal
  const [search, setSearch] = useState("");
  const [id, version, wanted] = [schema.schema_id, schema.version ?? 1, search.trim()];
  const proposal = useQuery({ queryKey: ["schema-trial-sample", id, version], queryFn: () => api.trialSample(id, version) });
  const found = useQuery({ queryKey: ["schema-trial-sample", id, version, wanted], queryFn: () => api.trialSample(id, version, wanted), enabled: !!wanted });
  const companies = picked ?? proposal.data?.companies.slice(0, AT_FIRST) ?? [];
  const offered = wanted ? (found.data?.companies ?? []).filter((c) => !companies.some((x) => x.company_id === c.company_id)) : [];
  const none = proposal.isSuccess && !proposal.data.companies.length;
  const add = (c: TrialCompany) => { setPicked([...companies, c]); setSearch(""); };
  return (
    <div className="swb-split swb-split-wide">
      <section className="swb-left" aria-label="Test">
        <h2>Test on reports</h2>
        <p className="swb-line">ARP answers the fields from the reports of a few companies. Nothing is saved to the company data.</p>
        {proposal.isPending && <p className="muted" role="status">Loading…</p>}
        {proposal.isError && <p className="error-text" role="alert">{apiMessage(proposal.error)}</p>}
        {none && <p className="muted">No company has reports yet.</p>}
        <form className="swb-form" onSubmit={(e) => { e.preventDefault(); onRun(companies.map((c) => c.company_id)); }}>
          {!none && (
            <>
              <div role="group" aria-label="Companies">
                <span className="swb-label">Companies</span>
                <ul className="swb-words">
                  {companies.map((c) => (
                    <li key={c.company_id} className="swb-word">
                      {c.name}<button type="button" className="link-button" aria-label={`Remove ${c.name}`} onClick={() => setPicked(companies.filter((x) => x !== c))}>×</button>
                    </li>
                  ))}
                </ul>
              </div>
              <label><span className="swb-label">Add a company</span>
                <input
                  type="search" placeholder="Type a name" value={search} disabled={companies.length >= MOST} onChange={(e) => setSearch(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter" && wanted) { e.preventDefault(); if (offered[0]) add(offered[0]); } }}
                /></label>
              {wanted && (
                <ul className="swb-offered" aria-label="Matching companies">
                  {offered.map((c) => <li key={c.company_id}><button type="button" className="link-button" onClick={() => add(c)}>{c.name}</button></li>)}
                  {!offered.length && <li className="muted">{found.isPending ? "Searching…" : found.isError ? apiMessage(found.error) : "No other company with reports has this name."}</li>}
                </ul>
              )}
              {companies.length >= MOST && <p className="muted">A test reads at most {MOST} companies.</p>}
              <div className="swb-steps">
                <table className="plain-table" aria-label="Chosen companies">
                  <thead><tr><th scope="col">Company</th><th scope="col">Report</th></tr></thead>
                  <tbody>{companies.map((c) => <tr key={c.company_id}><td>{c.name}</td><td>{docTypesText(c.doc_types as DocType[])}</td></tr>)}</tbody>
                </table>
              </div>
            </>
          )}
          {problem}
          <div className="toolbar">
            <button type="submit" disabled={busy || !companies.length}>Run test</button>
            <button type="button" className="secondary" disabled={busy} onClick={onCancel}>Cancel</button>
          </div>
        </form>
      </section>
      <section className="swb-right"><h2>What happens next</h2><p className="muted">ARP reads the reports of these companies and shows per field whether it found an answer.</p></section>
    </div>
  );
}
