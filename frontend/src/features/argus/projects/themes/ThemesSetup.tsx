import "../../../../styles/argusThemes.css";
import { useQuery } from "@tanstack/react-query";
import { themesQuery } from "../../../../lib/argusProjects";
import type { DataPointSchema } from "../../../../types";
import { MAIN, type SetupDraft } from "../setupDraft";
import { takenVersion, themeHref } from "./themeData";

const numeric = (schema: DataPointSchema | undefined) => (schema?.fields ?? []).filter((f) => f.data_type === "percentage" || f.data_type === "number");

/** The field Results shows as revenue share, the age at which evidence counts as too old, and the versions that wait. */
export function ThemesSetup({ draft, disabled }: { draft: SetupDraft; disabled: boolean }) {
  const { project, own, editOwn, schemas } = draft;
  const themes = useQuery(themesQuery(project.project_id)).data ?? [];
  // Every theme has a field of this name in its own schema: with more than one schema the option says which.
  const options = [{ key: MAIN, label: "Main schema" }, ...project.addons.map((a) => ({ key: a.addon_id, label: a.label }))]
    .flatMap(({ key, label }) => numeric(schemas[key]).map((f) => ({ id: f.field_id, text: project.addons.length ? `${f.name} (${label})` : f.name })));
  return (
    <>
      {themes.filter((t) => !t.taken).map((t) => (
        <p key={t.id}><a href={themeHref(project, t)}>{takenVersion(themes, t) ? `${t.name}: version ${t.version} is available` : `New from Theme Lab: ${t.name}`}</a></p>
      ))}
      <label className="field-label aprj-add-kind">
        Revenue share
        <select value={own.revenue_share_field ?? ""} disabled={disabled} onChange={(e) => editOwn({ revenue_share_field: e.target.value || null })}>
          <option value="">No field chosen</option>
          {options.map((o) => <option key={o.id} value={o.id}>{o.text}</option>)}
        </select>
      </label>
      <label className="field-label aprj-add-kind">
        Evidence is too old after this many months
        <input type="number" min={1} max={60} step={1} value={own.evidence_months} disabled={disabled} onChange={(e) => editOwn({ evidence_months: Number(e.target.value) })} />
      </label>
    </>
  );
}
