import { useState } from "react";
import {
  ADDON_PRESETS,
  SCHEMA_DATA_TYPES,
  STD_FIELD_GROUPS,
  deriveSchemaStats,
  type CustomKpiDef,
  type FunnelParams,
  type SchemaFieldDef,
  type Step2SchemaConfig,
} from "./themeLabModel";

export interface ThemeLabSchemaPanelProps {
  config: Step2SchemaConfig;
  approvedActivities: number;
  readOnly: boolean;
  selectedFieldId: string | null;
  onSelectField: (fieldId: string) => void;
  onUpdateFunnelParam: <K extends keyof FunnelParams>(key: K, value: FunnelParams[K]) => void;
  onToggleStdField: (id: string, enabled: boolean) => void;
  onToggleGroupFields: (group: SchemaFieldDef["group"], enabled: boolean) => void;
  onUpdateStdField: (id: string, key: "name" | "dataType" | "unit" | "searchQueries", value: string) => void;
  onAddCustomKpi: (kpi: Omit<CustomKpiDef, "id" | "enabled">) => void;
  onUpdateCustomKpi: (id: string, key: keyof CustomKpiDef, value: string | boolean) => void;
  onRemoveCustomKpi: (id: string) => void;
  onToggleAddonPreset: (presetId: string) => void;
}

