import { HoldButton } from "../../../components/ui/HoldButton";
import { useState, type ReactNode } from "react";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../../../api/client";
import { apiMessage } from "../../../lib/apiError";
import { useMe } from "../../../lib/reviewer";
import type { DataPointSchema, SchemaRun } from "../../../types";
import { formulaOf, ruleIdOf, schemaRules } from "../../../lib/fieldRules";
import { schemaPath } from "../../../lib/schemaAddress";
import { releaseProblem } from "./formulaForm";
import { answersQuery, formulaQuery, keepLatest, latestKey, useRuns } from "./queries";
import { countOf } from "./tables";
import { brokenCount, type Answers } from "./testTexts";
import type { Arrival } from "./useArrival";
import { useMayEdit } from "./useSchemaWork";
import { incompleteFields } from "../../../lib/schemaTemplate";
import { WideSplit } from "./WideSplit";
import { Icon } from "../../../components/Icon";

const RUNS_LISTED = 50; // the runs endpoint names no more

function rulesText(schema: DataPointSchema, test: Answers | null): string {
  const n = schemaRules(schema.fields).length;
  const checked = test?.rules.some((r) => r.outcomes.some((o) => o.outcome === "kept" || o.outcome === "broken"));
  if (!test || !checked) return String(n);
  const broken = brokenCount(test);
  return broken ? `${n}, ${broken} broken in the last test` : `${n}, all kept in the last test`;
}

function testText(test: Answers | null): string {
  if (!test) return "No test yet";
  if (test.state === "running") return "Running";
  return test.state === "failed" ? "Failed" : `${test.found} of ${test.total} answers found`;
}

function neverFound(test: Answers | null): string {
  if (!test || test.state === "running" || test.state === "failed") return "—";
  return test.fields.filter((f) => f.answers.every((a) => a.state === "not_found")).map((f) => f.name).join(", ") || "None";
}

/** How many runs used any version; a test is no run. */
function usedText(runs: SchemaRun[]): string {
  const n = runs.filter((r) => !r.trial).length;
  if (runs.length >= RUNS_LISTED) return n ? `${n} or more runs` : `No run among the last ${RUNS_LISTED}`;
  return n ? countOf(n, "run") : "No run yet";
}

function warning(test: Answers | null): string | null {
  if (!test) return "No test for this version. You can still release.";
  if (test.state === "running") return "A test is still running.";
  if (test.state === "failed") return "The last test failed. You can still release.";
  const missing = test.fields.flatMap((f) => f.answers).filter((a) => a.state === "not_found").length;
  return missing ? `${missing} ${missing === 1 ? "answer was" : "answers were"} not found in the test. You can still release.` : null;
}

/** The formula rules whose examples do not show yet that they do what was meant; the server refuses a release with one. */
function useWaitingRules(schema: DataPointSchema) {
  const formulas = schemaRules(schema.fields).flatMap((r) => {
    const rule = formulaOf(r, schema.fields);
    return rule ? [{ id: ruleIdOf(r), sentence: r.sentence, rule }] : [];
  });
  const checks = useQueries({ queries: formulas.map(({ rule }) => formulaQuery(schema, { rule })) });
  return {
    reading: checks.some((c) => c.isPending),
    rules: formulas.flatMap(({ id, sentence, rule }, i) => {
      const problem = checks[i].data && releaseProblem((rule.examples ?? []).map((e) => e.expect), checks[i].data.results);
      return problem ? [{ id, text: `Rule “${sentence}”${problem}` }] : [];
    }),
  };
}

