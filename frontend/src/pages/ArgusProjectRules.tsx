import "../styles/argusProjectRules.css";
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { RulesList } from "../components/RulesList";
import { errorDetail } from "../lib/barrier";
import { CHECK_KEYS, PROJECT_IDS, projectApi, projectKeys, rulesChange, type CheckKey, type Project, type ReviewRules, type SchemaRef } from "../lib/argusProjects";
import { useMe } from "../lib/reviewer";
import type { DataPointSchema, FieldDefinition } from "../types";

/** A number typed freely: it is taken once it parses, the text is put back when the box is left. An empty box is `null` where the key may be empty. */
function NumCell({ label, value, nullable, min, max, step, disabled, onChange }: {
  label: string; value: number | null; nullable: boolean; min?: number; max?: number; step?: number; disabled: boolean; onChange: (v: number | null) => void;
}) {
  const shown = value === null ? "" : String(value);
  const [text, setText] = useState(shown);
  useEffect(() => setText(shown), [shown]);
  return (
    <input type="number" aria-label={label} min={min} max={max} step={step ?? "any"} disabled={disabled} value={text}
      onChange={(e) => {
        setText(e.target.value);
        const n = e.target.valueAsNumber;
        if (e.target.value.trim() === "") { if (nullable) onChange(null); } else if (Number.isFinite(n) && (min === undefined || n >= min) && (max === undefined || n <= max)) onChange(n);
      }}
      onBlur={() => setText(shown)} />
  );
}

