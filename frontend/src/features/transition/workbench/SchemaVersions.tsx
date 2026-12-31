import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { apiMessage } from "../../../lib/apiError";
import type { DataPointSchema, SchemaRun } from "../../../types";
import { taxonomyOfSchemaId } from "../../data_hub/definitions/schemaEdit";
import { FieldTable } from "./FieldTable";
import { useEarlier, useRuns, useVersions } from "./queries";
import { changesText, choosable } from "./tables";
import { Icon } from "../../../components/Icon";

/** `completed` reads `Finished`, as on Argus View; the other states read as they are called. */
function runState(run: SchemaRun): string {
  if (run.status === "completed") return "Finished";
  const words = run.status.replaceAll("_", " ");
  return words[0].toUpperCase() + words.slice(1);
}

function Runs({ schemaId }: { schemaId: string }) {
  const runs = useRuns(schemaId);
  if (runs.isPending) return <p className="muted loading" role="status">Loading…</p>;
  if (runs.isError) return <p className="error-text" role="alert">{apiMessage(runs.error)}</p>;
  if (!runs.data.length) return <p className="muted">No runs yet.</p>;
  return (
    <div className="wb-scroll swb-runs">
      <table className="plain-table" aria-label="Runs that used it">
        <thead><tr><th scope="col">Version</th><th scope="col">Kind</th><th scope="col">State</th></tr></thead>
        <tbody>{runs.data.map((r) => <tr key={r.run_id}><td>v{r.version}</td><td>{r.trial ? "Test" : "Run"}</td><td>{runState(r)}</td></tr>)}</tbody>
      </table>
    </div>
  );
}

/** Every version of a schema, the runs that used it, and the ways to a next version. */
export function SchemaVersions({ latest, mayEdit, generated, onEdit, onBack, onRegenerated }: {
  latest: DataPointSchema;
  mayEdit: boolean;
  /** The schema was generated from a theme, so it can be generated again. */
  generated: boolean;
  onEdit: (from: DataPointSchema) => void;
  onBack: () => void;
  onRegenerated: () => void;
}) {
  const [picked, setPicked] = useState<number | null>(null);
  const versions = useVersions(latest.schema_id);
  const earlier = picked === latest.version ? null : picked;
  const opened = useEarlier(latest.schema_id, earlier).data;
  const shown = earlier === null ? latest : opened;
  const theme = generated ? taxonomyOfSchemaId(latest.schema_id) : null;
  const regenerate = useMutation({ mutationFn: () => api.generateTaxonomySchema(theme!.taxonomy_id, theme!.version, true), onSuccess: onRegenerated });
  return (
    <div className="swb-split">
      <section className="swb-left" aria-label="Versions">
        <h2>Versions and use</h2>
        <p className="swb-line">{latest.name}</p>
        {versions.isError && <p className="error-text" role="alert">{apiMessage(versions.error)}</p>}
        <div className="wb-scroll swb-versions">
          <table className="plain-table" aria-label="Versions">
            <thead><tr><th scope="col">Version</th><th scope="col">State</th><th scope="col">Changes</th><th scope="col" className="r">Fields</th></tr></thead>
            <tbody>
              {(versions.data ?? []).map((v) => (
                <tr key={v.version} {...choosable(v.version === (picked ?? latest.version), () => setPicked(v.version))}>
                  <td>v{v.version}</td><td>{v.state === "released" ? "Released" : "Draft"}</td><td>{changesText(v)}</td><td className="r">{v.field_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <h2>Runs that used it</h2>
        <Runs schemaId={latest.schema_id} />
        {regenerate.isError && <p className="error-text" role="alert">{apiMessage(regenerate.error)}</p>}
        <div className="toolbar">
          {mayEdit && <button type="button" className="secondary" disabled={!shown} onClick={() => shown && onEdit(shown)}><Icon name="Edit" />Edit as a new version</button>}
          {mayEdit && theme && <button type="button" className="secondary" disabled={regenerate.isPending} aria-busy={regenerate.isPending} onClick={() => regenerate.mutate()}><Icon name="Add" />New version from the theme</button>}
          <button type="button" className="secondary" onClick={onBack}><Icon name="Back" />Back</button>
        </div>
      </section>
      <section className="swb-right" aria-label="Fields of the version">
        {picked === null
          ? <><h2>What happens next</h2><p className="muted">Every version stays readable. Editing always creates a new draft. Click a version to read its fields.</p></>
          : <><h2>Fields of v{picked}</h2>{shown ? <FieldTable fields={shown.fields} /> : <p className="muted loading" role="status">Loading…</p>}</>}
      </section>
    </div>
  );
}
