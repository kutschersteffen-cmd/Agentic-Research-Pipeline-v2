import { useEffect, useState } from "react";
import { api } from "../api/client";
import { useMe } from "../lib/reviewer";
import { openNewFlow } from "../pages/ArgusStart";
import type { DataPointSchema, Taxonomy } from "../types";
import { SchemaWorkbench } from "../features/data_hub";
import { ConfirmSignedIn } from "./ConfirmSignedIn";

/** The workbench for the extraction schema attached to one taxonomy version. */
export function TaxonomySchemaLine({ taxonomy }: { taxonomy: Taxonomy }) {
  const me = useMe();
  const [schema, setSchema] = useState<DataPointSchema | null | undefined>(undefined);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const canEdit = me && me.role !== "viewer";
  const ratified = taxonomy.status === "ratified";

  useEffect(() => {
    if (!ratified) return;
    let active = true;
    api
      .getTaxonomySchema(taxonomy.taxonomy_id, taxonomy.version)
      .then((value) => { if (active) setSchema(value); })
      .catch((err: Error) => {
        if (!active) return;
        if (err.message.startsWith("404")) setSchema(null);
        else setError(err.message);
      });
    return () => { active = false; };
  }, [ratified, taxonomy.taxonomy_id, taxonomy.version]);

  async function act(call: () => Promise<DataPointSchema>, after?: () => void) {
    setConfirming(false);
    setBusy(true);
    setError(null);
    try {
      setSchema(await call());
      after?.();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!ratified) return <p className="muted">Schema: ratify this version first</p>;
  if (schema === undefined) return error ? <p className="error-text" role="alert">{error}</p> : null;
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
        {schema && (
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
      {open && schema && (
        <section className="card" aria-label="Schema Workbench">
          <div className="toolbar">
            {canEdit && (
              <button type="button" className="secondary" disabled={busy} onClick={() => act(async () => {
                await openNewFlow({ schema: { schema_id: schema.schema_id, version: schema.version ?? 1 } });
                return schema;
              })}>{schema.release_flag ? "Use in Argus" : "Try in Argus"}</button>
            )}
            <a href={`#/definitions/extraction/${encodeURIComponent(schema.schema_id)}`}>Open in Definitions</a>
          </div>
          <SchemaWorkbench
            schemaId={schema.schema_id}
            taxonomy={{ taxonomy_id: taxonomy.taxonomy_id, version: taxonomy.version }}
            onChange={() => void api.getTaxonomySchema(taxonomy.taxonomy_id, taxonomy.version).then(setSchema, (err: Error) => setError(err.message))}
          />
        </section>
      )}
    </div>
  );
}
