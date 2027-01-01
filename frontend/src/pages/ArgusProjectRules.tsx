import "../styles/argusProjectRules.css";
import { useEffect, useMemo, useState } from "react";
import { queryOptions, useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { RulesList } from "../components/RulesList";
import { SearchList } from "../features/argus/projects/SearchList";
import { useCanEdit } from "../features/argus/projects/useCanEdit";
import { CHECK_KEYS, projectApi, projectKeys, projectResultsQuery, type CheckKey } from "../lib/argusProjects";
import type { DataPointSchema, FieldDefinition, Project, ReviewRules, SchemaRef } from "../types";
import { LoadError } from "../components/LoadError";
import { GAP } from "../lib/gap";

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
function FieldsTable({ fields, disabled, onField }: { fields: FieldDefinition[]; disabled: boolean; onField: (id: string, next: (f: FieldDefinition) => FieldDefinition) => void }) {
  return (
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
          {fields.map((f) => {
            const setCheck = (key: CheckKey, v: number | boolean | null) => onField(f.field_id, (x) => ({ ...x, check_config: { ...x.check_config, [key]: v } as FieldDefinition["check_config"] }));
            return (
              <tr key={f.field_id}>
                <th scope="row">{f.name}{f.unit && <small className="muted">, {f.unit}</small>}</th>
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
  );
}

/** The checks per field and the rules of one schema: the project's, an add-on's (`label`) or the workbench's candidate. */
export function SchemaChecks({ label, schema, disabled, onChange }: { label?: string; schema: DataPointSchema; disabled: boolean; onChange: (next: DataPointSchema) => void }) {
  return (
    <div className="aprj-checks">
      {label && <h3 className="aprj-sub">{label}</h3>}
      <SearchList label={label ? `Checks per field, ${label}` : "Checks per field"} items={schema.fields} text={(f) => f.name}>
        {(shown) => <FieldsTable fields={shown} disabled={disabled} onField={(id, next) => onChange({ ...schema, fields: schema.fields.map((f) => (f.field_id === id ? next(f) : f)) })} />}
      </SearchList>
      <RulesList schema={schema} disabled={disabled} viewOnly={!useCanEdit()} onChange={onChange} />
    </div>
  );
}

/** Things to pick by their name, each a button that stays pressed. */
export function PickChips({ label, items, picked, disabled, onToggle }: { label: string; items: { id: string; name: string }[]; picked: string[]; disabled: boolean; onToggle: (id: string) => void }) {
  return (
    <SearchList label={label} items={items} text={(i) => i.name}>{(shown) => (
      <div className="chips" role="group" aria-label={label}>
        {shown.map((i) => <button key={i.id} type="button" aria-pressed={picked.includes(i.id)} disabled={disabled} onClick={() => onToggle(i.id)}>{i.name}</button>)}
      </div>
    )}</SearchList>
  );
}

const toggled = (ids: string[], id: string) => (ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]);

/** The fields that never pass without a person. */
export function AlwaysReviewed({ fields, picked, disabled, onChange }: { fields: { field_id: string; name: string }[]; picked: string[]; disabled: boolean; onChange: (ids: string[]) => void }) {
  return <PickChips label="Fields that are always reviewed" items={fields.map((f) => ({ id: f.field_id, name: f.name }))} picked={picked} disabled={disabled} onToggle={(id) => onChange(toggled(picked, id))} />;
}

/** The review rules: the share of automatically accepted values a person still sees, and the fields that are never accepted automatically. */
export function ReviewSection({ fields, review, disabled, onChange }: { fields: FieldDefinition[]; review: ReviewRules; disabled: boolean; onChange: (r: ReviewRules) => void }) {
  return (
    <div>
      <label className="field-label aprj-sample">
        Sample of automatically accepted values
        <span className="aprj-sample-box">
          <NumCell label="Sample of automatically accepted values" value={review.sample_pct} nullable={false} min={0} max={100} step={1} disabled={disabled} onChange={(v) => onChange({ ...review, sample_pct: v ?? 0 })} />
          <span className="muted">%</span>
        </span>
      </label>
      <h3 className="aprj-sub">Fields that are always reviewed</h3>
      <AlwaysReviewed fields={fields} picked={review.always_review_fields} disabled={disabled} onChange={(ids) => onChange({ ...review, always_review_fields: ids })} />
    </div>
  );
}

const READY_WORDS = { needs_checks: "Needs checks", ready: "Ready", below_target: "Below target" } as const;

/** `Readiness`: which fields may be accepted without a person, and the switch that sends every value to review until they are. */
export function ReadinessSection({ project, review, disabled, onChange }: { project: Project; review: ReviewRules; disabled: boolean; onChange: (r: ReviewRules) => void }) {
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
      <h3 id="aprj-readiness" className="aprj-sub">Readiness</h3>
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
      {ready.isError && <LoadError what="The readiness" error={ready.error} />}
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
            <span className="muted">{shown.filter((f) => f.status === "ready").length} of {shown.length} fields ready{GAP}needs {ready.data.min_decided} decided values and {ready.data.min_right_pct} % approved</span>
          </p>
          <SearchList label="Readiness per field" items={shown} text={(f) => f.name}>{(rows) => (
            <table className="plain-table aprj-rules">
              <thead><tr><th scope="col">Field</th><th scope="col">Status</th><th scope="col">Decided</th><th scope="col">Approved</th></tr></thead>
              <tbody>
                {rows.map((f) => (
                  <tr key={f.field_id}>
                    <th scope="row">{f.name}</th>
                    <td>{READY_WORDS[f.status]}</td>
                    <td className="mono">{f.decided}</td>
                    <td className="mono">{f.right_pct === null ? "–" : `${f.right_pct.toFixed(1)} %`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}</SearchList>
        </>
      )}
    </section>
  );
}

export const schemaListQuery = queryOptions({ queryKey: ["argus", "schemas", "list"], queryFn: () => api.listSchemas(), staleTime: 60_000 });

const SETUP_GROUPS = [["standard", "Standard"], ["own", "Own"]] as const;

/** The schemas a project may copy, each in its newest released version: the standard ones in the order the server gives them, a person's own by name. */
function useReleased() {
  const list = useQuery(schemaListQuery);
  const released = useMemo(() => {
    const open = (list.data ?? []).filter((s) => s.release_flag && s.setup);
    const newest = open.filter((s) => !open.some((o) => o.schema_id === s.schema_id && o.version > s.version));
    return [...newest.filter((s) => s.setup === "standard"), ...newest.filter((s) => s.setup === "own").sort((a, b) => a.name.localeCompare(b.name) || a.schema_id.localeCompare(b.schema_id))];
  }, [list.data]);
  return { list, released };
}

export function ReleasedSelect({ pick, onPick, disabled }: { pick: string; onPick: (v: string) => void; disabled: boolean }) {
  const { list, released } = useReleased();
  const about = released.find((s) => `${s.schema_id}@${s.version}` === pick)?.description;
  return (
    <>
      <label className="field-label">
        Released schema version
        <select value={pick} disabled={disabled || list.isPending} onChange={(e) => onPick(e.target.value)}>
          <option value="">Choose a schema</option>
          {SETUP_GROUPS.map(([group, label]) => {
            const shown = released.filter((s) => s.setup === group);
            return shown.length > 0 && (
              <optgroup key={group} label={label}>
                {shown.map((s) => <option key={s.schema_id} value={`${s.schema_id}@${s.version}`}>{s.name}, version {s.version}, {s.field_count} fields</option>)}
              </optgroup>
            );
          })}
        </select>
      </label>
      {list.isError && <LoadError what="The schemas" error={list.error} />}
      {list.isSuccess && released.length === 0 && <p className="muted">There is no released schema to copy yet.</p>}
      {about && <p className="muted aprj-about">{about}</p>}
    </>
  );
}

/** `schema_id@version` of the select, as a reference. */
export const refOf = (pick: string): SchemaRef | null => {
  const at = pick.lastIndexOf("@");
  return at < 0 ? null : { schema_id: pick.slice(0, at), version: Number(pick.slice(at + 1)) };
};
