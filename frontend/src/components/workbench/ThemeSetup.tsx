import { toggledList } from "../../lib/toggledList";
import { ROLES, SOURCES, type SetupValues } from "../../lib/themeSetup";

/** The panel's Setup tab of New theme (spec research-workbench, slice 6): which authoritative sources to draw on, the theme graph, the
 * roles and depth of the value chain. */
export function ThemeSetup({ values, onChange }: { values: SetupValues; onChange: (patch: Partial<SetupValues>) => void }) {
  return (
    <div className="tl-setup">
      <fieldset>
        <legend>Authoritative sources</legend>
        {SOURCES.map((s) => (
          <label key={s} className="checkbox-label">
            <input type="checkbox" checked={values.sources.includes(s)} onChange={() => onChange({ sources: toggledList(values.sources, s) })} />
            {s}
          </label>
        ))}
      </fieldset>
      <label className="checkbox-label">
        <input type="checkbox" role="switch" checked={values.graph} onChange={(e) => onChange({ graph: e.target.checked })} />
        Theme graph
      </label>
      <fieldset>
        <legend>Value chain</legend>
        {ROLES.map((r) => (
          <label key={r} className="checkbox-label">
            <input type="checkbox" checked={values.roles.includes(r)} onChange={() => onChange({ roles: toggledList(values.roles, r) })} />
            {r}
          </label>
        ))}
        <label className="field-label">
          Depth
          <select value={values.depth} onChange={(e) => onChange({ depth: Number(e.target.value) })}>
            {[1, 2, 3].map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
        </label>
      </fieldset>
      <p className="muted">Kept on this device for now: the draft has no field for these yet.</p>
    </div>
  );
}
