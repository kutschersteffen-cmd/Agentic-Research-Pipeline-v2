import { useEffect, useState } from "react";
import { typedApi, unwrap } from "../api/typedClient";
import type { components } from "../api/schema.gen";
import { errorDetail } from "../lib/themeLayers";
import { toggledList } from "../lib/toggledList";

const REGIONS = ["North America", "Europe", "APAC Developed", "EM / RoW"] as const;
const SECTORS = [
  "Industrials",
  "Utilities",
  "Energy",
  "Materials",
  "Information Technology",
  "Financials",
  "Health Care",
  "Consumer Staples",
] as const;

const STANDARD_FIELDS: Array<{ id: string; label: string }> = [
  { id: "revenue_usd_m", label: "Revenue ($M)" },
  { id: "rd_pct_rev", label: "R&D % of Revenue" },
  { id: "capex_pct_rev", label: "CapEx % of Revenue" },
  { id: "ebitda_margin_pct", label: "EBITDA Margin %" },
  { id: "debt_to_ebitda", label: "Net Debt / EBITDA" },
  { id: "coal_rev_pct", label: "Thermal Coal Revenue %" },
];

type DataRuleRecord = components["schemas"]["DataRule"];
type CascadeResult = components["schemas"]["PreFilterCascadeResult"];
type UniverseSource = components["schemas"]["UniverseSourceEntry"];
type CascadeCompany = components["schemas"]["CascadeCompany"];

interface Props {
  taxonomyId: string;
  hasGraph: boolean;
  graphDirty?: boolean;
  themeGraphCodes?: string[];
  sampleCompanies?: CascadeCompany[];
  universeSourceId: string | null;
  regionsExcluded: string[];
  sectorsExcluded: string[];
  marketCapMinUsdM: number | null;
  marketCapMaxUsdM: number | null;
  dataRules: DataRuleRecord[];
  onChange: (patch: {
    universe_source_id?: string | null;
    regions_excluded?: string[];
    sectors_excluded?: string[];
    market_cap_min_usd_m?: number | null;
    market_cap_max_usd_m?: number | null;
    data_rules?: Record<string, unknown>[];
  }) => void;
}

const DEFAULT_GRAPH_RULE: DataRuleRecord = {
  rule_id: "r_granular_graph",
  label: "Granular Activity vs. ThemeGraph",
  field: "granular_activity",
  operator: "granular_graph_screen",
  value: null,
  keep_missing: true,
  enabled: true,
  coverage_mode: "rev_capex_100",
};

