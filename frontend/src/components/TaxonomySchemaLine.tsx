import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { SchemaWorkbench } from "../features/data_hub";
import { taxonomySchemaQuery } from "../lib/taxonomySchemaQuery";
import { useMe } from "../lib/reviewer";
import { openNewFlow } from "../pages/ArgusStart";
import type { DataPointSchema, Taxonomy } from "../types";
import { ConfirmSignedIn } from "./ConfirmSignedIn";

/** The extraction schema attached to one taxonomy version, with the shared Schema Workbench. `inline` (stepper step 4) shows the workbench at once instead of behind a button. */
export function TaxonomySchemaLine({ taxonomy, inline = false }: { taxonomy: Taxonomy; inline?: boolean }) {
  const me = useMe();
  const client = useQueryClient();
  const options = taxonomySchemaQuery(taxonomy);
  const query = useQuery(options);
  const schema: DataPointSchema | null | undefined = query.data;
  const refresh = () => client.invalidateQueries({ queryKey: options.queryKey });
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [actError, setError] = useState<string | null>(null);
  const error = actError ?? (query.isError ? (query.error as Error).message : null);
  const [open, setOpen] = useState(false);
  const canEdit = me && me.role !== "viewer";
  const ratified = taxonomy.status === "ratified";

  async function act(call: () => Promise<DataPointSchema>) {
    setConfirming(false);
    setBusy(true);
    setError(null);
    try {
      client.setQueryData(options.queryKey, await call());
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!ratified) return <p className="muted">Schema: ratify this version first</p>;
  if (schema === undefined) return error ? <p className="error-text" role="alert">{error}</p> : null;
  const showBench = schema && (inline || open);
  return (
    <div>
      <div className="toolbar">
        {confirming && schema && (
          <ConfirmSignedIn
            title={`Release schema ${schema.schema_id}?`}
            confirmLabel="Release schema"
            onConfirm={() => act(() => api.releaseSchema(schema.schema_id, schema.version ?? 1))}
            onCancel={() => setConfirming(false)}
          >
            <p>Releasing lets Theme Builder runs and extraction jobs use this schema for final results.</p>
          </ConfirmSignedIn>
        )}
        <span>
          Schema:{" "}
          {schema === null
            ? "Not generated"
            : schema.release_flag
              ? `Released by ${schema.released_by} on ${schema.released_at?.slice(0, 10)}`
              : "Not released"}
        </span>
        {schema === null && me && me.role !== "viewer" && (
          <button onClick={() => act(() => api.generateTaxonomySchema(taxonomy.taxonomy_id, taxonomy.version))} disabled={busy}>
            Generate schema
          </button>
        )}
        {schema && !inline && (
          <button type="button" className="secondary" aria-expanded={open} onClick={() => setOpen(!open)}>
            Schema Workbench
          </button>
        )}
        {schema && !schema.release_flag && me?.role === "approver" && (
          <button onClick={() => setConfirming(true)} disabled={busy}>
            Release schema
          </button>
        )}
        {error && <p className="error-text" role="alert">{error}</p>}
      </div>
      {showBench && (
        <section className="card" aria-label="Schema Workbench">
          <div className="toolbar">
            {canEdit && (
              <button type="button" className="secondary" disabled={busy} onClick={() => act(async () => {
                await openNewFlow({ schema: { schema_id: schema.schema_id, version: schema.version ?? 1 } });
                return schema;
              })}>
                {schema.release_flag ? "Use in Argus" : "Try in Argus"}
              </button>
            )}
            <a href={`#/definitions/extraction/${encodeURIComponent(schema.schema_id)}`}>Open in Definitions</a>
          </div>
          <SchemaWorkbench
            schemaId={schema.schema_id}
            taxonomy={{ taxonomy_id: taxonomy.taxonomy_id, version: taxonomy.version }}
            onChange={() => void refresh()}
          />
        </section>
      )}
    </div>
  );
}
