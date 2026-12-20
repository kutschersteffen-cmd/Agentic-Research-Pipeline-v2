import type { components } from "../../api/schema.gen";
import type { SetupValues } from "../../lib/themeSetup";
import type { RadarTheme, Taxonomy } from "../../types";
import { SignalChart } from "../workbench/SignalChart";

export type RightTab = "summary" | "node" | "source" | "audit";

export interface InspectedSource {
  name: string;
  url: string;
  excerpt: string;
  score?: number | null;
}

export interface InspectedNode {
  id: string;
  label: string;
  kind: string;
  status: string;
  description?: string;
}

type CascadeResult = components["schemas"]["PreFilterCascadeResult"];
type BomLine = components["schemas"]["BomLine"];

interface Props {
  tab: RightTab;
  onTab: (t: RightTab) => void;
  activeTheme: Taxonomy | null;
  setupValues: SetupValues;
  hasGraph: boolean;
  cascade: CascadeResult | null;
  inspectedNode: InspectedNode | null;
  bomLines: BomLine[];
  inspectedSource: InspectedSource | null;
  inspectedCandidate: RadarTheme | null;
  auditEntries: Array<{ company_id?: string; old_tier?: string; new_tier?: string; rationale?: string; actor?: string }>;
}

/** Zone 3 — Docked Meridian Right Panel: Live Theme Summary Cascade, Node + BoM Inspector, Warm-Paper Source, Audit. */
export function ThemeLabRightPane({
  tab,
  onTab,
  activeTheme,
  setupValues,
  hasGraph,
  cascade,
  inspectedNode,
  bomLines,
  inspectedSource,
  inspectedCandidate,
  auditEntries,
}: Props) {
  const mcapLabel =
    setupValues.market_cap_min_usd_m != null || setupValues.market_cap_max_usd_m != null
      ? `${setupValues.market_cap_min_usd_m ?? 0} – ${setupValues.market_cap_max_usd_m ?? "∞"} $M`
      : "No limit";

  return (
    <aside className="tl-pd-right" aria-label="Live Theme Summary and Evidence Inspector">
      <div className="tl-pd-pane-head">
        <h2>{tab === "summary" ? "Summary" : tab === "node" ? "Node" : tab === "source" ? "Source" : "Audit"}</h2>
        <div className="tl-pd-seg" role="tablist" aria-label="Inspector tabs">
          {(
            [
              ["summary", "Summary"],
              ["node", "Node"],
              ["source", "Source"],
              ["audit", "Audit"],
            ] as Array<[RightTab, string]>
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={tab === id}
              className={tab === id ? "on" : undefined}
              onClick={() => onTab(id)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      <div className="tl-pd-scroll tl-pd-right-body">
        {tab === "summary" && (
          <>
            <section aria-label="Live theme summary">
              <p className="tl-pd-sec-title">Active Scope</p>
              <ul className="tl-pd-cascade">
                <li>
                  <span>Theme</span>
                  <span className="mono">{activeTheme ? activeTheme.name : "New draft"}</span>
                  <span className="tl-pd-badge acc">{activeTheme ? `v${activeTheme.version}` : "v1"}</span>
                </li>
                <li>
                  <span>Base Universe</span>
                  <span className="mono">{setupValues.universe_source_id ?? "Unselected"}</span>
                  <span className="dim mono">{setupValues.universe_source_id ? "Active" : "—"}</span>
                </li>
                <li>
                  <span>Regions excluded</span>
                  <span className="mono">{setupValues.regions_excluded.length}</span>
                  <span className="dim mono">{setupValues.regions_excluded.length ? "Filter" : "All in"}</span>
                </li>
                <li>
                  <span>GICS sectors excluded</span>
                  <span className="mono">{setupValues.sectors_excluded.length}</span>
                  <span className="dim mono">{setupValues.sectors_excluded.length ? "Filter" : "All in"}</span>
                </li>
                <li>
                  <span>Market cap limits</span>
                  <span className="mono">{mcapLabel}</span>
                  <span className="dim mono">$0</span>
                </li>
                <li>
                  <span>Granular Activity vs. Graph</span>
                  <span className="mono">{hasGraph ? "Synced" : "Pending Step 2"}</span>
                  <span className={`tl-pd-badge ${hasGraph ? "grn" : "amb"}`}>{hasGraph ? "Ready" : "Step 2"}</span>
                </li>
              </ul>
            </section>

            {cascade && (
              <section aria-label="Sequential reduced universe cascade">
                <p className="tl-pd-sec-title">Reduced-Universe Cascade ($0)</p>
                <ul className="tl-pd-cascade">
                  {cascade.steps.map((s) => (
                    <li key={s.step_id}>
                      <span>{s.label}</span>
                      <span className="dim mono">
                        {s.status === "pending_step_2" ? "Pending Step 2" : s.removed_count > 0 ? `-${s.removed_count}` : "0"}
                      </span>
                      <strong className="mono">{s.remaining_count}</strong>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </>
        )}

        {tab === "node" && (
          <section aria-label="ThemeGraph node inspector">
            {inspectedNode ? (
              <>
                <p className="tl-pd-sec-title">{inspectedNode.label}</p>
                <p className="dim">
                  {inspectedNode.kind} · {inspectedNode.status}
                </p>
                {inspectedNode.description && <p>{inspectedNode.description}</p>}
              </>
            ) : (
              <p className="dim">Select any activity or technology node in Step 2 ThemeGraph to inspect its scope and cited BoM.</p>
            )}

            <p className="tl-pd-sec-title">Cited Bill of Materials (bom_lines)</p>
            {bomLines.length === 0 ? (
              <p className="dim">No cited BoM lines linked to this theme version yet.</p>
            ) : (
              <ul className="tl-pd-cascade">
                {bomLines.map((line, idx) => (
                  <li key={`${line.line_id}-${idx}`}>
                    <span>{line.component ?? line.kind}</span>
                    <span className="mono">
                      {line.low ?? "—"}–{line.central ?? "—"}–{line.high ?? "—"} {line.unit}
                    </span>
                    <span className="tl-pd-badge">{line.status}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}

        {tab === "source" && (
          <section aria-label="Warm-paper source reader">
            {inspectedCandidate && (
              <div>
                <p className="tl-pd-sec-title">{inspectedCandidate.label}</p>
                <SignalChart theme={inspectedCandidate} label={inspectedCandidate.label} />
              </div>
            )}
            {inspectedSource ? (
              <div className="tl-pd-paper">
                <p className="tl-pd-sec-title">{inspectedSource.name}</p>
                <p className="dim mono">{inspectedSource.url}</p>
                <p>{inspectedSource.excerpt || "No verbatim excerpt returned."}</p>
              </div>
            ) : (
              !inspectedCandidate && (
                <p className="dim">Click any Authoritative Source in Step 1 or Radar Candidate to inspect its verbatim excerpt on warm paper.</p>
              )
            )}
          </section>
        )}

        {tab === "audit" && (
          <section aria-label="Governance audit trail">
            <p className="tl-pd-sec-title">Override &amp; Ratification Audit</p>
            {auditEntries.length === 0 ? (
              <p className="dim">No exposure overrides recorded yet. All overrides require a non-empty rationale.</p>
            ) : (
              <ul className="tl-pd-cascade">
                {auditEntries.map((entry, idx) => (
                  <li key={idx}>
                    <span>
                      <strong>{entry.company_id}</strong> ({entry.old_tier} → {entry.new_tier}) · {entry.rationale}
                    </span>
                    <span className="dim mono">{entry.actor}</span>
                    <span className="tl-pd-badge">Logged</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}
      </div>
    </aside>
  );
}
