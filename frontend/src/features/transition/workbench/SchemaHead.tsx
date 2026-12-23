import { useNavigate } from "react-router-dom";
import type { DataPointSchema, SchemaOverviewRow } from "../../../types";
import { RULEBOOK_SCHEMA_ID } from "../../data_hub/definitions/schemaEdit";
import { schemaPath, WORKSPACE_NAMES } from "./tables";

/** `v2 · draft · 3 fields`, for a released or read-only schema also where it is used. */
function headLine(schema: DataPointSchema, row: SchemaOverviewRow | undefined): string {
  const state = schema.schema_id === RULEBOOK_SCHEMA_ID ? "read-only" : schema.release_flag ? "released" : "draft";
  const count = schema.fields.length;
  const line = `v${schema.version} · ${state} · ${count} ${count === 1 ? "field" : "fields"}`;
  return state !== "draft" && row ? `${line} · used in ${WORKSPACE_NAMES[row.workspace]}` : line;
}

/** Name, state and buttons of the chosen schema, and one line about it: `message`, else its description. */
export function SchemaHead({ latest, row, message, mayEdit, busy, work, onEdit, onAddField }: {
  latest: DataPointSchema;
  row: SchemaOverviewRow | undefined;
  message: string | null;
  mayEdit: boolean;
  busy: boolean;
  /** While a next version is open in the browser: whether it can be saved, and its two ends. */
  work: { savable: boolean; onSave: () => void; onCancel: () => void } | null;
  onEdit: () => void;
  onAddField: () => void;
}) {
  const navigate = useNavigate();
  const id = encodeURIComponent(latest.schema_id);
  const toOldPage = () => void navigate(`/definitions/extraction/${id}`); // rules, test and release until their screens are here
  const addField = <button type="button" className="secondary" disabled={busy} onClick={onAddField}>Add field</button>;
  return (
    <>
      <h2>{latest.name}</h2>
      <p className="swb-line">{headLine(latest, row)}</p>
      {work ? (
        <div className="toolbar">
          {addField}
          <button type="button" disabled={busy || !work.savable} onClick={work.onSave}>Save draft</button>
          <button type="button" className="secondary" disabled={busy} onClick={work.onCancel}>Cancel</button>
        </div>
      ) : (
        <div className="toolbar">
          {mayEdit && (latest.release_flag ? <button type="button" className="secondary" onClick={onEdit}>Edit</button> : addField)}
          <button type="button" className="secondary" onClick={toOldPage}>Rules</button>
          {mayEdit && <button type="button" className="secondary" onClick={toOldPage}>Test</button>}
          {mayEdit && !latest.release_flag && <button type="button" onClick={toOldPage}>Release</button>}
          <button type="button" className="secondary" onClick={() => void navigate(`${schemaPath(latest.schema_id)}/versions`)}>Versions and use</button>
        </div>
      )}
      <div className="swb-note">
        <p className="muted" data-covered={!!message || undefined} aria-hidden={!!message}>{latest.description}</p>
        <p role="status">{message}</p>
      </div>
    </>
  );
}
