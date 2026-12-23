import { THEME_IDS, type ThemeId, type ThemesForm } from "./engagementList";
import { useThemeNames } from "./standardsApi";

/** The eight themes as boxes; `Individual` asks for its own text. */
export function ThemePick({ value, onChange }: { value: ThemesForm; onChange: (value: ThemesForm) => void }) {
  const names = useThemeNames();
  const toggle = (id: ThemeId) =>
    onChange({ ...value, themes: THEME_IDS.filter((t) => (t === id ? !value.themes.includes(id) : value.themes.includes(t))) });
  return (
    <>
      <fieldset className="dk-themes">
        <legend>Themes</legend>
        {THEME_IDS.map((id) => <label key={id}><input type="checkbox" checked={value.themes.includes(id)} onChange={() => toggle(id)} />{names[id]}</label>)}
      </fieldset>
      {value.themes.includes("individual") && (
        <label className="field-label">Individual theme<input required value={value.individual_theme} onChange={(e) => onChange({ ...value, individual_theme: e.target.value })} /></label>
      )}
    </>
  );
}
