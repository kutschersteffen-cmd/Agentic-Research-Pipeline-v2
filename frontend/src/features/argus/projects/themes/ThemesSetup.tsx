import "../../../../styles/argusThemes.css";
import { useQuery } from "@tanstack/react-query";
import { themesQuery } from "../../../../lib/argusProjects";
import type { DataPointSchema, ProjectTheme } from "../../../../types";
import { MAIN, type SetupDraft } from "../setupDraft";
import { takenVersion, taxonomyOf, themeHref } from "./themeData";

const numeric = (schema: DataPointSchema | undefined) => (schema?.fields ?? []).filter((f) => f.data_type === "percentage" || f.data_type === "number");

/** Where the draft holds the theme's own schema; null when someone removed it from the project. */
function schemaKey({ project }: SetupDraft, theme: ProjectTheme): string | null {
  const own = project.setup.sources.find((s) => s.kind === "theme" && s.id === theme.id)?.schema_ref;
  return theme.addon_id ?? (own && own.schema_id !== project.source_schema_ref?.schema_id ? null : MAIN);
}

/** Which number of the theme's own schema Results shows as its revenue share. */
function ShareField({ theme, draft, disabled }: { theme: ProjectTheme; draft: SetupDraft; disabled: boolean }) {
  const { own, editOwn, schemas } = draft;
  const key = schemaKey(draft, theme);
  if (key === null) return <p className="muted">{theme.name} has no revenue share: its schema is not in this project.</p>;
  const { [taxonomyOf(theme)]: chosen = "", ...others } = own.revenue_share_fields;
  return (
    <label className="field-label aprj-add-kind">
      Revenue share of {theme.name}
      <select value={chosen} disabled={disabled} onChange={(e) => editOwn({ revenue_share_fields: e.target.value ? { ...others, [taxonomyOf(theme)]: e.target.value } : others })}>
        <option value="">No field chosen</option>
        {numeric(schemas[key]).map((f) => <option key={f.field_id} value={f.field_id}>{f.name}</option>)}
      </select>
    </label>
  );
}

/** The field Results shows as revenue share per theme, the age at which evidence counts as too old, and the versions that wait. */
export function ThemesSetup({ draft, disabled }: { draft: SetupDraft; disabled: boolean }) {
  const { project, own, editOwn } = draft;
  const themes = useQuery(themesQuery(project.project_id)).data ?? [];
  return (
    <>
      {themes.filter((t) => !t.taken).map((t) => (
        <p key={t.id}><a href={themeHref(project, t)}>{takenVersion(themes, t) ? `${t.name}: version ${t.version} is available` : `New from Theme Lab: ${t.name}`}</a></p>
      ))}
      {themes.filter((t) => t.taken).map((t) => <ShareField key={t.id} theme={t} draft={draft} disabled={disabled} />)}
      <label className="field-label aprj-add-kind">
        Evidence is too old after this many months
        <input type="number" min={1} max={60} step={1} value={own.evidence_months} disabled={disabled} onChange={(e) => editOwn({ evidence_months: Number(e.target.value) })} />
      </label>
    </>
  );
}
