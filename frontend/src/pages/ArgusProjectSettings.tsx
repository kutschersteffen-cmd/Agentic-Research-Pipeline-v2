import { useEffect, useState } from "react";
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { errorDetail } from "../lib/barrier";
import { effectiveSettings } from "../lib/argusProfiles";
import { useAppSettings, type AppSettings } from "../lib/appSettings";
import { DOC_KINDS, SETTING_ROWS, deviates, projectApi, projectKeys, settingText, withSetting, type SettingRow } from "../lib/argusProjects";
import { useMe } from "../lib/reviewer";
import type { ArgusProfileOverrides, ArgusProfileSettings, Project } from "../types";

/** The cell of one setting in the project's column: a control, empty meaning "as the default profile". */
export function SettingControl({ row, value, profile, app, disabled, onChange, label = `${row.label} for this project`, blank }: { app?: AppSettings; row: SettingRow; value: unknown; profile: ArgusProfileSettings; disabled: boolean; onChange: (v: unknown) => void; label?: string; blank?: string }) {
  const same = blank ?? `Standard: ${settingText(row, profile[row.key], app)}`;
  if (row.kind === "choice" || row.kind === "flag") {
    const options: readonly (readonly [string, string])[] = row.kind === "flag" ? [["true", "Yes"], ["false", "No"]] : row.choices!;
    const current = value === null || value === undefined ? "" : String(value);
    return (
      <select aria-label={label} value={current} disabled={disabled}
        onChange={(e) => onChange(e.target.value === "" ? null : row.kind === "flag" ? e.target.value === "true" : e.target.value)}>
        <option value="">{same}</option>
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    );
  }
  if (row.kind === "text") {
    return <input aria-label={label} type="text" placeholder={same} disabled={disabled} value={value === null || value === undefined ? "" : String(value)} onChange={(e) => onChange(e.target.value.trim() || null)} />;
  }
  return <NumberCell label={label} placeholder={same} row={row} value={value as number | null | undefined} disabled={disabled} onChange={onChange} />;
}

/** A number typed freely: it is taken once it is inside the range, and the text is put back when the field is left. */
function NumberCell({ label, placeholder, row, value, disabled, onChange }: { label: string; placeholder: string; row: SettingRow; value: number | null | undefined; disabled: boolean; onChange: (v: number | null) => void }) {
  const shown = value == null ? "" : String(value);
  const [text, setText] = useState(shown);
  useEffect(() => setText(shown), [shown]);
  return (
    <input aria-label={label} type="number" min={row.min} max={row.max} step={row.step} placeholder={placeholder} disabled={disabled} value={text}
      onChange={(e) => {
        setText(e.target.value);
        const n = Number(e.target.value);
        if (e.target.value.trim() === "") onChange(null);
        else if (Number.isFinite(n) && n >= row.min! && n <= row.max!) onChange(n);
      }}
      onBlur={() => setText(shown)} />
  );
}

