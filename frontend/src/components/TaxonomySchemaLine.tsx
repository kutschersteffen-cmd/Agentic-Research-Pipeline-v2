import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { taxonomySchemaQuery } from "../lib/taxonomySchemaQuery";
import { newSchemaHref, schemaHref } from "../lib/schemaAddress";
import { useMe } from "../lib/reviewer";
import { openNewFlow } from "../pages/ArgusStart";
import type { DataPointSchema, Taxonomy } from "../types";
import { ConfirmSignedIn } from "./ConfirmSignedIn";

/** The extraction schema attached to one taxonomy version: its state, what can be done with it, and the way to the Schema Workbench.
 * From `flow`, the last step of New theme, the Schema Workbench leads back to the theme. */
export function TaxonomySchemaLine({ taxonomy, flow = false }: { taxonomy: Taxonomy; flow?: boolean }) {
  const me = useMe();
  const client = useQueryClient();
  const options = taxonomySchemaQuery(taxonomy);
  const query = useQuery(options);
  const schema: DataPointSchema | null | undefined = query.data;
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [actError, setError] = useState<string | null>(null);
  const error = actError ?? (query.isError ? (query.error as Error).message : null);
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
  const address = schema ? `${schemaHref(schema.schema_id)}${flow ? `?theme=${encodeURIComponent(taxonomy.taxonomy_id)}` : ""}` : flow && (schema === null || error) ? newSchemaHref({ theme: taxonomy.taxonomy_id }) : null;
  const workbenchLink = address && <a href={address}>Open in Schema Workbench</a>;
  if (schema === undefined) return <>{error && <p className="error-text" role="alert">{error}</p>}{workbenchLink}</>;
  return (
    <div className="toolbar">
      {confirming && schema && (
        <ConfirmSignedIn
          title={`Release schema ${schema.schema_id}?`}
          confirmLabel="Release schema"
          onConfirm={() => act(() => api.releaseSchema(schema))}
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
      {schema === null && canEdit && (
        <button onClick={() => act(() => api.generateTaxonomySchema(taxonomy.taxonomy_id, taxonomy.version))} disabled={busy} aria-busy={busy}>
          Generate schema
        </button>
      )}
      {schema && canEdit && (
        <button type="button" className="secondary" disabled={busy} aria-busy={busy} onClick={() => act(async () => {
          await openNewFlow({ schema: { schema_id: schema.schema_id, version: schema.version ?? 1 } });
          return schema;
        })}>
          {schema.release_flag ? "Use in Argus" : "Try in Argus"}
        </button>
      )}
      {schema && !schema.release_flag && me?.role === "approver" && (
        <button onClick={() => setConfirming(true)} disabled={busy}>
          Release schema
        </button>
      )}
      {workbenchLink}
      {error && <p className="error-text" role="alert">{error}</p>}
    </div>
  );
}
