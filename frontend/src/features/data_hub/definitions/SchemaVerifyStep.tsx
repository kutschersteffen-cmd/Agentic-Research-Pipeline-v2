import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { apiMessage, isNotFound } from "../../../lib/apiError";
import type { CheckReport, DataPointSchema, ReferenceResult, TrialCompany } from "../../../types";

const CELLS = 10;

/** `found` of `sample` as ten cells. */
function Bar({ found, sample }: { found: number; sample: number }) {
  const filled = sample ? Math.round((CELLS * found) / sample) : 0;
  return (
    <span className="defs-bar" role="img" aria-label={`${found} of ${sample} companies`}>
      {Array.from({ length: CELLS }, (_, i) => <i key={i} data-on={i < filled} />)}
    </span>
  );
}

function Totals({ totals }: { totals: NonNullable<CheckReport["totals"]> }) {
  return (
    <dl className="defs-totals">
      <div><dt>Found</dt><dd>{totals.found}</dd></div>
      <div><dt>Cited</dt><dd>{totals.cited}</dd></div>
      <div><dt>Rule broken</dt><dd>{totals.rule_broken}</dd></div>
      <div><dt>Uncertain</dt><dd>{totals.uncertain}</dd></div>
    </dl>
  );
}

/** The line about the schema's reference cases and the ones this version, or its baseline, got wrong. */
function Reference({ reference, version, baseline, names }: { reference: ReferenceResult; version: number; baseline: number | null; names: Map<string, string> }) {
  return (
    <>
      <p>
        Reference cases: {reference.cases}. v{version} matches {reference.matched_version}
        {baseline !== null && reference.matched_baseline !== null && <>, v{baseline} matches {reference.matched_baseline}</>}.
      </p>
      <ul className="defs-differences" aria-label="Reference cases that differ">
        {reference.differences.map((d) => (
          <li key={`${d.company_id}:${d.field_id}`}>
            {names.get(d.company_id) ?? d.company_id} · <code>{d.field_id}</code>: expected {String(d.expected)}, v{version} {String(d.version_value ?? "missing")}
            {baseline !== null && <>, v{baseline} {String(d.baseline_value ?? "missing")}</>}
          </li>
        ))}
      </ul>
    </>
  );
}

function Report({ report, version, names }: { report: CheckReport; version: number; names: Map<string, string> }) {
  if (report.state === "running") return <p className="muted" role="status">Trial running on {report.companies.length} companies.</p>;
  if (report.state === "failed" || !report.fields || !report.totals) return <p className="error-text" role="alert">The trial failed. You can start another one.</p>;
  return (
    <>
      <Totals totals={report.totals} />
      <ul className="defs-report" aria-label="Check report per field">
        {report.fields.map((f) => (
          <li key={f.field_id}>
            <span><strong>{f.name}</strong> <code>{f.field_id}</code></span>
            <span className="defs-found">{f.found}/{f.sample} <Bar found={f.found} sample={f.sample} /></span>
            <span className="muted">
              cited {f.cited} · rule broken {f.rule_broken} · uncertain {f.uncertain}
              {report.baseline_version !== null && f.baseline && <> · baseline v{report.baseline_version} {f.baseline.found}/{f.baseline.sample}</>}
            </span>
            {f.warnings.map((w) => <span key={w} className="defs-warn">{w}</span>)}
          </li>
        ))}
      </ul>
      {report.reference && <Reference reference={report.reference} version={version} baseline={report.baseline_version} names={names} />}
    </>
  );
}

/** The `Verify` step: choose the companies of a trial run, start it and read the per-field check report. */
export function SchemaVerifyStep({ schema, canRun }: { schema: DataPointSchema; canRun: boolean }) {
  const client = useQueryClient();
  const id = schema.schema_id;
  const version = schema.version ?? 1;
  const [chosen, setChosen] = useState<TrialCompany[] | null>(null);
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const proposal = useQuery({ queryKey: ["schema-trial-sample", id, version], queryFn: () => api.trialSample(id, version) });
  const found = useQuery({ queryKey: ["schema-trial-sample", id, version, search], queryFn: () => api.trialSample(id, version, search.trim()), enabled: search.trim() !== "" });
  const report = useQuery({
    queryKey: ["schema-check-report", id, version], queryFn: () => api.checkReport(id, version), retry: false,
    refetchInterval: (q) => (q.state.data?.state === "running" ? 10_000 : false),
  });
  const companies = chosen ?? proposal.data?.companies ?? [];
  
  async function start(ids: string[]) {
    setBusy(true);
    setError(null);
    try {
      await api.startTrial(id, version, ids);
      await client.invalidateQueries({ queryKey: ["schema-check-report", id, version] });
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="defs-verify">
      <section aria-label="Trial companies">
        <p className="muted">Try this version on a mix of indexed companies.</p>
        {proposal.isPending && <p className="muted" role="status">Loading…</p>}
        {proposal.isSuccess && companies.length === 0 && <p className="muted">No indexed companies to try this version on.</p>}
        <ul className="defs-chips">
          {companies.map((c) => (
            <li key={c.company_id} className="chip">
              {c.name} <small>{c.sector}</small>
              <button type="button" className="defs-chip-x" aria-label={`Remove ${c.name}`} onClick={() => setChosen(companies.filter((x) => x !== c))}>×</button>
            </li>
          ))}
        </ul>
        {canRun && (
          <>
            <label className="defs-search">Add a company
              <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} />
            </label>
            <ul className="defs-chips" aria-label="Matching companies">
              {(found.data?.companies ?? []).filter((c) => !companies.some((x) => x.company_id === c.company_id)).map((c) => (
                <li key={c.company_id}><button type="button" className="secondary" onClick={() => { setChosen([...companies, c]); setSearch(""); }}>Add {c.name}</button></li>
              ))}
            </ul>
            <button type="button" disabled={busy || report.data?.state === "running" || companies.length === 0 || companies.length > 25} onClick={() => void start(companies.map((c) => c.company_id))}>Run trial</button>
          </>
        )}
        {!canRun && <p className="muted">Analysts and approvers start trial runs.</p>}
        {error && <p className="error-text" role="alert">{error}</p>}
      </section>
      {report.data && (
        <section aria-label="Check report">
          <h3>Check report</h3>
          <Report report={report.data} version={version} names={new Map(companies.map((c) => [c.company_id, c.name]))} />
          {canRun && report.data.state !== "running" && (
            <button type="button" className="secondary" disabled={busy} onClick={() => void start(report.data.companies)}>Run again</button>
          )}
        </section>
      )}
      {report.error && !isNotFound(report.error) && <p className="error-text" role="alert">{apiMessage(report.error)}</p>}
    </div>
  );
}
