import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { ArgusProfileFields } from "../ArgusProfileFields";
import { NO_OVERRIDES, SECTIONS, effectiveSettings, nextOverrides, pickedProfile, sameOverrides } from "../../lib/argusProfiles";
import type { ArgusFlow as Flow, ArgusProfile, ArgusProfileOverrides, ArgusProfileSettings, StepSettings } from "../../types";

/** "Setup and calibration" on the Profile step of an Argus flow: the same rows and sections as #/argus/settings, on top of the
 * settings preset the run uses. A change is saved on the flow at once, as an override of the preset for this run only. */
export function FlowSetup({ flow, busy, act }: {
  flow: Flow;
  busy: boolean;
  act: (fn: () => Promise<Flow | void>) => void;
}) {
  const id = flow.flow_id;
  const [profiles, setProfiles] = useState<ArgusProfile[] | null>(null);
  const [modes, setModes] = useState<Record<string, StepSettings> | null>(null);
  useEffect(() => {
    api.listArgusProfiles().then(setProfiles, () => undefined);
    api.getExtractionPipeline("custom").then((p) => setModes(p.modes), () => undefined);
  }, []);
  const picked = profiles ? pickedProfile(profiles, flow.settings.profile) : undefined;
  const overrides: ArgusProfileOverrides = flow.settings.overrides ?? NO_OVERRIDES;
  const now = picked ? effectiveSettings(picked.settings, overrides) : null;
  // a typed value lives here until the field is left; choices are saved at once
  const [draft, setDraft] = useState<ArgusProfileSettings | null>(null);
  const nowKey = JSON.stringify(now);
  useEffect(() => setDraft(now), [nowKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const shown = draft ?? now; // the first render, before the effect has copied it
  const save = (name: string, o: ArgusProfileOverrides) => act(() => api.patchArgusFlow(id, { settings: { ...flow.settings, profile: name, overrides: o } }));
  const change = (patch: Partial<ArgusProfileSettings>) => {
    if (!picked) return;
    const next = nextOverrides(picked.settings, overrides, patch);
    if (flow.settings.profile !== picked.name || !sameOverrides(overrides, next)) save(picked.name, next);
  };

  return (
    <section className="flow-setup" aria-label="Setup and calibration">
      <h2>Setup and calibration</h2>
      {!picked || !shown ? (
        <p className="muted" role="status">{profiles === null ? "Loading the settings…" : "No settings profile found."}</p>
      ) : (
        <div className="argus-settings-body">
          <fieldset className="argus-profile-section">
            <legend>THIS RUN</legend>
            <div className="field-label">
              <label htmlFor="fs-profile">Settings preset</label>
              <select id="fs-profile" value={picked.name} disabled={busy} onChange={(e) => save(e.target.value, NO_OVERRIDES)}>
                {profiles!.map((p) => <option key={p.name} value={p.name}>{p.default ? `${p.name} (default)` : p.name}</option>)}
              </select>
              <span className="muted">The set of settings below starts from. A change here applies to this run only.</span>
            </div>
            <div className="field-label">
              <label htmlFor="fs-batch">Speed</label>
              <select id="fs-batch" value={flow.settings.batch ? "batch" : "live"} disabled={busy} onChange={(e) => act(() => api.patchArgusFlow(id, { settings: { ...flow.settings, batch: e.target.value === "batch" } }))}>
                <option value="live">Live</option>
                <option value="batch">Batch (50% cheaper, slower)</option>
              </select>
              <span className="muted">Batch is answered later by the model provider.</span>
            </div>
          </fieldset>
          {SECTIONS.map((s) => (
            <fieldset key={s.title} className="argus-profile-section">
              <legend>{s.title}</legend>
              <ArgusProfileFields
                modes={modes} value={shown} base={picked.settings} keys={s.keys} prefix="flow" disabled={busy}
                onChange={(patch, immediately) => (immediately ? change(patch) : setDraft({ ...shown, ...patch }))}
                onCommit={() => change(shown)}
              />
            </fieldset>
          ))}
        </div>
      )}
      <p className="muted"><a href="#/argus/settings">Edit the presets and the models in Settings</a></p>
    </section>
  );
}
