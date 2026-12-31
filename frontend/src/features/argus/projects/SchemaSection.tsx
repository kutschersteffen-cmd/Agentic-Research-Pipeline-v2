import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { Question } from "../../../components/ui/Modal";
import { errorDetail } from "../../../lib/barrier";
import { MAX_ADDONS, projectApi, projectHref } from "../../../lib/argusProjects";
import { ReleasedSelect, refOf } from "../../../pages/ArgusProjectRules";
import type { Addon, Project, SchemaRef } from "../../../types";
import { SchemaModal } from "../../transition/workbench/SchemaModal";
import { MAIN, type SetupDraft } from "./setupDraft";
import { Icon } from "../../../components/Icon";

/** Without a schema of its own: pick a released version and copy it; the copy is the project's, with its own rules. */
function CopySchema({ project, disabled, onCopied }: { project: Project; disabled: boolean; onCopied: (p: Project) => void }) {
  const [pick, setPick] = useState("");
  const chosen = refOf(pick);
  const copy = useMutation({ mutationFn: (from: SchemaRef) => projectApi.copySchema(project.project_id, from), onSuccess: onCopied });
  return (
    <>
      <p className="aprj-need">Copy a schema first.</p>
      <p className="muted">The project gets its own copy of a released schema. Its checks change only this project.</p>
      {!disabled && (
        <div className="aprj-copy">
          <ReleasedSelect pick={pick} onPick={setPick} disabled={copy.isPending} />
          <button type="button" className="secondary" disabled={!chosen || copy.isPending} aria-busy={copy.isPending} onClick={() => chosen && copy.mutate(chosen)}><Icon name="Copy" />Copy schema</button>
        </div>
      )}
      {copy.isError && <p className="error-text" role="alert">{errorDetail(copy.error)}</p>}
    </>
  );
}

/** An added schema. Removing it saves at once, so it asks first. */
function AddonRow({ project, addon, fields, disabled, onRemoved }: { project: Project; addon: Addon; fields: number | undefined; disabled: boolean; onRemoved: (p: Project) => void }) {
  const remove = useMutation({ mutationFn: () => projectApi.removeAddon(project.project_id, addon.addon_id), onSuccess: onRemoved });
  const [asking, setAsking] = useState(false);
  return (
    <tr>
      <td>{addon.label}{remove.isError && <span className="error-text" role="alert"> {errorDetail(remove.error)}</span>}</td>
      <td>Version <span className="mono">{addon.schema_ref.version}</span></td>
      <td className="mono">{fields ?? ""}</td>
      <td>{!disabled && <button type="button" className="btn-ghost" aria-label={`Remove ${addon.label}`} disabled={remove.isPending} aria-busy={remove.isPending} onClick={() => setAsking(true)}><Icon name="Remove" />Remove</button>}
        {asking && (
          <Question title={`Remove ${addon.label}?`} onNo={() => setAsking(false)} foot={(
            <>
              <button type="button" className="secondary" onClick={() => setAsking(false)}>Keep</button>
              <button type="button" onClick={() => { setAsking(false); remove.mutate(); }}><Icon name="Remove" />Remove</button>
            </>
          )}>
            <p className="muted">This project no longer runs this schema or shows its values. Its runs stay stored.</p>
          </Question>
        )}
      </td>
    </tr>
  );
}

/** A second schema for the same companies, with its own checks, for example the allocation fields of Green Bonds. */
function AddSchema({ project, onAdded }: { project: Project; onAdded: (p: Project) => void }) {
  const [adding, setAdding] = useState(false);
  const [pick, setPick] = useState("");
  const [label, setLabel] = useState("");
  const chosen = refOf(pick);
  const add = useMutation({
    mutationFn: (from: SchemaRef) => projectApi.addAddon(project.project_id, label.trim(), from),
    onSuccess: (next) => { onAdded(next); setAdding(false); setPick(""); setLabel(""); },
  });
  if (project.addons.length >= MAX_ADDONS) return <p className="muted">The project has {MAX_ADDONS} add-on schemas, the most it can hold.</p>;
  if (!adding) return <p><button type="button" className="btn-ghost" onClick={() => setAdding(true)}><Icon name="Add" />Add schema</button></p>;
  return (
    <>
      <div className="aprj-copy">
        <ReleasedSelect pick={pick} onPick={setPick} disabled={add.isPending} />
        <label className="field-label">
          Label
          <input type="text" maxLength={60} value={label} onChange={(e) => setLabel(e.target.value)} />
        </label>
        <button type="button" className="secondary" disabled={!chosen || !label.trim() || add.isPending} aria-busy={add.isPending} onClick={() => chosen && add.mutate(chosen)}><Icon name="Approve" />Confirm</button>
        <button type="button" className="btn-ghost" onClick={() => setAdding(false)}>Cancel</button>
      </div>
      {add.isError && <p className="error-text" role="alert">{errorDetail(add.error)}</p>}
    </>
  );
}

/** The project's own schema in a window. The project reads by the version it has until someone takes the newer one. */
function OwnSchema({ project, disabled, onMoved }: { project: Project; disabled: boolean; onMoved: (p: Project) => void }) {
  const [open, setOpen] = useState(false);
  const { schema_id, version } = project.schema_ref!;
  const queryClient = useQueryClient();
  const { data } = useQuery({ queryKey: ["schema-overview"], queryFn: () => api.schemasOverview() });
  const newest = data?.find((s) => s.schema_id === schema_id)?.latest_released_version ?? 0;
  const move = useMutation({ mutationFn: () => projectApi.useSchemaVersion(project.project_id, newest), onSuccess: onMoved });
  return (
    <>
      <button type="button" className="link-button" onClick={() => setOpen(true)}>Open this schema</button>
      {newest > version && <button type="button" className="link-button" disabled={disabled || move.isPending} onClick={() => move.mutate()}>Use version {newest}</button>}
      {move.isError && <p className="error-text" role="alert">{errorDetail(move.error)}</p>}
      {open && <SchemaModal schemaId={schema_id} onClose={() => { setOpen(false); void queryClient.invalidateQueries({ queryKey: ["schema-overview"] }); }} />}
    </>
  );
}

/** The project's own copies: the main schema first, then its add-ons. */
export function SchemaSection({ draft, disabled }: { draft: SetupDraft; disabled: boolean }) {
  const { project, schemas, replace } = draft;
  if (!project.schema_ref) return <CopySchema project={project} disabled={disabled} onCopied={replace} />;
  const main = schemas[MAIN];
  return (
    <>
      <table className="plain-table">
        <thead><tr><th scope="col">Schema</th><th scope="col">Version</th><th scope="col">Fields</th><th scope="col"><span className="visually-hidden">Action</span></th></tr></thead>
        <tbody>
          <tr>
            <td>{main?.name ?? "Main schema"}</td>
            <td>Version <span className="mono">{project.schema_ref.version}</span></td>
            <td className="mono">{main?.fields.length ?? ""}</td>
            <td><div className="aprj-schema-links">
              <OwnSchema project={project} disabled={disabled} onMoved={replace} />
              {project.source_schema_ref && <a href={projectHref(project.project_id, "setup/schema")}>Compare with Design Studio</a>}
            </div></td>
          </tr>
          {project.addons.map((a) => <AddonRow key={a.addon_id} project={project} addon={a} fields={schemas[a.addon_id]?.fields.length} disabled={disabled} onRemoved={replace} />)}
        </tbody>
      </table>
      {!disabled && <AddSchema project={project} onAdded={replace} />}
    </>
  );
}
