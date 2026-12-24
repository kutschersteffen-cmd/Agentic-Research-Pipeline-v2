import { useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../../../api/client";
import { apiMessage } from "../../../lib/apiError";
import { schemaPath } from "../../../lib/schemaAddress";
import { companies as companyCount } from "../../../lib/themeBuilder";
import { useDebounced } from "../../../lib/useDebounced";
import type { DataPointSchema, DocType, TrialCompany } from "../../../types";
import { docTypesText } from "./fieldForm";
import { answersQuery, stopTest } from "./queries";
import { countOf } from "./tables";
import { TagList } from "./TagList";
import { TestResults } from "./TestResults";
import { companyState, type Answers } from "./testTexts";
import { useMayEdit } from "./useSchemaWork";
import { WideSplit } from "./WideSplit";
import { Icon } from "../../../components/Icon";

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

  async function act(what: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await what();
      setPicking(false);
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }
  const run = (companies: string[]) => void act(async () => {
    await api.startTrial(schema.schema_id, schema.version ?? 1, companies);
    await client.invalidateQueries({ queryKey: query.queryKey });
    setShowsEarly(false);
  });
  const stop = () => void act(async () => { client.setQueryData(query.queryKey, await stopTest(schema.schema_id, schema.version ?? 1)); });
  const toSchema = () => void navigate(schemaPath(schema.schema_id));
  const problem = error && <p className="error-text" role="alert">{error}</p>;

  if (latest.isPending) return <p className="muted loading" role="status">Loading…</p>;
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
          {mayEdit && <button type="button" className="secondary" disabled={busy} aria-busy={busy} onClick={stop}><Icon name="Stop" />Stop</button>}
        </div>
      </RunningTest>
    );
  }
  return (
    <TestResults schema={schema} answers={answers} mayEdit={mayEdit}>
      {answers.state === "running"
        ? <button type="button" className="secondary" onClick={() => setShowsEarly(false)}>Progress</button>
        : mayEdit && <button type="button" className="secondary" disabled={busy} aria-busy={busy} onClick={() => run(answers.companies.map((c) => c.company_id))}><Icon name="Start" />Run again</button>}
      {mayEdit && !schema.release_flag && <button type="button" className="secondary" onClick={() => void navigate(`${schemaPath(schema.schema_id)}/release`)}><Icon name="Approve" />Release</button>}
      {mayEdit && answers.state !== "running" && <button type="button" className="link-button" disabled={busy} onClick={() => setPicking(true)}>Test other companies</button>}
      {problem}
    </TestResults>
  );
}

function RunningTest({ schema, answers, children }: { schema: DataPointSchema; answers: Answers; children: ReactNode }) {
  return (
    <WideSplit label="Test" next="Results appear company by company.">
      <h2>Test is running</h2>
      <p className="swb-line">{schema.name}, {companyCount(answers.companies.length)}, {countOf(schema.fields.length, "field")} each</p>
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
    </WideSplit>
  );
}

function PickCompanies({ schema, busy, problem, onRun, onCancel }: {
  schema: DataPointSchema; busy: boolean; problem: ReactNode; onRun: (companies: string[]) => void; onCancel: () => void;
}) {
  const [picked, setPicked] = useState<TrialCompany[] | null>(null); // null: the first of the proposal
  const [search, setSearch] = useState("");
  const typed = search.trim();
  const wanted = useDebounced(typed, 250);
  const [id, version] = [schema.schema_id, schema.version ?? 1];
  const proposal = useQuery({ queryKey: ["schema-trial-sample", id, version], queryFn: () => api.trialSample(id, version) });
  const found = useQuery({ queryKey: ["schema-trial-sample", id, version, wanted], queryFn: () => api.trialSample(id, version, wanted), enabled: !!wanted });
  const companies = picked ?? proposal.data?.companies.slice(0, AT_FIRST) ?? [];
  const offered = wanted === typed ? (found.data?.companies ?? []).filter((c) => !companies.some((x) => x.company_id === c.company_id)) : [];
  const none = proposal.isSuccess && !proposal.data.companies.length;
  const add = (c: TrialCompany) => { setPicked([...companies, c]); setSearch(""); };
  return (
    <WideSplit label="Test" next="ARP reads the reports of these companies and shows per field whether it found an answer.">
      <h2>Test on reports</h2>
      <p className="swb-line">ARP answers the fields from the reports of a few companies. Nothing is saved to the company data.</p>
      {proposal.isPending && <p className="muted loading" role="status">Loading…</p>}
      {proposal.isError && <p className="error-text" role="alert">{apiMessage(proposal.error)}</p>}
      {none && <p className="muted">No company has reports yet.</p>}
      <form className="swb-form" onSubmit={(e) => { e.preventDefault(); onRun(companies.map((c) => c.company_id)); }}>
        {!none && (
          <>
            <TagList
              label="Companies" entries={companies.map((c) => c.company_id)} nameOf={(id) => companies.find((c) => c.company_id === id)?.name ?? id}
              onChange={(ids) => setPicked(companies.filter((c) => ids.includes(c.company_id)))}
            />
            <label><span className="swb-label">Add a company</span>
              <input
                type="search" placeholder="Type a name" aria-busy={typed !== "" && (found.isPending || wanted !== typed)} value={search} disabled={companies.length >= MOST} onChange={(e) => setSearch(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && typed) { e.preventDefault(); if (offered[0]) add(offered[0]); } }}
              /></label>
            {typed && (
              <ul className="swb-offered" aria-label="Matching companies">
                {offered.map((c) => <li key={c.company_id}><button type="button" className="link-button" onClick={() => add(c)}>{c.name}</button></li>)}
                {!offered.length && <li className={found.isPending || wanted !== typed ? "muted loading" : "muted"}>{found.isPending || wanted !== typed ? "Searching…" : found.isError ? apiMessage(found.error) : "No other company with reports has this name."}</li>}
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
          <button type="submit" disabled={busy || !companies.length} aria-busy={busy}><Icon name="Start" />Run test</button>
          <button type="button" className="secondary" disabled={busy} onClick={onCancel}>Cancel</button>
        </div>
      </form>
    </WideSplit>
  );
}