/** Step 1 Pre-Filter & Standardized Company Data Rules ($0) panel (AC-29, AC-30, AC-31). */
export function PreFilterCascadePanel({
  taxonomyId,
  hasGraph,
  graphDirty = false,
  themeGraphCodes = [],
  sampleCompanies = [],
  universeSourceId,
  regionsExcluded,
  sectorsExcluded,
  marketCapMinUsdM,
  marketCapMaxUsdM,
  dataRules,
  onChange,
}: Props) {
  const [sources, setSources] = useState<UniverseSource[]>([]);
  const [rules, setRules] = useState<DataRuleRecord[]>(
    dataRules.length > 0 ? dataRules : [DEFAULT_GRAPH_RULE],
  );
  const [newField, setNewField] = useState<string>(STANDARD_FIELDS[0].id);
  const [newOp, setNewOp] = useState<"gte" | "lte" | "gt" | "lt">("gte");
  const [newValue, setNewValue] = useState<string>("10");
  const [keepMissing, setKeepMissing] = useState<boolean>(true);
  const [cascade, setCascade] = useState<CascadeResult | null>(null);
  const [busy, setBusy] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const res = await typedApi.GET("/api/rd-lab/universe-sources");
        if (active && res.data) setSources(res.data.sources);
      } catch {
        /* offline or stubbed test harness */
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  function commitRules(next: DataRuleRecord[]) {
    setRules(next);
    onChange({ data_rules: next as unknown as Record<string, unknown>[] });
  }

  function addRule() {
    const fieldMeta = STANDARD_FIELDS.find((f) => f.id === newField);
    const parsed = Number(newValue);
    if (Number.isNaN(parsed)) return;
    const rule: DataRuleRecord = {
      rule_id: `r_${newField}_${rules.length + 1}`,
      label: `${fieldMeta?.label ?? newField} ${newOp} ${parsed}`,
      field: newField,
      operator: newOp,
      value: parsed,
      keep_missing: keepMissing,
      enabled: true,
      coverage_mode: "rev_capex_100",
    };
    commitRules([...rules, rule]);
  }

  function removeRule(ruleId: string) {
    commitRules(rules.filter((r) => r.rule_id !== ruleId));
  }

  function updateCoverageMode(ruleId: string, mode: "rev_capex_100" | "rev_100" | "rev_capex_95") {
    commitRules(rules.map((r) => (r.rule_id === ruleId ? { ...r, coverage_mode: mode } : r)));
  }

  async function evaluateCascade() {
    setBusy(true);
    setError(null);
    try {
      const data = unwrap(
        await typedApi.POST("/api/rd-lab/workspaces/{taxonomy_id}/prefilter-cascade", {
          params: { path: { taxonomy_id: taxonomyId } },
          body: {
            companies: sampleCompanies,
            regions_excluded: regionsExcluded,
            sectors_excluded: sectorsExcluded,
            market_cap_min_usd_m: marketCapMinUsdM,
            market_cap_max_usd_m: marketCapMaxUsdM,
            data_rules: rules,
            has_graph: hasGraph,
            graph_dirty: graphDirty,
            theme_graph_codes: themeGraphCodes,
          },
        }),
      );
      setCascade(data);
    } catch (err) {
      setError(errorDetail(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="Universe and pre-filters">
      <h3>Universe & pre-filters ($0)</h3>

      <label className="field-label">
        Base index or portfolio
        <select
          aria-label="Base index or portfolio"
          value={universeSourceId ?? ""}
          onChange={(e) => onChange({ universe_source_id: e.target.value || null })}
        >
          <option value="">Select stored index, portfolio, or saved universe…</option>
          {sources.map((s) => (
            <option key={s.source_id} value={s.source_id}>
              {s.name}
              {s.company_count != null ? ` (${s.company_count})` : ""}
              {s.as_of ? ` · ${s.as_of}` : ""}
            </option>
          ))}
        </select>
      </label>

      <div role="group" aria-label="Regions">
        <p className="tl-field-head">Regions (click to exclude)</p>
        <div className="tl-excl-grid">
          {REGIONS.map((region) => {
            const excluded = regionsExcluded.includes(region);
            return (
              <button
                key={region}
                type="button"
                className="tl-excl-btn"
                aria-pressed={excluded}
                onClick={() => onChange({ regions_excluded: toggledList(regionsExcluded, region) })}
              >
                {region}
              </button>
            );
          })}
        </div>
      </div>

      <div role="group" aria-label="GICS sectors">
        <p className="tl-field-head">GICS sectors (click to exclude)</p>
        <div className="tl-excl-grid">
          {SECTORS.map((sector) => {
            const excluded = sectorsExcluded.includes(sector);
            return (
              <button
                key={sector}
                type="button"
                className="tl-excl-btn"
                aria-pressed={excluded}
                onClick={() => onChange({ sectors_excluded: toggledList(sectorsExcluded, sector) })}
              >
                {sector}
              </button>
            );
          })}
        </div>
      </div>

      <div className="tl-mcap-row">
        <label className="field-label">
          Min market cap ($M)
          <input
            type="number"
            min={0}
            value={marketCapMinUsdM ?? ""}
            onChange={(e) =>
              onChange({ market_cap_min_usd_m: e.target.value.trim() ? Number(e.target.value) : null })
            }
          />
        </label>
        <label className="field-label">
          Max market cap ($M)
          <input
            type="number"
            min={0}
            value={marketCapMaxUsdM ?? ""}
            onChange={(e) =>
              onChange({ market_cap_max_usd_m: e.target.value.trim() ? Number(e.target.value) : null })
            }
          />
        </label>
      </div>

      <div>
        <h4>Standardized company data rules ($0)</h4>
        <ul className="tl-rules-list" aria-label="Active data rules">
          {rules.map((rule) => (
            <li key={rule.rule_id}>
              <span>{rule.label}</span>
              {rule.operator === "granular_graph_screen" && (
                <>
                  <select
                    aria-label="Coverage mode"
                    value={rule.coverage_mode ?? "rev_capex_100"}
                    onChange={(e) =>
                      updateCoverageMode(
                        rule.rule_id,
                        e.target.value as "rev_capex_100" | "rev_100" | "rev_capex_95",
                      )
                    }
                  >
                    <option value="rev_capex_100">100% Rev & CapEx</option>
                    <option value="rev_100">100% Rev only</option>
                    <option value="rev_capex_95">95% Rev & CapEx</option>
                  </select>
                  {(!hasGraph || graphDirty) && <span className="muted">Pending Step 2</span>}
                </>
              )}
              <button type="button" onClick={() => removeRule(rule.rule_id)}>
                Remove
              </button>
            </li>
          ))}
        </ul>

        <div className="toolbar">
          <select aria-label="Rule field" value={newField} onChange={(e) => setNewField(e.target.value)}>
            {STANDARD_FIELDS.map((f) => (
              <option key={f.id} value={f.id}>
                {f.label}
              </option>
            ))}
          </select>
          <select
            aria-label="Rule operator"
            value={newOp}
            onChange={(e) => setNewOp(e.target.value as "gte" | "lte" | "gt" | "lt")}
          >
            <option value="gte">≥</option>
            <option value="lte">≤</option>
            <option value="gt">&gt;</option>
            <option value="lt">&lt;</option>
          </select>
          <input
            aria-label="Rule threshold"
            type="number"
            value={newValue}
            onChange={(e) => setNewValue(e.target.value)}
          />
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={keepMissing}
              onChange={(e) => setKeepMissing(e.target.checked)}
            />
            Keep N/D
          </label>
          <button type="button" onClick={addRule}>
            Add rule
          </button>
        </div>
      </div>

      <p>
        <button type="button" onClick={() => void evaluateCascade()} disabled={busy}>
          {busy ? "Evaluating cascade…" : "Evaluate pre-filter cascade"}
        </button>
      </p>

      {error && (
        <p className="error-text" role="alert">
          Pre-filter cascade failed: {error}
        </p>
      )}

      {cascade && (
        <ol className="tl-funnel" aria-label="Pre-filter cascade">
          {cascade.steps.map((step) => (
            <li key={step.step_id}>
              <span>
                {step.label}
                {step.status === "pending_step_2" ? " · Pending Step 2" : ""}
              </span>
              <span className="mono">{step.remaining_count}</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
