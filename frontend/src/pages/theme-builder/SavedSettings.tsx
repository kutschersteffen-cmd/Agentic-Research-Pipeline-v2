import { useState } from "react";
import { Icon } from "../../components/Icon";
import { companiesHref } from "./address";
import { Failure, Field } from "./parts";
import { profileChanged, studyChanged } from "./settingsLogic";
import { loadProfile, openStudy, refOf, saveSettings, settingsQueue, useProfiles, useStudies, useThemeAction, type FullScope, type ThemeState } from "./themeApi";

const STANDARD = "Standard";

/** The two selects above the settings: the study (theme, companies and profile) and the profile (the settings alone). A changed one stands on an extra option that does nothing; its value is its text, so a script reads the same as a person. The controls stay enabled while something is saved, so the keyboard focus stays where it is; a choice is shown at once and goes out when the save is done. */
export function SavedSelects({ theme, scope, disabled, onLoaded, profileToo = true }: { theme: ThemeState; scope: FullScope; disabled: boolean; onLoaded: () => void; profileToo?: boolean }) {
  const ref = refOf(theme);
  const profiles = useProfiles();
  const studies = useStudies();
  const profile = useThemeAction((name: string) => loadProfile(ref, name), onLoaded, settingsQueue(ref));
  const study = useThemeAction((name: string) => openStudy(name), (opened) => {
    onLoaded();
    if (opened.taxonomy_id !== ref.taxonomyId || opened.version !== ref.version) window.location.hash = companiesHref({ taxonomyId: opened.taxonomy_id, version: opened.version });
  }, settingsQueue(ref));
  const profileName = scope.profile ?? STANDARD;
  const profileChange = profileChanged(scope, profiles.data?.find((p) => p.name === profileName));
  const studyChange = studyChanged(scope, studies.data?.find((s) => s.name === scope.study));
  const shownProfile = `${profileName} (changed)`;
  const shownStudy = `${scope.study} (changed)`;
  return (
    <div className="tb-fields">
      <Field label="Study">
        <select aria-label="Study" value={study.isPending ? study.variables : studyChange ? shownStudy : scope.study ?? ""} disabled={disabled} onChange={(e) => e.target.value !== shownStudy && e.target.value && study.mutate(e.target.value)}>
          <option value="" disabled={!!scope.study}>No study</option>
          {studyChange && <option value={shownStudy}>{shownStudy}</option>}
          {(studies.data ?? []).map((s) => <option key={s.name} value={s.name}>{s.name}</option>)}
        </select>
        <small className="muted">Theme, companies and profile. Load it again every quarter.</small>
      </Field>
      {profileToo && <Field label="Profile">
        <select aria-label="Profile" value={profile.isPending ? profile.variables : profileChange ? shownProfile : profileName} disabled={disabled} onChange={(e) => e.target.value !== shownProfile && profile.mutate(e.target.value)}>
          {profileChange && <option value={shownProfile}>{shownProfile}</option>}
          {(profiles.data ?? []).map((p) => <option key={p.name} value={p.name}>{p.name}</option>)}
        </select>
      </Field>}
      <Failure of={profiles.error ?? studies.error ?? profile.error ?? study.error} />
    </div>
  );
}

/** Like the start bar of Argus: what the settings are saved as on the left, and the two buttons that save them under a name.
 * A click on a button asks for the name in place of the text; the buttons stay. A name sent while the settings are saved goes out after that. */
export function SaveBar({ theme, scope, disabled }: { theme: ThemeState; scope: FullScope; disabled: boolean }) {
  const ref = refOf(theme);
  const profiles = useProfiles();
  const studies = useStudies();
  const [asking, setAsking] = useState<"profile" | "study" | null>(null);
  const [name, setName] = useState("");
  const clean = name.trim();
  const taken = ((asking === "study" ? studies.data : profiles.data) ?? []).some((x) => x.name === clean && !("built_in" in x && x.built_in));
  const save = useThemeAction((s: { what: "profile" | "study"; name: string; replace: boolean }) => saveSettings(ref, s.what, s.name, s.replace), () => setAsking(null), settingsQueue(ref));
  const profileName = scope.profile ?? STANDARD;
  const changed = profileChanged(scope, profiles.data?.find((p) => p.name === profileName));
  const ask = (what: "profile" | "study") => { setName(""); save.reset(); setAsking(what); };
  return (
    <div className="tb-savebar">
      {asking ? (
        <form className="tb-actions" aria-label={asking === "study" ? "Save study" : "Save profile"} onSubmit={(e) => { e.preventDefault(); if (clean && !save.isPending) save.mutate({ what: asking, name: clean, replace: taken }); }} onKeyDown={(e) => e.key === "Escape" && setAsking(null)}>
          <label>{asking === "study" ? "Name of the study" : "Name of the profile"}<input autoFocus required maxLength={60} value={name} onChange={(e) => setName(e.target.value)} /></label>
          <button type="submit" disabled={!clean || save.isPending} aria-busy={save.isPending}>{taken ? "Replace" : "Save"}</button>
          <button type="button" className="secondary" onClick={() => setAsking(null)}>Cancel</button>
          {taken && <span className="muted">{asking === "study" ? "A study" : "A profile"} has this name.</span>}
        </form>
      ) : <span className="muted">{changed ? `Changed since the profile "${profileName}".` : `Uses the profile "${profileName}" as saved.`}</span>}
      <div className="tb-actions">
        <button type="button" className="secondary" disabled={disabled || !scope.source_id || save.isPending} aria-expanded={asking === "study"} onClick={() => ask("study")}><Icon name="Save" />Save study</button>
        <button type="button" className="secondary" disabled={disabled || save.isPending} aria-expanded={asking === "profile"} onClick={() => ask("profile")}><Icon name="Save" />Save profile</button>
      </div>
      <Failure of={save.error} />
    </div>
  );
}
