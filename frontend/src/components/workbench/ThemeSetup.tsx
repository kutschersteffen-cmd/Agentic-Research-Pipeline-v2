import { toggledList } from "../../lib/toggledList";
import { ROLES, SOURCES, type SetupValues } from "../../lib/themeSetup";

interface Props {
  values: SetupValues;
  onChange: (patch: Partial<SetupValues>) => void;
  version?: number;
  synced?: boolean;
  conflict?: string | null;
  onReload?: () => void;
  hasGraph?: boolean;
}

/** The panel's Setup tab of New theme (spec research-workbench, slice 6; unified Proposal D): Live Theme Summary,
 * authoritative sources, theme graph toggle, value-chain roles/depth, and workspace optimistic-lock sync status. */
export function ThemeSetup({
  values,
  onChange,
  version = 0,
  synced = false,
  conflict = null,
  onReload,
  hasGraph = false,
}: Props) {
  const mcapText =
    values.market_cap_min_usd_m != null || values.market_cap_max_usd_m != null
      ? `${values.market_cap_min_usd_m ?? 0} – ${values.market_cap_max_usd_m ?? "∞"} $M`
      : "No limit";
  const hasGraphRule = values.data_rules.some((r) => r.operator === "granular_graph_screen" && r.enabled !== false);
  const rulesSummary =
    values.data_rules.length > 0
      ? `${values.data_rules.length} active${hasGraphRule && !hasGraph ? " · Pending Step 2" : ""}`
      : "Default graph screen";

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
      <section className="tl-live-summary" aria-label="Live theme summary">
        <p className="tl-live-summary-title">Live theme summary</p>
        <ul className="tl-summary-list">
          <li>
            <span>
              <i className="tl-summary-dot" data-state={values.universe_source_id ? "active" : "idle"} aria-hidden="true" />
              Universe
            </span>
            <span className="mono">{values.universe_source_id ?? "Unselected"}</span>
          </li>
          <li>
            <span>
              <i className="tl-summary-dot" data-state={values.regions_excluded.length ? "active" : "idle"} aria-hidden="true" />
              Regions excluded
            </span>
            <span className="mono">{values.regions_excluded.length}</span>
          </li>
          <li>
            <span>
              <i className="tl-summary-dot" data-state={values.sectors_excluded.length ? "active" : "idle"} aria-hidden="true" />
              Sectors excluded
            </span>
            <span className="mono">{values.sectors_excluded.length}</span>
          </li>
          <li>
            <span>
              <i className="tl-summary-dot" data-state={mcapText !== "No limit" ? "active" : "idle"} aria-hidden="true" />
              Market cap
            </span>
            <span className="mono">{mcapText}</span>
          </li>
          <li>
            <span>
              <i className="tl-summary-dot" data-state={hasGraphRule && !hasGraph ? "pending" : "active"} aria-hidden="true" />
              Data rules ($0)
            </span>
            <span className="mono">{rulesSummary}</span>
          </li>
        </ul>
      </section>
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
