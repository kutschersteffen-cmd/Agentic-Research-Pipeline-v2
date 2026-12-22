import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { useAppSettings } from "../lib/appSettings";
import { ArgusProfileFields } from "../components/ArgusProfileFields";
import { ArgusProfileTest } from "../components/ArgusProfileTest";
import { ScreenHead } from "../components/ScreenHead";
import { flowHref } from "../lib/argusFlow";
import { errorDetail } from "../lib/barrier";
import { SECTIONS, copyName, usageLine } from "../lib/argusProfiles";
import { useQueryClient } from "@tanstack/react-query";
import { runListQuery } from "../lib/sharedQueries";
import type { ArgusProfile, ArgusProfileSettings, ArgusProfileTemplate, RunManifest, StepSettings } from "../types";

const same = (a: ArgusProfileSettings, b: ArgusProfileSettings) => JSON.stringify(Object.entries(a).sort()) === JSON.stringify(Object.entries(b).sort());

/** #/argus/settings: the named settings profiles that step 3 offers, one of them the default. Opened from an extraction (`?flow=`) it links back to it. */
export function ArgusSettings({ flowId = null }: { flowId?: string | null }) {
  const [profiles, setProfiles] = useState<ArgusProfile[] | null>(null);
  const [runs, setRuns] = useState<RunManifest[]>([]);
  const queryClient = useQueryClient();
  const [modes, setModes] = useState<Record<string, StepSettings> | null>(null);
  const [name, setName] = useState<string | null>(null);
  const [draft, setDraft] = useState<ArgusProfileSettings | null>(null);
  const [templates, setTemplates] = useState<ArgusProfileTemplate[]>([]);
  const [copyAs, setCopyAs] = useState<string | null>(null);
  const [canEdit, setCanEdit] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  const appSettings = useAppSettings(draft);

  const load = useCallback(async (select?: string) => {
    const list = await api.listArgusProfiles();
    setProfiles(list);
    const pick = list.find((p) => p.name === select) ?? list.find((p) => p.default) ?? list[0];
    setName(pick.name);
    setDraft(pick.settings);
  }, []);
  useEffect(() => {
    load().catch((e: Error) => setError(errorDetail(e)));
    api.getExtractionPipeline("custom").then((p) => setModes(p.modes), () => setModes(null)); // the quality presets a quality change fills in
    api.listArgusProfileTemplates().then(setTemplates, () => setTemplates([]));
    api.getMe().then((m) => setCanEdit(m.role !== "viewer"), () => setCanEdit(false));
    queryClient.ensureQueryData(runListQuery).then(setRuns, () => setRuns([])); // the usage counts are a nicety: without runs they read 0
  }, [load, queryClient]);

  const current = profiles?.find((p) => p.name === name);
  const act = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError("");
    setSaved(false);
    try {
      await fn();
    } catch (e) {
      setError(errorDetail(e as Error));
    } finally {
      setBusy(false);
    }
  };
  const choose = (p: ArgusProfile) => {
    setName(p.name);
    setDraft(p.settings);
    setCopyAs(null);
    setError("");
    setSaved(false);
  };

  return (
    <div className="page hub argus-settings-page scr-page scr-flat">
      <ScreenHead
        title="Extraction settings"
        lead="Named sets of settings for an extraction. The Extraction Profile page offers them in a select; the default one is chosen at first."
      />
      {flowId && <p><a href={flowHref(flowId, 3)}>Back to the extraction</a></p>}
      {error && <p className="error-text" role="alert">{error}</p>}
      {profiles === null && !error && <p className="muted">Loading the profiles…</p>}
      {profiles && current && draft && (
        <div className="argus-profiles">
          <section className="card" aria-label="Profiles">
            <h2>Profiles</h2>
            <ul className="argus-profile-list">
              {profiles.map((p) => (
                <li key={p.name}>
                  <button type="button" className="link-button" aria-current={p.name === name ? "true" : undefined} onClick={() => choose(p)}>
                    {p.name}
                  </button>
                  <span className="muted">{usageLine(p, runs)}</span>
                </li>
              ))}
            </ul>
            {templates.length > 0 && (
              <select aria-label="New from template" value="" disabled={busy || !canEdit}
                onChange={(e) => {
                  const t = templates.find((x) => x.name === e.target.value);
                  if (!t) return;
                  const taken = profiles.map((p) => p.name);
                  void act(async () => { const made = await api.createArgusProfile(taken.includes(t.name) ? copyName(t.name, taken) : t.name, t.settings); await load(made.name); });
                }}>
                <option value="">New from template…</option>
                {templates.map((t) => <option key={t.name} value={t.name}>{t.name}</option>)}
              </select>
            )}
          </section>
          <section className="card" aria-label={`Settings of ${current.name}`}>
            <h2>{current.name}</h2>
            <div className="argus-settings-body">
              {SECTIONS.map((s) => (
                <fieldset key={s.title} className="argus-profile-section">
                  <legend>{s.title}</legend>
                  <ArgusProfileFields appSettings={appSettings} modes={modes} value={draft} keys={s.keys} prefix="profile" disabled={busy || !canEdit} onChange={(patch) => { setSaved(false); setDraft({ ...draft, ...patch }); }} />
                </fieldset>
              ))}
            </div>
            <div className="row-actions">
              <button type="button" className="secondary" disabled={busy || !canEdit} onClick={() => setCopyAs(copyName(current.name, profiles.map((p) => p.name)))}>
                Duplicate
              </button>
              <button type="button" className="secondary" disabled={busy || !canEdit || current.default}
                onClick={() => void act(async () => { await api.makeArgusProfileDefault(current.name); await load(current.name); })}>
                Make default
              </button>
              <button type="button" disabled={busy || !canEdit || same(draft, current.settings)}
                onClick={() => void act(async () => { await api.updateArgusProfile(current.name, draft); await load(current.name); setSaved(true); })}>
                Save
              </button>
              <button type="button" className="secondary" disabled={busy || !canEdit || current.default}
                title={current.default ? "Make another profile the default first." : undefined}
                onClick={() => {
                  if (!window.confirm(`Delete the profile ${current.name}? Runs that used it keep their settings.`)) return;
                  void act(async () => { await api.deleteArgusProfile(current.name); await load(); });
                }}>
                Delete
              </button>
              {saved && <span className="muted" role="status">Saved.</span>}
            </div>
            <ArgusProfileTest key={current.name} name={current.name} defaultName={profiles.find((p) => p.default)?.name ?? current.name} disabled={busy || !canEdit} unsaved={!same(draft, current.settings)} />
            {copyAs !== null && (
              <form
                className="row-actions"
                onSubmit={(e) => {
                  e.preventDefault();
                  void act(async () => { const made = await api.createArgusProfile(copyAs.trim(), draft); setCopyAs(null); await load(made.name); });
                }}
              >
                <label className="field-label">
                  Name of the copy
                  <input type="text" value={copyAs} maxLength={60} onChange={(e) => setCopyAs(e.target.value)} />
                </label>
                <button type="submit" disabled={busy || !copyAs.trim() || copyAs.includes("/")}>Create profile</button>
                <button type="button" className="secondary" onClick={() => setCopyAs(null)}>Cancel</button>
              </form>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