/** The companies of the project's universe: the registry's search, the chosen ones as a list. */
function CompaniesSection({ ids, disabled, onChange }: { ids: string[]; disabled: boolean; onChange: (ids: string[]) => void }) {
  const [q, setQ] = useState("");
  const hits = useQuery({ queryKey: ["companies", "search", q.trim()], queryFn: () => api.searchCompanies(q.trim()), enabled: q.trim().length >= 2 });
  const names = useQueries({ queries: ids.map((id) => ({ queryKey: ["company", id], queryFn: () => api.getCompany(id), staleTime: Infinity })) });
  const found = (hits.data ?? []).filter((h) => !ids.includes(h.id)).slice(0, 8);
  return (
    <section aria-labelledby="aprj-companies">
      <h2 id="aprj-companies" className="aprj-sub">Companies</h2>
      <p className="muted">{ids.length === 0 ? "No companies yet." : `${ids.length} ${ids.length === 1 ? "company" : "companies"} in this project.`}</p>
      {ids.length > 0 && (
        <ul className="aprj-chosen" aria-label="Chosen companies">
          {ids.map((id, i) => (
            <li key={id}>
              <span>{names[i]?.data?.name ?? id}</span>
              <button type="button" className="btn-ghost" disabled={disabled} aria-label={`Remove ${names[i]?.data?.name ?? id}`} onClick={() => onChange(ids.filter((x) => x !== id))}>Remove</button>
            </li>
          ))}
        </ul>
      )}
      <label className="field-label aprj-search">
        Add a company
        <input type="search" value={q} placeholder="Name, ticker or ISIN" disabled={disabled} onChange={(e) => setQ(e.target.value)} />
      </label>
      {hits.isError && <p className="error-text" role="alert">The search failed: {hits.error.message}.</p>}
      {q.trim().length >= 2 && hits.isSuccess && found.length === 0 && <p className="muted">No other company matches.</p>}
      {found.length > 0 && (
        <ul className="aprj-hits" aria-label="Search results">
          {found.map((h) => (
            <li key={h.id}>
              <span>{h.name}{h.country && <small> · {h.country}</small>}</span>
              <button type="button" className="btn-ghost" disabled={disabled} aria-label={`Add ${h.name}`} onClick={() => { onChange([...ids, h.id]); setQ(""); }}>Add</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** `#/argus/projects/<id>/settings`: the project's companies, document kinds and its deviations from the default profile. */
export function ArgusProjectSettings({ project }: { project: Project }) {
  const queryClient = useQueryClient();
  const canEdit = (useMe()?.role ?? "viewer") !== "viewer";
  const profiles = useQuery({ queryKey: ["argus", "profiles"], queryFn: () => api.listArgusProfiles(), staleTime: 60_000 });
  const profile = profiles.data?.find((p) => p.default) ?? profiles.data?.[0];
  const [universe, setUniverse] = useState(project.universe);
  const [kinds, setKinds] = useState(project.document_kinds);
  const [settings, setSettings] = useState<ArgusProfileOverrides>(project.settings);
  const appSettings = useAppSettings(profile && effectiveSettings(profile.settings, settings));
  const [saved, setSaved] = useState(false);

  const dirty = JSON.stringify([universe, kinds, settings]) !== JSON.stringify([project.universe, project.document_kinds, project.settings]);
  const save = useMutation({
    mutationFn: () => projectApi.patch(project.project_id, { universe, document_kinds: kinds, settings }),
    onSuccess: (next) => {
      queryClient.setQueryData(projectKeys.one(project.project_id), next);
      void queryClient.invalidateQueries({ queryKey: projectKeys.all });
      setSaved(true);
    },
  });
  const edit = <T,>(set: (v: T) => void) => (v: T) => { setSaved(false); set(v); };

  return (
    <div className="aprj-body">
      <CompaniesSection ids={universe} disabled={!canEdit} onChange={edit(setUniverse)} />
      <section aria-labelledby="aprj-kinds">
        <h2 id="aprj-kinds" className="aprj-sub">Document kinds</h2>
        <div className="wb-chips" role="group" aria-label="Document kinds">
          {DOC_KINDS.map(([v, l]) => (
            <button key={v} type="button" className="wb-chip-button" aria-pressed={kinds.includes(v)} disabled={!canEdit}
              onClick={() => edit(setKinds)(kinds.includes(v) ? kinds.filter((k) => k !== v) : [...kinds, v])}>{l}</button>
          ))}
        </div>
      </section>
      <section aria-labelledby="aprj-extraction">
        <h2 id="aprj-extraction" className="aprj-sub">Extraction settings</h2>
        {profiles.isError && <p className="error-text" role="alert">The default profile could not be loaded: {profiles.error.message}.</p>}
        {profile && (
          <div className="wb-scroll" role="region" aria-label="Extraction settings" tabIndex={0}>
            <table className="plain-table aprj-settings">
              <thead>
                <tr><th scope="col">Setting</th><th scope="col" className="aprj-dim">{profile.name}</th><th scope="col">This project</th><th scope="col"><span className="visually-hidden">Reset</span></th></tr>
              </thead>
              <tbody>
                {SETTING_ROWS.map((row) => {
                  const differs = deviates(settings, profile.settings, row.key);
                  return (
                    <tr key={row.key}>
                      <th scope="row">{row.label}</th>
                      <td className="aprj-dim mono">{settingText(row, profile.settings[row.key], appSettings)}</td>
                      <td>
                        <SettingControl row={row} value={settings[row.key]} app={appSettings} profile={profile.settings} disabled={!canEdit}
                          onChange={(v) => edit(setSettings)(withSetting(settings, profile.settings, row.key, v))} />
                        {differs && <span className="aprj-deviates">Deviates</span>}
                      </td>
                      <td>
                        {differs && (
                          <button type="button" className="btn-ghost" disabled={!canEdit}
                            onClick={() => edit(setSettings)(withSetting(settings, profile.settings, row.key, null))}>Reset to standard</button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <div className="row-actions aprj-save">
        <button type="button" className="primary-button" disabled={!canEdit || !dirty || save.isPending} aria-busy={save.isPending} onClick={() => save.mutate()}>Save</button>
        {saved && !dirty && <span className="muted" role="status">Saved.</span>}
        {!canEdit && <span className="muted">Only analysts can change a project.</span>}
        {save.isError && <span className="error-text" role="alert">{errorDetail(save.error)}</span>}
      </div>
    </div>
  );
}
