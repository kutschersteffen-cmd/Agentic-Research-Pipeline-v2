import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { apiMessage } from "../../../lib/apiError";

/** The `In use` step: the extraction runs that used any version of the schema, newest first. */
export function SchemaInUseStep({ schemaId }: { schemaId: string }) {
  const runs = useQuery({ queryKey: ["schema-runs", schemaId], queryFn: () => api.schemaRuns(schemaId) });
  if (runs.isPending) return <p className="muted" role="status">Loading…</p>;
  if (runs.isError) return <p className="error-text" role="alert">{apiMessage(runs.error)}</p>;
  if (runs.data.length === 0) return <p className="muted">No run has used this schema yet.</p>;
  return (
    <ul className="defs-runs" aria-label="Runs of this schema">
      {runs.data.map((r) => (
        <li key={r.run_id}>
          <span>v{r.version}</span>
          <span>{r.trial ? "trial" : "run"}</span>
          <span className="muted">{r.status.replace("_", " ")}</span>
          <time dateTime={r.created_at}>{r.created_at.slice(0, 10)}</time>
        </li>
      ))}
    </ul>
  );
}
