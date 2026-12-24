import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api } from "../../../../api/client";
import type { components } from "../../../../api/schema.gen";
import { apiMessage } from "../../../../lib/apiError";
import { schemaHref } from "../../../../lib/schemaAddress";
import { saveMapping, setSchema } from "./api";
import { benchmarkHref } from "./format";
import { MethodologyDraft } from "./MethodologyDraft";
import { Labeled } from "./Labeled";
import { Icon } from "../../../../components/Icon";

type View = components["schemas"]["BenchmarkView"];
type Row = components["schemas"]["MappingRow"];

/** Step 2: the extraction schema, and which of its fields each provider data point is compared with. */
export function SchemaStep({ bm, canEdit, search, onChange }: { bm: View; canEdit: boolean; search: string; onChange: (v: View) => void }) {
  const schemas = useQuery({ queryKey: ["schema-overview"], queryFn: () => api.schemasOverview() });
  const schema = useQuery({ queryKey: ["schema", bm.schema_id], queryFn: () => api.getSchema(bm.schema_id as string), enabled: !!bm.schema_id });
  const [rows, setRows] = useState<Row[]>(bm.mapping);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setRows(bm.mapping), [bm.mapping]);

  // Back from the Workbench with `schema=<id>&draft=<id>`: pick that schema once, then drop both from the address.
  // A viewer cannot save, so for them the address is only cleaned.
  const handled = useRef(false);
  useEffect(() => {
    const params = new URLSearchParams(search);
    const saved = params.get("schema");
    if (!saved || !params.get("draft") || !bm.upload || handled.current) return;
    handled.current = true;
    (canEdit ? setSchema(bm.benchmark_id, saved).then(onChange) : Promise.resolve())
      .catch((err) => setError(apiMessage(err)))
      .finally(() => window.location.replace(benchmarkHref(bm.benchmark_id, 2)));
  }, [search, canEdit, bm.upload, bm.benchmark_id, onChange]);

  if (!bm.upload) {
    return <p>Upload the provider's data first. <a href={benchmarkHref(bm.benchmark_id, 1)}>Go to step 1</a></p>;
  }

  const edit = (code: string, change: Partial<Row>) => setRows((all) => all.map((r) => (r.provider_code === code ? { ...r, ...change } : r)));
  async function run(call: () => Promise<View>) {
    setBusy(true);
    setError(null);
    try {
      onChange(await call());
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }
  const locked = !canEdit || busy;
  const incomplete = rows.some((r) => Number.isNaN(r.tolerance_pct) || Number.isNaN(r.scale));

  return (
    <div className="defs-bench-step">
      <Labeled label="Schema">
        {(id) => (
          <select id={id} value={bm.schema_id ?? ""} disabled={locked} onChange={(e) => e.target.value && void run(() => setSchema(bm.benchmark_id, e.target.value))}>
            {!bm.schema_id && <option value="">Choose a schema</option>}
            {(schemas.data ?? []).map((s) => <option key={s.schema_id} value={s.schema_id}>{s.name}</option>)}
          </select>
        )}
      </Labeled>
      <MethodologyDraft bm={bm} canEdit={canEdit} onChange={onChange} />
      {error && <p className="error-text" role="alert">{error}</p>}
      {bm.schema_id && (
        <>
          <div className="table-wrap">
            <table className="data-table stack-on-phone" aria-label="Field mapping">
              <thead>
                <tr>{["Provider field", "Schema field", "Tolerance %", "Scale", "Confirmed"].map((h) => <th key={h} scope="col">{h}</th>)}</tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.provider_code}>
                    <td data-label="Provider field">{r.provider_name}<small className="muted"> {r.provider_code}</small></td>
                    <td data-label="Schema field">
                      <select
                        aria-label="Schema field"
                        value={r.field_id ?? ""}
                        disabled={locked}
                        onChange={(e) => edit(r.provider_code, { field_id: e.target.value || null, confirmed: e.target.value ? r.confirmed : false })}
                      >
                        <option value="">None</option>
                        {(schema.data?.fields ?? []).map((f) => <option key={f.field_id} value={f.field_id}>{f.name}</option>)}
                      </select>
                    </td>
                    <td data-label="Tolerance %">
                      <input type="number" step="any" min={0} max={100} aria-label="Tolerance %" value={Number.isNaN(r.tolerance_pct) ? "" : r.tolerance_pct} disabled={locked} onChange={(e) => edit(r.provider_code, { tolerance_pct: e.target.valueAsNumber })} />
                    </td>
                    <td data-label="Scale">
                      <input type="number" step="any" min={0} aria-label="Scale" value={Number.isNaN(r.scale) ? "" : r.scale} disabled={locked} onChange={(e) => edit(r.provider_code, { scale: e.target.valueAsNumber })} />
                    </td>
                    <td data-label="Confirmed">
                      <input type="checkbox" aria-label="Confirmed" checked={r.confirmed} disabled={locked || !r.field_id} onChange={(e) => edit(r.provider_code, { confirmed: e.target.checked })} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {incomplete && <p className="muted" role="status">Enter a tolerance and a scale for every row.</p>}
          <div className="row-actions">
            <a href={schemaHref(bm.schema_id)}>Edit fields and rules in Schema Workbench</a>
            {canEdit && (
              <>
                <button type="button" className="secondary" disabled={busy} onClick={() => setRows((all) => all.map((r) => (r.field_id ? { ...r, confirmed: true } : r)))}><Icon name="Approve" />
                  Confirm all suggestions
                </button>
                <button type="button" disabled={busy || incomplete} aria-busy={busy} onClick={() => void run(() => saveMapping(bm.benchmark_id, rows.map((r) => ({ provider_code: r.provider_code, field_id: r.field_id ?? null, tolerance_pct: r.tolerance_pct, scale: r.scale, confirmed: r.confirmed }))))}><Icon name="Save" />
                  Save mapping
                </button>
              </>
            )}
          </div>
        </>
      )}
    </div>
  );
}