/** Full editable Step 2 Schema sub-tab (2A Funnel Params, 2B Standard Activity Metrics, 2C Custom KPIs, 2D Add-on Presets). */
export function ThemeLabSchemaPanel({
  config,
  approvedActivities,
  readOnly,
  selectedFieldId,
  onSelectField,
  onUpdateFunnelParam,
  onToggleStdField,
  onToggleGroupFields,
  onUpdateStdField,
  onAddCustomKpi,
  onUpdateCustomKpi,
  onRemoveCustomKpi,
  onToggleAddonPreset,
}: ThemeLabSchemaPanelProps) {
  const [addOpen, setAddOpen] = useState(false);
  const [kpiName, setKpiName] = useState("");
  const [kpiType, setKpiType] = useState<string>("percentage");
  const [kpiUnit, setKpiUnit] = useState("%");
  const [kpiSq, setKpiSq] = useState("");

  const stats = deriveSchemaStats(config, approvedActivities);
  const fp = config.funnelParams;

  function submitKpi(e: React.FormEvent) {
    e.preventDefault();
    if (!kpiName.trim()) return;
    onAddCustomKpi({
      name: kpiName.trim(),
      dataType: kpiType,
      unit: kpiUnit.trim() || "%",
      searchQueries: kpiSq.trim(),
    });
    setKpiName("");
    setKpiSq("");
    setAddOpen(false);
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
      {/* 2A: Funnel & Retrieval Parameters */}
      <section className="tl-pd-sec" style={{ paddingBottom: 16 }}>
        <div className="tl-pd-sec-head">
          <div>
            <h3>Search settings</h3>
            <p className="tl-pd-sec-sub">How ARP finds and checks passages in a filing. The defaults are calibrated; you normally leave them as they are.</p>
          </div>
          <div style={{ display: "flex", gap: 10, fontSize: 12 }}>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
              <input
                type="checkbox"
                checked={fp.multilingual}
                disabled={readOnly}
                onChange={(e) => onUpdateFunnelParam("multilingual", e.target.checked)}
              />
              Multilingual (EN/DE/FR)
            </label>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
              <input
                type="checkbox"
                checked={fp.crossVerify}
                disabled={readOnly}
                onChange={(e) => onUpdateFunnelParam("crossVerify", e.target.checked)}
              />
              Cross-Model Verify
            </label>
          </div>
        </div>
        <div className="tl-pd-param-row">
          <label className="tl-pd-field-col">
            <span className="tl-pd-field-label">Embed Top-K (k1)</span>
            <input
              aria-label="Embed Top-K (k1)"
              type="number"
              className="tl-pd-input"
              value={fp.k1}
              disabled={readOnly}
              onChange={(e) => onUpdateFunnelParam("k1", Number(e.target.value) || 0)}
            />
          </label>
          <label className="tl-pd-field-col">
            <span className="tl-pd-field-label">Rerank Top-K (k2)</span>
            <input
              aria-label="Rerank Top-K (k2)"
              type="number"
              className="tl-pd-input"
              value={fp.k2}
              disabled={readOnly}
              onChange={(e) => onUpdateFunnelParam("k2", Number(e.target.value) || 0)}
            />
          </label>
          <label className="tl-pd-field-col">
            <span className="tl-pd-field-label">Rerank Gate (≥)</span>
            <input
              aria-label="Rerank Gate"
              type="number"
              step="0.1"
              className="tl-pd-input"
              value={fp.tRerank}
              disabled={readOnly}
              onChange={(e) => onUpdateFunnelParam("tRerank", Number(e.target.value) || 0)}
            />
          </label>
          <label className="tl-pd-field-col">
            <span className="tl-pd-field-label">Role-NLI Gate (≥)</span>
            <input
              aria-label="Role-NLI Gate"
              type="number"
              step="0.05"
              className="tl-pd-input"
              value={fp.tEntail}
              disabled={readOnly}
              onChange={(e) => onUpdateFunnelParam("tEntail", Number(e.target.value) || 0)}
            />
          </label>
          <label className="tl-pd-field-col">
            <span className="tl-pd-field-label">Passage (sent.)</span>
            <input
              aria-label="Passage sentences"
              type="number"
              className="tl-pd-input"
              value={fp.passageSentences}
              disabled={readOnly}
              onChange={(e) => onUpdateFunnelParam("passageSentences", Number(e.target.value) || 1)}
            />
          </label>
        </div>
      </section>

      {/* 2B: Standard Activity Metrics */}
      <section className="tl-pd-sec" style={{ paddingBottom: 16 }}>
        <div className="tl-pd-sec-head">
          <div>
            <h3>
              Standard Activity Metrics ({stats.enabledStdCount}/16 × {stats.approvedActs} Approved Activities)
            </h3>
            <p className="tl-pd-sec-sub">Derived per approved ThemeGraph activity. Edit inline or click any row to inspect.</p>
          </div>
          <span className="tl-pd-pill">{stats.enabledStdCount * stats.approvedActs} derived fields</span>
        </div>
        <div className="scroll-box">
          <table className="tl-pd-table" aria-label="Standard Activity Metrics">
            <thead>
              <tr>
                <th style={{ width: 34 }}>On</th>
                <th>Field Name</th>
                <th style={{ width: 120 }}>Data Type</th>
                <th style={{ width: 70 }}>Unit</th>
                <th>Search Queries / Keywords</th>
              </tr>
            </thead>
            <tbody>
              {STD_FIELD_GROUPS.map((grp) => {
                const items = config.stdFields.filter((f) => f.group === grp.id);
                const allOn = items.every((f) => f.enabled);
                return [
                  <tr key={`grp-${grp.id}`} style={{ background: "var(--arp-band)" }}>
                    <td>
                      <input
                        type="checkbox"
                        aria-label={`Toggle all ${grp.label}`}
                        checked={allOn}
                        disabled={readOnly}
                        onChange={(e) => onToggleGroupFields(grp.id, e.target.checked)}
                      />
                    </td>
                    <td colSpan={4} style={{ fontWeight: 600, fontSize: 12 }}>
                      {grp.label}{" "}
                      <span className="muted" style={{ fontWeight: 400, marginLeft: 6 }}>
                        {items.filter((f) => f.enabled).length}/{items.length} active
                      </span>
                    </td>
                  </tr>,
                  ...items.map((f) => (
                    <tr
                      key={f.id}
                      style={{
                        opacity: f.enabled ? 1 : 0.5,
                        background: selectedFieldId === f.id ? "var(--arp-run-wash)" : undefined,
                      }}
                      onClick={() => onSelectField(f.id)}
                    >
                      <td onClick={(e) => e.stopPropagation()}>
                        <input
                          type="checkbox"
                          aria-label={`Enable ${f.name}`}
                          checked={f.enabled}
                          disabled={readOnly}
                          onChange={(e) => onToggleStdField(f.id, e.target.checked)}
                        />
                      </td>
                      <td onClick={(e) => e.stopPropagation()}>
                        <input
                          aria-label={`${f.name} field name`}
                          className="tl-pd-input"
                          value={f.name}
                          disabled={readOnly}
                          onFocus={() => onSelectField(f.id)}
                          onChange={(e) => onUpdateStdField(f.id, "name", e.target.value)}
                        />
                      </td>
                      <td onClick={(e) => e.stopPropagation()}>
                        <select
                          aria-label={`${f.name} data type`}
                          className="tl-pd-select"
                          value={f.dataType}
                          disabled={readOnly}
                          onChange={(e) => onUpdateStdField(f.id, "dataType", e.target.value)}
                        >
                          {SCHEMA_DATA_TYPES.map((dt) => (
                            <option key={dt} value={dt}>
                              {dt}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td onClick={(e) => e.stopPropagation()}>
                        <input
                          aria-label={`${f.name} unit`}
                          className="tl-pd-input"
                          value={f.unit}
                          disabled={readOnly}
                          onChange={(e) => onUpdateStdField(f.id, "unit", e.target.value)}
                        />
                      </td>
                      <td onClick={(e) => e.stopPropagation()}>
                        <input
                          aria-label={`${f.name} search queries`}
                          className="tl-pd-input"
                          value={f.searchQueries}
                          disabled={readOnly}
                          onFocus={() => onSelectField(f.id)}
                          onChange={(e) => onUpdateStdField(f.id, "searchQueries", e.target.value)}
                        />
                      </td>
                    </tr>
                  )),
                ];
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* 2C: Custom Theme KPIs */}
      <section className="tl-pd-sec" style={{ paddingBottom: 16 }}>
        <div className="tl-pd-sec-head">
          <div>
            <h3>Custom Theme KPIs</h3>
            <p className="tl-pd-sec-sub">Extra theme-specific datapoints beyond the 16 standard activity fields.</p>
          </div>
          <button
            type="button"
            className="tl-pd-btn"
            disabled={readOnly}
            onClick={() => setAddOpen((v) => !v)}
          >
            + Add Custom KPI
          </button>
        </div>
        {addOpen && (
          <form onSubmit={submitKpi} style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 10 }}>
            <input
              aria-label="Custom KPI name"
              className="tl-pd-input"
              style={{ flex: 1, minWidth: 160 }}
              placeholder="KPI name (e.g. Electrolyser GW Backlog)…"
              value={kpiName}
              onChange={(e) => setKpiName(e.target.value)}
              required
            />
            <select
              aria-label="Custom KPI data type"
              className="tl-pd-select"
              style={{ width: 120 }}
              value={kpiType}
              onChange={(e) => setKpiType(e.target.value)}
            >
              {SCHEMA_DATA_TYPES.map((dt) => (
                <option key={dt} value={dt}>
                  {dt}
                </option>
              ))}
            </select>
            <input
              aria-label="Custom KPI unit"
              className="tl-pd-input"
              style={{ width: 72 }}
              value={kpiUnit}
              onChange={(e) => setKpiUnit(e.target.value)}
            />
            <input
              aria-label="Custom KPI search queries"
              className="tl-pd-input"
              style={{ flex: 1, minWidth: 140 }}
              placeholder="Search queries…"
              value={kpiSq}
              onChange={(e) => setKpiSq(e.target.value)}
            />
            <button type="submit" className="tl-pd-btn pri">
              Add KPI
            </button>
          </form>
        )}
        <div className="scroll-box">
          <table className="tl-pd-table" aria-label="Custom Theme KPIs">
            <thead>
              <tr>
                <th style={{ width: 34 }}>On</th>
                <th>KPI Name</th>
                <th style={{ width: 110 }}>Type</th>
                <th style={{ width: 64 }}>Unit</th>
                <th>Search Queries</th>
                <th style={{ width: 36 }} />
              </tr>
            </thead>
            <tbody>
              {config.customKpis.length === 0 ? (
                <tr>
                  <td colSpan={6} className="muted" style={{ textAlign: "center", padding: 12 }}>
                    No custom KPIs yet — click &ldquo;+ Add Custom KPI&rdquo; to define theme-specific metrics.
                  </td>
                </tr>
              ) : (
                config.customKpis.map((k) => (
                  <tr key={k.id} onClick={() => onSelectField(k.id)}>
                    <td onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        aria-label={`Enable ${k.name}`}
                        checked={k.enabled}
                        disabled={readOnly}
                        onChange={(e) => onUpdateCustomKpi(k.id, "enabled", e.target.checked)}
                      />
                    </td>
                    <td onClick={(e) => e.stopPropagation()}>
                      <input
                        aria-label={`${k.name} KPI name`}
                        className="tl-pd-input"
                        value={k.name}
                        disabled={readOnly}
                        onChange={(e) => onUpdateCustomKpi(k.id, "name", e.target.value)}
                      />
                    </td>
                    <td>{k.dataType}</td>
                    <td>{k.unit}</td>
                    <td>{k.searchQueries || "—"}</td>
                    <td onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        className="tl-pd-btn"
                        aria-label={`Remove ${k.name}`}
                        disabled={readOnly}
                        onClick={() => onRemoveCustomKpi(k.id)}
                      >
                        ×
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* 2D: Add-on Presets */}
      <section className="tl-pd-sec" style={{ borderBottom: "none", paddingBottom: 0 }}>
        <div className="tl-pd-sec-head">
          <div>
            <h3>Add-on Presets (SchemaRegistry)</h3>
            <p className="tl-pd-sec-sub">Optional released preset schemas to attach alongside the theme schema.</p>
          </div>
          <span className="tl-pd-pill">{stats.presetFieldCount} preset fields</span>
        </div>
        <div className="tl-pd-2col">
          {ADDON_PRESETS.map((p) => {
            const on = config.addonPresets.includes(p.id);
            return (
              <label
                key={p.id}
                className="tl-pd-card"
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "flex-start",
                  gap: 10,
                  cursor: readOnly ? "default" : "pointer",
                  borderColor: on ? "var(--arp-run)" : undefined,
                  background: on ? "var(--arp-run-wash)" : undefined,
                }}
              >
                <div>
                  <div style={{ fontWeight: 600, fontSize: 12.5 }}>
                    {p.name} <span className="muted">({p.fieldCount} fields)</span>
                  </div>
                  <div className="muted" style={{ fontSize: 11.5, marginTop: 2 }}>
                    {p.note}
                  </div>
                </div>
                <input
                  type="checkbox"
                  checked={on}
                  disabled={readOnly}
                  onChange={() => onToggleAddonPreset(p.id)}
                />
              </label>
            );
          })}
        </div>
      </section>
    </div>
  );
}
