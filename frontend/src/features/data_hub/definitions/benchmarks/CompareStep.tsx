import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { components } from "../../../../api/schema.gen";
import { CompanyCell } from "../../../../components/ui/CompanyLogo";
import { apiMessage } from "../../../../lib/apiError";
import { comparison, downloadComparison, putClass } from "./api";
import {
  arpText, benchmarkHref, CLASSES, filterRows, FILTERS, interval, passText, pct, providerText, reviewHref, runLabel, sourceText, STAGES,
  type ErrorClass, type FilterName, type Row, type Stage,
} from "./format";
import { Labeled } from "./Labeled";
import { WorkButton } from "../../../../components/WorkButton";
import { Icon } from "../../../../components/Icon";
import { GAP } from "../../../../lib/gap";

type View = components["schemas"]["BenchmarkView"];
const NOT_A_DIFFERENCE = ["equal", "both_empty"];

/** Step 4: per-field agreement of the provider with ARP, and every company's pair of values with the reason for each difference. */
export function CompareStep({ bm, canEdit, schemaName }: { bm: View; canEdit: boolean; schemaName: (id: string | null) => string }) {
  const client = useQueryClient();
  const started = bm.runs.filter((r) => r.run_id);
  const [runId, setRunId] = useState<string | undefined>();
  const [periodEnd, setPeriodEnd] = useState<string | undefined>();
  const [filter, setFilter] = useState<FilterName>("Differences");
  const [error, setError] = useState<string | null>(null);
  const key = ["benchmark-comparison", bm.benchmark_id, runId, periodEnd];
  const found = useQuery({ queryKey: key, queryFn: () => comparison(bm.benchmark_id, runId, periodEnd), enabled: started.length > 0, placeholderData: keepPreviousData });
  const mark = useMutation({
    mutationFn: (body: components["schemas"]["ClassPut"]) => putClass(bm.benchmark_id, body),
    onSuccess: () => client.invalidateQueries({ queryKey: ["benchmark-comparison", bm.benchmark_id] }),
    onError: (e) => setError(apiMessage(e)),
  });

  if (started.length === 0) return <p>Run the benchmark first. <a href={benchmarkHref(bm.benchmark_id, 3)}>Go to step 3</a></p>;
  const data = found.data;
  if (!data) return found.isError ? <p className="error-text" role="alert">{apiMessage(found.error)}</p> : <p className="muted loading" role="status">Loading…</p>;

  const fieldOf = (code: string) => data.fields.find((f) => f.provider_code === code)?.field_name ?? code;
  const classify = (r: Row, error_class: ErrorClass | null, stage: Stage | null) => {
    setError(null);
    mark.mutate({ run_id: data.run.run_id as string, company_id: r.company_id, provider_code: r.provider_code, period_end: data.period_end, class: error_class, stage: error_class === "arp_wrong" ? stage : null });
  };
  const shown = filterRows(data.rows, filter);

  return (
    <div className="defs-bench-step">
      <div className="defs-bench-form">
        <Labeled label="Run">
          {(id) => (
            <select id={id} value={data.run.run_id ?? ""} onChange={(e) => setRunId(e.target.value)}>
              {started.map((r) => <option key={r.run_id} value={r.run_id as string}>{runLabel(r, schemaName(r.schema_id))}</option>)}
            </select>
          )}
        </Labeled>
        <Labeled label="Period end">
          {(id) => (
            <select id={id} value={data.period_end} onChange={(e) => setPeriodEnd(e.target.value)}>
              {bm.period_ends.map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
          )}
        </Labeled>
        <WorkButton className="secondary" onClick={() => downloadComparison(bm.benchmark_id, data.run.run_id as string, data.period_end).catch((e: Error) => setError(apiMessage(e)))}><Icon name="Download" />
          Export CSV
        </WorkButton>
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
      <div className="table-wrap">
        <table className="data-table stack-on-phone" aria-label="Fields">
          <thead>
            <tr>{["Field", "Equal", "Different", "ARP only", "Provider only", "No result", "Both empty", "Agreement", "95 % interval", "Coverage", "Pass"].map((h) => <th key={h} scope="col">{h}</th>)}</tr>
          </thead>
          <tbody>
            {data.fields.map((f) => (
              <tr key={f.provider_code}>
                <td data-label="Field">{f.field_name}</td>
                <td data-label="Equal">{f.counts.equal}</td>
                <td data-label="Different">{f.counts.different}</td>
                <td data-label="ARP only">{f.counts.arp_only}</td>
                <td data-label="Provider only">{f.counts.provider_only}</td>
                <td data-label="No result">{f.counts.no_result}</td>
                <td data-label="Both empty">{f.counts.both_empty}</td>
                <td data-label="Agreement">{pct(f.agreement)}</td>
                <td data-label="95 % interval">{interval(f.agreement_low, f.agreement_high)}</td>
                <td data-label="Coverage">{pct(f.coverage)}</td>
                <td data-label="Pass">{passText(f.pass)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted">Pass: agreement ≥ {pct(bm.pass_agreement)} and coverage ≥ {pct(bm.pass_coverage)}.</p>
      <div className="chips" role="group" aria-label="Outcome">
        {FILTERS.map(([name]) => <button key={name} type="button" aria-pressed={filter === name} onClick={() => setFilter(name)}>{name}</button>)}
      </div>
      <div className="table-wrap">
        <table className="data-table stack-on-phone" aria-label="Rows">
          <thead>
            <tr>{["Company", "Field", "Provider", "ARP", "Source", "Class"].map((h) => <th key={h} scope="col">{h}</th>)}</tr>
          </thead>
          <tbody>
            {shown.map((r) => {
              const text = sourceText(r);
              const itemKey = r.arp?.item_key;
              const editable = canEdit && !NOT_A_DIFFERENCE.includes(r.outcome);
              return (
                <tr key={`${r.company_id}/${r.provider_code}`}>
                  <td data-label="Company"><CompanyCell company={r.company_id} name={r.company_name} /></td>
                  <td data-label="Field">{fieldOf(r.provider_code)}</td>
                  <td data-label="Provider">{providerText(r)}</td>
                  <td data-label="ARP">{arpText(r)}</td>
                  <td data-label="Source">
                    {text}{text && itemKey ? " " : ""}
                    {itemKey && <a href={reviewHref(data.run.run_id as string, itemKey)}>Open in Argus</a>}
                  </td>
                  <td data-label="Class">
                    {editable ? (
                      <>
                        <select aria-label="Class" value={r.class ?? ""} disabled={mark.isPending} onChange={(e) => classify(r, (e.target.value || null) as ErrorClass | null, r.stage ?? null)}>
                          <option value="">–</option>
                          {CLASSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                        </select>
                        {r.class === "arp_wrong" && (
                          <select aria-label="Stage" value={r.stage ?? ""} disabled={mark.isPending} onChange={(e) => classify(r, "arp_wrong", (e.target.value || null) as Stage | null)}>
                            <option value="">–</option>
                            {STAGES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                          </select>
                        )}
                      </>
                    ) : (
                      [CLASSES.find(([v]) => v === r.class)?.[1], STAGES.find(([v]) => v === r.stage)?.[1]].filter(Boolean).join(GAP)
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {shown.length === 0 && <p className="muted">No rows.</p>}
    </div>
  );
}
