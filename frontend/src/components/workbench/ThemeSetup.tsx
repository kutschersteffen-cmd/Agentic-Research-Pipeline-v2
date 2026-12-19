import { toggledList } from "../../lib/toggledList";
import { ROLES, SOURCES, type SetupValues } from "../../lib/themeSetup";

interface Props {
  values: SetupValues;
  onChange: (patch: Partial<SetupValues>) => void;
  version?: number;
  synced?: boolean;
  conflict?: string | null;
  onReload?: () => void;
}

/** The panel's Setup tab of New theme (spec research-workbench, slice 6; unified Slice 2): authoritative sources,
 * theme graph toggle, value-chain roles/depth, and workspace optimistic-lock sync status. */
export function ThemeSetup({ values, onChange, version = 0, synced = false, conflict = null, onReload }: Props) {
  return (
    <div className="tl-setup">
      {conflict && (
        <div className="error-text" role="alert">
          <p>{conflict}</p>
          {onReload && (
            <button type="button" onClick={onReload}>
              Reload latest
            </button>
          )}
        </div>
      )}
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
      <p className="muted">
        {synced ? `Synced · workspace v${version}` : "Local draft until saved to workspace."}
      </p>
    </div>
  );
}