/** One row per field of the project's schema: the checks, the auto-accept threshold and how many rules it has. */
function FieldsTable({ schema, disabled, onField }: { schema: DataPointSchema; disabled: boolean; onField: (id: string, next: (f: FieldDefinition) => FieldDefinition) => void }) {
  return (
    <div className="wb-scroll" role="region" aria-label="Checks per field" tabIndex={0}>
      <table className="plain-table aprj-rules">
        <thead>
          <tr>
            <th scope="col">Field</th>
            {CHECK_KEYS.map((k) => <th scope="col" key={k.key}>{k.label}</th>)}
            <th scope="col">Never negative</th>
            <th scope="col">Auto-accept (0 to 1)</th>
            <th scope="col">Rules</th>
          </tr>
        </thead>
        <tbody>
          {schema.fields.map((f) => {
            const setCheck = (key: CheckKey, v: number | boolean | null) => onField(f.field_id, (x) => ({ ...x, check_config: { ...x.check_config, [key]: v } as FieldDefinition["check_config"] }));
            return (
              <tr key={f.field_id}>
                <th scope="row">{f.name}{f.unit && <small className="muted"> · {f.unit}</small>}</th>
                {CHECK_KEYS.map((k) => (
                  <td key={k.key}>
                    <NumCell label={`${k.label} for ${f.name}`} value={f.check_config?.[k.key] ?? null} nullable={k.nullable} min={"min" in k ? k.min : undefined}
                      disabled={disabled} onChange={(v) => setCheck(k.key, v)} />
                  </td>
                ))}
                <td>
                  <input type="checkbox" aria-label={`Never negative for ${f.name}`} disabled={disabled} checked={!!f.check_config?.non_negative} onChange={(e) => setCheck("non_negative", e.target.checked)} />
                </td>
                <td>
                  <NumCell label={`Auto-accept from for ${f.name}`} value={f.auto_accept_min ?? 0.9} nullable={false} min={0} max={1} step={0.05} disabled={disabled}
                    onChange={(v) => onField(f.field_id, (x) => ({ ...x, auto_accept_min: v ?? x.auto_accept_min }))} />
                </td>
                <td className="mono">{f.rules?.length ?? 0}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** `Review rules`: the share of automatically accepted values a person still sees, and the fields that are never accepted automatically. */
function ReviewSection({ fields, review, disabled, onChange }: { fields: FieldDefinition[]; review: ReviewRules; disabled: boolean; onChange: (r: ReviewRules) => void }) {
  const picked = review.always_review_fields;
  return (
    <section aria-labelledby="aprj-review-rules">
      <h2 id="aprj-review-rules" className="aprj-sub">Review rules</h2>
      <label className="field-label aprj-sample">
        Sample of automatically accepted values
        <span className="aprj-sample-box">
          <NumCell label="Sample of automatically accepted values" value={review.sample_pct} nullable={false} min={0} max={100} step={1} disabled={disabled} onChange={(v) => onChange({ ...review, sample_pct: v ?? 0 })} />
          <span className="muted">%</span>
        </span>
      </label>
      <h3 className="aprj-sub" id="aprj-always">Fields that are always reviewed</h3>
      <div className="wb-chips" role="group" aria-labelledby="aprj-always">
        {fields.map((f) => (
          <button key={f.field_id} type="button" className="wb-chip-button" aria-pressed={picked.includes(f.field_id)} disabled={disabled}
            onClick={() => onChange({ ...review, always_review_fields: picked.includes(f.field_id) ? picked.filter((x) => x !== f.field_id) : [...picked, f.field_id] })}>{f.name}</button>
        ))}
      </div>
    </section>
  );
}

/** Without a schema of its own: pick a released version and copy it; the copy is the project's, with its own rules. */
function CopySchema({ project, disabled }: { project: Project; disabled: boolean }) {
  const queryClient = useQueryClient();
  const list = useQuery({ queryKey: ["argus", "schemas", "list"], queryFn: () => api.listSchemas(), staleTime: 60_000 });
  const released = useMemo(
    // A released version, not another project's own copy.
    () => (list.data ?? []).filter((s) => s.release_flag && !PROJECT_IDS.some((id) => s.schema_id.startsWith(`${id}__`))).sort((a, b) => a.name.localeCompare(b.name) || a.schema_id.localeCompare(b.schema_id) || b.version - a.version),
    [list.data],
  );
  const [pick, setPick] = useState("");
  const chosen = released.find((s) => `${s.schema_id}@${s.version}` === pick);
  const copy = useMutation({
    mutationFn: (from: SchemaRef) => projectApi.copySchema(project.project_id, from),
    onSuccess: (next) => {
      queryClient.setQueryData(projectKeys.one(project.project_id), next);
      void queryClient.invalidateQueries({ queryKey: projectKeys.all });
    },
  });
  return (
    <section aria-labelledby="aprj-copy">
      <h2 id="aprj-copy" className="aprj-sub">Copy a schema</h2>
      <p className="muted">The project gets its own copy of a released schema. Its rules change only this project.</p>
      <div className="aprj-copy">
        <label className="field-label">
          Released schema version
          <select value={pick} disabled={disabled || list.isPending} onChange={(e) => setPick(e.target.value)}>
            <option value="">Choose a schema</option>
            {released.map((s) => <option key={`${s.schema_id}@${s.version}`} value={`${s.schema_id}@${s.version}`}>{s.name} · version {s.version} · {s.field_count} fields</option>)}
          </select>
        </label>
        <button type="button" className="primary-button" disabled={disabled || !chosen || copy.isPending} onClick={() => chosen && copy.mutate({ schema_id: chosen.schema_id, version: chosen.version })}>Copy schema</button>
      </div>
      {list.isError && <p className="error-text" role="alert">The schemas could not be loaded: {list.error.message}.</p>}
      {list.isSuccess && released.length === 0 && <p className="muted">There is no released schema to copy yet.</p>}
      {copy.isError && <p className="error-text" role="alert">{errorDetail(copy.error)}</p>}
      {disabled && <p className="muted">Only analysts can change a project.</p>}
    </section>
  );
}

/** The rules of the project's own schema, once it has one. */
function OwnRules({ project, schemaRef: ref, disabled }: { project: Project; schemaRef: SchemaRef; disabled: boolean }) {
  const queryClient = useQueryClient();
  const stored = useQuery({ queryKey: ["argus", "projects", project.project_id, "schema", ref.schema_id, ref.version], queryFn: () => api.getSchema(ref.schema_id, ref.version), staleTime: Infinity });
  const [draft, setDraft] = useState<DataPointSchema | null>(null);
  const [review, setReview] = useState<ReviewRules>(project.review);
  const [saved, setSaved] = useState(false);
  // A new stored version (first load, after a save) is the new starting point.
  useEffect(() => { if (stored.data) setDraft(stored.data); }, [stored.data]);
  useEffect(() => setReview(project.review), [project.review]);

  const change = stored.data && draft ? rulesChange(stored.data, draft) : {};
  const rulesDirty = Object.keys(change).length > 0;
  const reviewDirty = JSON.stringify(review) !== JSON.stringify(project.review);
  const save = useMutation({
    mutationFn: async () => {
      let next = project;
      if (rulesDirty) next = await projectApi.saveRules(project.project_id, change);
      if (reviewDirty) next = await projectApi.saveReview(project.project_id, review);
      return next;
    },
    onSuccess: (next) => {
      queryClient.setQueryData(projectKeys.one(project.project_id), next);
      void queryClient.invalidateQueries({ queryKey: projectKeys.all });
      setSaved(true);
    },
    // The first save may have gone through when the second fails: show what the project holds now.
    onError: () => void queryClient.invalidateQueries({ queryKey: projectKeys.one(project.project_id) }),
  });
  const touch = () => setSaved(false);

  if (stored.isError) return <p className="error-text" role="alert">The project's schema could not be loaded: {stored.error.message}.</p>;
  if (!draft) return <p className="muted" role="status">Loading…</p>;
  return (
    <>
      <section aria-labelledby="aprj-own">
        <h2 id="aprj-own" className="aprj-sub">Own schema</h2>
        <p>{draft.name} <span className="mono aprj-version">Rules version {ref.version}</span></p>
        <FieldsTable schema={draft} disabled={disabled} onField={(id, next) => { touch(); setDraft({ ...draft, fields: draft.fields.map((f) => (f.field_id === id ? next(f) : f)) }); }} />
      </section>
      <RulesList schema={draft} waiting={[]} busy={false} disabled={disabled} onChange={(c) => { touch(); setDraft(c.schema); }} />
      <ReviewSection fields={draft.fields} review={review} disabled={disabled} onChange={(r) => { touch(); setReview(r); }} />
      <div className="row-actions aprj-save">
        <button type="button" className="primary-button" disabled={disabled || !(rulesDirty || reviewDirty) || save.isPending} onClick={() => save.mutate()}>Save rules</button>
        {saved && !rulesDirty && !reviewDirty && <span className="muted" role="status">Saved.</span>}
        {disabled && <span className="muted">Only analysts can change a project.</span>}
        {save.isError && <span className="error-text" role="alert">{errorDetail(save.error)}</span>}
      </div>
    </>
  );
}

/** `#/argus/projects/<id>/rules`: the project's own schema with its checks, thresholds and rules, and its review rules. */
export function ArgusProjectRules({ project }: { project: Project }) {
  const canEdit = (useMe()?.role ?? "viewer") !== "viewer";
  return (
    <div className="aprj-body">
      {project.schema_ref ? <OwnRules project={project} schemaRef={project.schema_ref} disabled={!canEdit} /> : <CopySchema project={project} disabled={!canEdit} />}
    </div>
  );
}
