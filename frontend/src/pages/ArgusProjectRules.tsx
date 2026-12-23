import "../styles/argusProjectRules.css";
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { RulesList } from "../components/RulesList";
import { errorDetail } from "../lib/barrier";
import { CHECK_KEYS, MAX_ADDONS, PROJECT_IDS, projectApi, projectKeys, projectResultsQuery, projectsQuery, rulesChange, type CheckKey } from "../lib/argusProjects";
import { useMe } from "../lib/reviewer";
import type { Addon, DataPointSchema, FieldDefinition, Project, ReviewRules, SchemaRef } from "../types";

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
export function FieldsTable({ schema, disabled, region = "Checks per field", onField }: { schema: DataPointSchema; disabled: boolean; region?: string; onField: (id: string, next: (f: FieldDefinition) => FieldDefinition) => void }) {
  return (
    <div className="wb-scroll" role="region" aria-label={region} tabIndex={0}>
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
export function ReviewSection({ fields, review, disabled, onChange }: { fields: FieldDefinition[]; review: ReviewRules; disabled: boolean; onChange: (r: ReviewRules) => void }) {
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

const READY_WORDS = { needs_checks: "Needs checks", ready: "Ready", below_target: "Below target" } as const;

/** `Readiness`: which fields may be accepted without a person, and the switch that sends every value to review until they are. */
function ReadinessSection({ project, review, disabled, onChange }: { project: Project; review: ReviewRules; disabled: boolean; onChange: (r: ReviewRules) => void }) {
  const [addon, setAddon] = useState("");
  const [sector, setSector] = useState("");
  const chosen = project.addons.some((a) => a.addon_id === addon) ? addon : ""; // an add-on that was removed meanwhile falls back to the main schema
  const ready = useQuery({ queryKey: projectKeys.readiness(project.project_id, chosen || undefined), queryFn: () => projectApi.readiness(project.project_id, chosen || undefined), staleTime: 0 });
  const names = useQuery(projectResultsQuery(project.project_id, chosen || undefined)).data?.sectors ?? [];
  const all = ready.data?.fields ?? [];
  const sectors = [...new Set(all.map((f) => f.sector).filter((s): s is string => !!s))];
  const shown = sector ? all.filter((f) => f.sector === sector) : all;
  const { require_ready: _on, ...rest } = review;
  return (
    <section aria-labelledby="aprj-readiness">
      <h2 id="aprj-readiness" className="aprj-sub">Readiness</h2>
      <label className="aprj-switch">
        <input type="checkbox" disabled={disabled} checked={!!review.require_ready} onChange={(e) => onChange(e.target.checked ? { ...rest, require_ready: true } : rest)} />
        Review every value until a field is ready
      </label>
      {project.addons.length > 0 && (
        <label className="field-label aprj-sector">
          Schema
          <select value={chosen} onChange={(e) => { setAddon(e.target.value); setSector(""); }}>
            <option value="">Main schema</option>
            {project.addons.map((a) => <option key={a.addon_id} value={a.addon_id}>{a.label}</option>)}
          </select>
        </label>
      )}
      {ready.isPending && <p className="muted loading" role="status">Loading…</p>}
      {ready.isError && <p className="error-text" role="alert">The readiness could not be loaded: {errorDetail(ready.error)}</p>}
      {ready.data && !all.some((f) => f.decided > 0) && <p className="scr-empty">No decided values yet</p>}
      {ready.data && all.some((f) => f.decided > 0) && (
        <>
          <p>
            {sectors.length > 0 && (
              <select aria-label="Sector" value={sector} onChange={(e) => setSector(e.target.value)}>
                <option value="">All fields</option>
                {sectors.map((s) => <option key={s} value={s}>{names.find((n) => n.id === s)?.name ?? s}</option>)}
              </select>
            )}{" "}
            <span className="muted">{shown.filter((f) => f.status === "ready").length} of {shown.length} fields ready · needs {ready.data.min_decided} decided values and {ready.data.min_right_pct} % approved</span>
          </p>
          <div className="wb-scroll" role="region" aria-label="Readiness per field" tabIndex={0}>
            <table className="plain-table aprj-rules">
              <thead><tr><th scope="col">Field</th><th scope="col">Status</th><th scope="col">Decided</th><th scope="col">Approved</th></tr></thead>
              <tbody>
                {shown.map((f) => (
                  <tr key={f.field_id}>
                    <th scope="row">{f.name}</th>
                    <td>{READY_WORDS[f.status]}</td>
                    <td className="mono">{f.decided}</td>
                    <td className="mono">{f.right_pct === null ? "–" : `${f.right_pct.toFixed(1)} %`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

/** The released schema versions a project may copy: not another project's own copy. */
function useReleased() {
  const list = useQuery({ queryKey: ["argus", "schemas", "list"], queryFn: () => api.listSchemas(), staleTime: 60_000 });
  const projects = useQuery(projectsQuery).data;
  const released = useMemo(
    () => (list.data ?? []).filter((s) => s.release_flag && ![...PROJECT_IDS, ...(projects ?? []).map((p) => p.project_id)].some((id) => s.schema_id.startsWith(`${id}__`))).sort((a, b) => a.name.localeCompare(b.name) || a.schema_id.localeCompare(b.schema_id) || b.version - a.version),
    [list.data, projects],
  );
  return { list, released };
}

function ReleasedSelect({ pick, onPick, disabled }: { pick: string; onPick: (v: string) => void; disabled: boolean }) {
  const { list, released } = useReleased();
  return (
    <>
      <label className="field-label">
        Released schema version
        <select value={pick} disabled={disabled || list.isPending} onChange={(e) => onPick(e.target.value)}>
          <option value="">Choose a schema</option>
          {released.map((s) => <option key={`${s.schema_id}@${s.version}`} value={`${s.schema_id}@${s.version}`}>{s.name} · version {s.version} · {s.field_count} fields</option>)}
        </select>
      </label>
      {list.isError && <p className="error-text" role="alert">The schemas could not be loaded: {list.error.message}.</p>}
      {list.isSuccess && released.length === 0 && <p className="muted">There is no released schema to copy yet.</p>}
    </>
  );
}

/** `schema_id@version` of the select, as a reference. */
const refOf = (pick: string): SchemaRef | null => {
  const at = pick.lastIndexOf("@");
  return at < 0 ? null : { schema_id: pick.slice(0, at), version: Number(pick.slice(at + 1)) };
};

/** Without a schema of its own: pick a released version and copy it; the copy is the project's, with its own rules. */
function CopySchema({ project, disabled }: { project: Project; disabled: boolean }) {
  const queryClient = useQueryClient();
  const [pick, setPick] = useState("");
  const chosen = refOf(pick);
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
        <ReleasedSelect pick={pick} onPick={setPick} disabled={disabled} />
        <button type="button" className="primary-button" disabled={disabled || !chosen || copy.isPending} aria-busy={copy.isPending} onClick={() => chosen && copy.mutate(chosen)}>Copy schema</button>
      </div>
      {copy.isError && <p className="error-text" role="alert">{errorDetail(copy.error)}</p>}
      {disabled && <p className="muted">Only analysts can change a project.</p>}
    </section>
  );
}

/** One add-on's own schema: the same field table as the main schema, saved on its own. */
function AddonRules({ project, addon, disabled }: { project: Project; addon: Addon; disabled: boolean }) {
  const queryClient = useQueryClient();
  const ref = addon.schema_ref;
  const stored = useQuery({ queryKey: ["argus", "projects", project.project_id, "schema", ref.schema_id, ref.version], queryFn: () => api.getSchema(ref.schema_id, ref.version), staleTime: Infinity });
  const [draft, setDraft] = useState<DataPointSchema | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (stored.data) setDraft(stored.data); }, [stored.data]);
  const change = stored.data && draft ? rulesChange(stored.data, draft) : {};
  const dirty = Object.keys(change).length > 0;
  const update = (next: Project) => {
    queryClient.setQueryData(projectKeys.one(project.project_id), next);
    void queryClient.invalidateQueries({ queryKey: projectKeys.all });
  };
  const save = useMutation({ mutationFn: () => projectApi.saveAddonRules(project.project_id, addon.addon_id, change), onSuccess: (next) => { update(next); setSaved(true); } });
  const remove = useMutation({ mutationFn: () => projectApi.removeAddon(project.project_id, addon.addon_id), onSuccess: update });
  return (
    <section aria-labelledby={`aprj-addon-${addon.addon_id}`} className="aprj-addon">
      <h3 id={`aprj-addon-${addon.addon_id}`} className="aprj-sub">{addon.label}</h3>
      {stored.isError && <p className="error-text" role="alert">The add-on's schema could not be loaded: {stored.error.message}.</p>}
      {!draft && !stored.isError && <p className="muted loading" role="status">Loading…</p>}
      {draft && (
        <>
          <p>{draft.name} <span className="mono aprj-version">Rules version {ref.version}</span></p>
          <FieldsTable schema={draft} disabled={disabled} region={`Checks per field, ${addon.label}`} onField={(id, next) => { setSaved(false); setDraft({ ...draft, fields: draft.fields.map((f) => (f.field_id === id ? next(f) : f)) }); }} />
        </>
      )}
      <div className="row-actions aprj-save">
        <button type="button" className="primary-button" disabled={disabled || !dirty || save.isPending} aria-busy={save.isPending} onClick={() => save.mutate()}>Save {addon.label} rules</button>
        <button type="button" className="btn-ghost" disabled={disabled || remove.isPending} aria-busy={remove.isPending} onClick={() => remove.mutate()}>Remove {addon.label}</button>
        {saved && !dirty && <span className="muted" role="status">Saved.</span>}
        {(save.isError || remove.isError) && <span className="error-text" role="alert">{errorDetail((save.error ?? remove.error)!)}</span>}
      </div>
    </section>
  );
}

/** `Add-on schemas`: up to three more copies of released schemas the project owns next to its main one. */
function AddonsSection({ project, disabled }: { project: Project; disabled: boolean }) {
  const queryClient = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [pick, setPick] = useState("");
  const [label, setLabel] = useState("");
  const chosen = refOf(pick);
  const full = project.addons.length >= MAX_ADDONS;
  const add = useMutation({
    mutationFn: (from: SchemaRef) => projectApi.addAddon(project.project_id, label.trim(), from),
    onSuccess: (next) => {
      queryClient.setQueryData(projectKeys.one(project.project_id), next);
      void queryClient.invalidateQueries({ queryKey: projectKeys.all });
      setAdding(false); setPick(""); setLabel("");
    },
  });
  return (
    <section aria-labelledby="aprj-addons">
      <h2 id="aprj-addons" className="aprj-sub">Add-on schemas</h2>
      <p className="muted">A second schema for the same companies, with its own rules, for example the allocation fields of Green Bonds. At most {MAX_ADDONS}.</p>
      {project.addons.map((a) => <AddonRules key={a.addon_id} project={project} addon={a} disabled={disabled} />)}
      {project.addons.length === 0 && <p className="muted">No add-on schemas yet.</p>}
      {adding ? (
        <div className="aprj-copy">
          <ReleasedSelect pick={pick} onPick={setPick} disabled={disabled} />
          <label className="field-label">
            Label
            <input type="text" maxLength={60} value={label} disabled={disabled} onChange={(e) => setLabel(e.target.value)} />
          </label>
          <button type="button" className="primary-button" disabled={disabled || !chosen || !label.trim() || add.isPending} aria-busy={add.isPending} onClick={() => chosen && add.mutate(chosen)}>Confirm</button>
          <button type="button" className="btn-ghost" onClick={() => setAdding(false)}>Cancel</button>
        </div>
      ) : (
        <div className="row-actions">
          <button type="button" className="btn-ghost" disabled={disabled || full} onClick={() => setAdding(true)}>Add schema</button>
          {full && <span className="muted">The project has {MAX_ADDONS} add-on schemas.</span>}
        </div>
      )}
      {add.isError && <p className="error-text" role="alert">{errorDetail(add.error)}</p>}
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
  if (!draft) return <p className="muted loading" role="status">Loading…</p>;
  return (
    <>
      <section aria-labelledby="aprj-own">
        <h2 id="aprj-own" className="aprj-sub">Own schema</h2>
        <p>{draft.name} <span className="mono aprj-version">Rules version {ref.version}</span></p>
        <FieldsTable schema={draft} disabled={disabled} onField={(id, next) => { touch(); setDraft({ ...draft, fields: draft.fields.map((f) => (f.field_id === id ? next(f) : f)) }); }} />
      </section>
      <RulesList schema={draft} disabled={disabled} onChange={(next) => { touch(); setDraft(next); }} />
      <ReviewSection fields={draft.fields} review={review} disabled={disabled} onChange={(r) => { touch(); setReview(r); }} />
      <ReadinessSection project={project} review={review} disabled={disabled} onChange={(r) => { touch(); setReview(r); }} />
      <div className="row-actions aprj-save">
        <button type="button" className="primary-button" disabled={disabled || !(rulesDirty || reviewDirty) || save.isPending} aria-busy={save.isPending} onClick={() => save.mutate()}>Save rules</button>
        {saved && !rulesDirty && !reviewDirty && <span className="muted" role="status">Saved.</span>}
        {disabled && <span className="muted">Only analysts can change a project.</span>}
        {save.isError && <span className="error-text" role="alert">{errorDetail(save.error)}</span>}
      </div>
      <AddonsSection project={project} disabled={disabled} />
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
