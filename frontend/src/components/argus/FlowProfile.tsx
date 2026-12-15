import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { effectiveSettings, pickedProfile } from "../../lib/argusProfiles";
import type { ArgusFlow as Flow, ArgusProfile, DataPointSchema } from "../../types";

/** The panel of the Profile step: the whole profile of the extraction (schema and its fields, the settings it runs with, what will
 * happen) and Start extraction. Read only: schema and settings are changed on the page. */
export function FlowProfile({ flow, schema, lines, ready, busy, error, onStart }: {
  flow: Flow;
  schema: DataPointSchema | null;
  /** What will happen, one line each. */
  lines: string[];
  /** The run has what it needs (a schema, a file for at least one company). */
  ready: boolean;
  busy: boolean;
  error: string;
  onStart: () => void;
}) {
  const [profiles, setProfiles] = useState<ArgusProfile[] | null>(null);
  useEffect(() => {
    api.listArgusProfiles().then(setProfiles, () => undefined);
  }, []);
  const picked = profiles ? pickedProfile(profiles, flow.settings.profile) : undefined;
  const now = picked ? effectiveSettings(picked.settings, flow.settings.overrides ?? undefined) : null;
  const rows: [string, string][] = now && picked ? [
    ["Settings preset", picked.name],
    ["Speed", flow.settings.batch ? "Batch" : "Live"],
    ["Quality", now.mode],
    ["PDF reader", now.parser ?? "App setting"],
    ["Search", now.search ?? "App setting"],
    ["Reranker", now.reranker ?? "App setting"],
    ["Evidence passages", String(now.passages_per_field)],
    ["Send to review below", String(now.send_below_score)],
    ["Review the run at the end", now.run_review ? "Yes" : "No"],
    ["Stop a run at (USD)", String(now.cost_limit_usd)],
  ] : [];
  return (
    <div className="flow-profile">
      <h3>Schema</h3>
      {schema ? (
        <>
          <p>{schema.name} v{schema.version ?? 1} · {schema.release_flag ? "released" : "draft"} · {schema.fields.length} {schema.fields.length === 1 ? "field" : "fields"}</p>
          <ul className="flow-profile-fields" aria-label="Fields">
            {schema.fields.map((f) => <li key={f.field_id}>{f.name}{f.unit ? <span className="muted"> · {f.unit}</span> : null}</li>)}
          </ul>
        </>
      ) : (
        <p className="muted">{flow.schema_choice ? "Loading the schema…" : "No schema chosen yet."}</p>
      )}
      <h3>Settings</h3>
      <dl className="run-facts">
        {rows.map(([k, v]) => <div key={k} className="flow-profile-row"><dt>{k}</dt><dd>{v}</dd></div>)}
      </dl>
      <h3>What will happen</h3>
      <ul className="flow-summary">
        {lines.map((line) => <li key={line}>{line}</li>)}
      </ul>
      {!ready && <p className="muted">Something is still missing: choose what to extract, and keep a document for at least one company.</p>}
      {error && <p className="error-text" role="alert">{error}</p>}
      <button type="button" disabled={busy || !flow.schema_choice} onClick={onStart}>Start extraction</button>
    </div>
  );
}
