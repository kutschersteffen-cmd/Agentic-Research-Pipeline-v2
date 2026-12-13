import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { api } from "../../../../api/client";
import type { components } from "../../../../api/schema.gen";
import { apiMessage } from "../../../../lib/apiError";
import { getBenchmark } from "./api";
import { CompareStep } from "./CompareStep";
import { benchmarkHref, STEPS, stepOf } from "./format";
import { RunStep } from "./RunStep";
import { SchemaStep } from "./SchemaStep";
import { SourceStep } from "./SourceStep";

/** `#/definitions/benchmarks/<id>/<n>`: one benchmark, its four steps. */
export function BenchmarkPage({ id, step, search, canEdit }: { id: string; step?: string; search: string; canEdit: boolean }) {
  const client = useQueryClient();
  const bm = useQuery({ queryKey: ["benchmark", id], queryFn: () => getBenchmark(id) });
  const schemas = useQuery({ queryKey: ["schema-overview"], queryFn: () => api.schemasOverview() });
  const n = stepOf(step);
  useEffect(() => { if (n === null) window.location.replace(benchmarkHref(id, 1)); }, [n, id]);

  const changed = (view: components["schemas"]["BenchmarkView"]) => {
    client.setQueryData(["benchmark", id], view);
    void client.invalidateQueries({ queryKey: ["benchmarks"] });
  };
  const schemaName = (schemaId: string | null) => schemas.data?.find((s) => s.schema_id === schemaId)?.name ?? schemaId ?? "–";

  return (
    <section className="card defs-bench" aria-label="Benchmark">
      <a className="defs-bench-back" href={benchmarkHref()}>All benchmarks</a>
      {bm.isError && <p className="error-text" role="alert">{apiMessage(bm.error)}</p>}
      {bm.data && n !== null && (
        <>
          <h2>{bm.data.name}</h2>
          <nav className="setup-chain" aria-label="Benchmark steps">
            {STEPS.map((label, i) => (
              <span key={label} className="setup-chain-item">
                {i > 0 && <span aria-hidden="true"> → </span>}
                <a href={benchmarkHref(id, i + 1)} aria-current={i + 1 === n ? "step" : undefined}>{`${i + 1} ${label}`}</a>
              </span>
            ))}
          </nav>
          {n === 1 && <SourceStep bm={bm.data} canEdit={canEdit} onChange={changed} />}
          {n === 2 && <SchemaStep bm={bm.data} canEdit={canEdit} search={search} onChange={changed} />}
          {n === 3 && <RunStep bm={bm.data} canEdit={canEdit} schemaName={schemaName} />}
          {n === 4 && <CompareStep bm={bm.data} canEdit={canEdit} schemaName={schemaName} />}
        </>
      )}
    </section>
  );
}
