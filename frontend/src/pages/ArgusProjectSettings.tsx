import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { effectiveSettings } from "../lib/argusProfiles";
import { useAppSettings, type AppSettings } from "../lib/appSettings";
import { SETTING_ROWS, deviates, settingText, withSetting, type SettingRow } from "../lib/argusProjects";
import type { ArgusProfileOverrides, ArgusProfileSettings } from "../types";
import { LoadError } from "../components/LoadError";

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

/** The project's deviations from the default profile, one row per setting. */
export function SettingsTable({ settings, disabled, onChange }: { settings: ArgusProfileOverrides; disabled: boolean; onChange: (next: ArgusProfileOverrides) => void }) {
  const profiles = useQuery({ queryKey: ["argus", "profiles"], queryFn: () => api.listArgusProfiles(), staleTime: 60_000 });
  const profile = profiles.data?.find((p) => p.default) ?? profiles.data?.[0];
  const appSettings = useAppSettings(profile && effectiveSettings(profile.settings, settings));
  if (profiles.isError) return <LoadError what="The default profile" error={profiles.error} />;
  if (!profile) return <p className="muted loading" role="status">Loading…</p>;
  return (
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
                  <SettingControl row={row} label={row.label} value={settings[row.key]} app={appSettings} profile={profile.settings} disabled={disabled}
                    onChange={(v) => onChange(withSetting(settings, profile.settings, row.key, v))} />
                  {differs && <span className="aprj-deviates">Deviates</span>}
                </td>
                <td>
                  {differs && !disabled && (
                    <button type="button" className="btn-ghost" onClick={() => onChange(withSetting(settings, profile.settings, row.key, null))}>Reset to standard</button>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