/** `#/transition/workbench/<schema id>/release`: what is known about the draft, and the button that releases it. */
export function SchemaRelease({ latest }: { latest: DataPointSchema }) {
  const [schema] = useState(latest); // what the page showed first: the server refuses to release anything else
  const client = useQueryClient();
  const navigate = useNavigate();
  const me = useMe();
  const [id, version] = [schema.schema_id, schema.version ?? 1];
  const answers = useQuery(answersQuery(id, version));
  const test = answers.data ?? null;
  const report = useQuery({ queryKey: ["schema-check-report", id, version, test?.trial_id], queryFn: () => api.checkReport(id, version), enabled: test?.state === "done" });
  const runs = useRuns(id);
  const waiting = useWaitingRules(schema);
  const mayEdit = useMayEdit(id);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const back = (arrival?: Arrival) => void navigate(schemaPath(id), { state: arrival ?? null });
  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await keepLatest(client, await api.releaseSchema(schema));
      const now = client.getQueryData<DataPointSchema>(latestKey(id));
      const nextStarted = now && now.version !== version; // somebody began the next version meanwhile, so that one is shown
      back({ note: `${nextStarted ? `v${version} is released` : "Released"}. You can now choose it in Argus View.` });
    } catch (err) {
      setError(apiMessage(err));
      setBusy(false);
    }
  }

  const incomplete = incompleteFields(schema.fields);
  const reference = report.data?.reference;
  const read = (query: { isError: boolean; error: unknown; isPending: boolean }, text: () => string): ReactNode =>
    query.isError ? <span className="error-text">{apiMessage(query.error)}</span> : query.isPending ? <span className="loading">Loading…</span> : text();
  const rows: [string, ReactNode][] = [
    ["Fields", schema.fields.length],
    ["Filled as the template asks", incomplete.length ? <span data-tone="ready">{schema.fields.length - incomplete.length} of {schema.fields.length}</span> : `All ${schema.fields.length}`],
    ["Rules", read(answers, () => rulesText(schema, test))],
    ["Last test", read(answers, () => testText(test))],
    ["Not found in any report", read(answers, () => neverFound(test))],
    ...(reference?.cases ? [["Reference cases", `${reference.matched_version} of ${reference.cases} match`] as [string, string]] : []),
    ["Used by", read(runs, () => usedText(runs.data ?? []))],
  ];
  if (schema.release_flag) return <p>v{version} is released. <a href={`#${schemaPath(id)}`}>Back to the schema</a></p>;
  const warn = answers.isSuccess && !waiting.rules.length ? warning(test) : null;
  return (
    <WideSplit label="Release" next="Argus View offers the schema for new runs. Older versions stay available.">
      <h2>Release {schema.name} v{version}?</h2>
      <p className="swb-line">After the release, Argus runs can use this version. A released version never changes.</p>
      {incomplete.length > 0 && (
        <>
          <p className="swb-line" data-tone="ready">{countOf(incomplete.length, "field")} {incomplete.length === 1 ? "misses" : "miss"} something the template asks for.</p>
          <div className="wb-scroll swb-fields swb-gaps">
            <table className="plain-table" aria-label="What is missing">
              <thead><tr><th scope="col">Field</th><th scope="col">Missing</th><th scope="col"><span className="visually-hidden">Action</span></th></tr></thead>
              <tbody>{incomplete.map(({ field, gaps }) => (
                <tr key={field.field_id}><td>{field.name}</td><td>{gaps.join(", ")}</td><td>{mayEdit && <button type="button" className="link-button" aria-label={`Fill in ${field.name}`} onClick={() => back({ fieldId: field.field_id, edit: true, forRelease: true })}>Fill in</button>}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </>
      )}
      <div className="swb-steps swb-checks">
        <table className="plain-table" aria-label="Before the release">
          <thead><tr><th scope="col">Check</th><th scope="col">Result</th></tr></thead>
          <tbody>{rows.map(([name, result]) => <tr key={name}><td>{name}</td><td>{result}</td></tr>)}</tbody>
        </table>
      </div>
      {warn && <p className="swb-line" data-tone="ready">{warn}</p>}
      {waiting.rules.map((r) => (
        <p key={r.id} className="swb-line" data-tone="ready">{r.text} {mayEdit && (
          <button type="button" className="link-button" onClick={() => void navigate(`${schemaPath(id)}/rules`, { state: { ruleId: r.id, edit: true, forRelease: true } satisfies Arrival })}>Add examples</button>
        )}</p>
      ))}
      {me && me.role !== "approver" && <p className="muted">An approver releases schemas.</p>}
      {error && <p className="error-text" role="alert">{error}</p>}
      <div className="toolbar">
        {me?.role === "approver" && <HoldButton disabled={busy || waiting.reading || waiting.rules.length > 0} aria-busy={busy} onHold={() => void submit()}>Release</HoldButton>}
        <button type="button" className="secondary" disabled={busy} onClick={() => back()}><Icon name="Back" />Back to the draft</button>
      </div>
    </WideSplit>
  );
}
