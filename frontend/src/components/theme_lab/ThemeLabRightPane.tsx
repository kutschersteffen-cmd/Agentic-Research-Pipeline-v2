import { useState } from "react";
import { SignalChart } from "../workbench/SignalChart";
import type { RadarTheme, Taxonomy } from "../../types";
import type {
  ActivityScopeRule,
  AuditTrailEntry,
  AuthoritySourceItem,
  CascadeStepResult,
  ProposalDGraphNode,
  ScopeIssuerRow,
} from "./themeLabModel";

export type RightTab = "summary" | "node" | "source" | "audit";

export interface ThemeLabRightPaneProps {
  tab: RightTab;
  onSelectTab: (tab: RightTab) => void;
  activeTheme: Taxonomy | null;
  selectedUniverseName: string;
  cascadeSteps: CascadeStepResult[];
  inScopeCount: number;
  totalUniverseCount: number;
  regionsExcludedCount: number;
  sectorsExcludedCount: number;
  mcapMin: string;
  mcapMax: string;
  graphReady: boolean;
  selectedNode: ProposalDGraphNode | null;
  onApproveNode: (nodeId: string) => void;
  selectedAuthority: AuthoritySourceItem | null;
  selectedActivityRule: ActivityScopeRule | null;
  selectedSourceCitation: { title: string; passage: string } | null;
  selectedCandidateLabel: string | null;
  selectedCandidateTheme?: RadarTheme;
  selectedIssuerForOverride: ScopeIssuerRow | null;
  readOnly: boolean;
  onSaveOverride: (issuerId: string, bucket: ScopeIssuerRow["exposureBucket"], rationale: string) => void;
  auditEntries: AuditTrailEntry[];
}

/** Zone 3 docked 340px Right Panel (Summary | Node | Source | Audit) with full Proposal D parity. */
export function ThemeLabRightPane({
  tab,
  onSelectTab,
  activeTheme,
  selectedUniverseName,
  cascadeSteps,
  inScopeCount,
  totalUniverseCount,
  regionsExcludedCount,
  sectorsExcludedCount,
  mcapMin,
  mcapMax,
  graphReady,
  selectedNode,
  onApproveNode,
  selectedAuthority,
  selectedActivityRule,
  selectedSourceCitation,
  selectedCandidateLabel,
  selectedCandidateTheme,
  selectedIssuerForOverride,
  readOnly,
  onSaveOverride,
  auditEntries,
}: ThemeLabRightPaneProps) {
  const [authSectionIdx, setAuthSectionIdx] = useState(0);
  const [overrideBucket, setOverrideBucket] = useState<ScopeIssuerRow["exposureBucket"]>("Pure Play");
  const [overrideRationale, setOverrideRationale] = useState("");

  function submitOverride(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedIssuerForOverride || !overrideRationale.trim()) return;
    onSaveOverride(selectedIssuerForOverride.id, overrideBucket, overrideRationale.trim());
    setOverrideRationale("");
  }

  return (
    <aside className="tl-pd-right" aria-label="Theme Lab inspector panel">
      <div className="tl-pd-right-head">
        <h3>
          {tab === "summary"
            ? "SUMMARY"
            : tab === "node"
              ? "NODE"
              : tab === "source"
                ? "SOURCE"
                : "AUDIT"}
        </h3>
        <div className="tl-pd-rtabs" role="tablist" aria-label="Inspector tabs">
          {(["summary", "node", "source", "audit"] as RightTab[]).map((t) => (
            <button
              key={t}
              type="button"
              role="tab"
              aria-selected={tab === t}
              className={`tl-pd-rtab${tab === t ? " on" : ""}`}
              onClick={() => onSelectTab(t)}
            >
              {t === "summary" ? "Summary" : t === "node" ? "Node" : t === "source" ? "Source" : "Audit"}
            </button>
          ))}
        </div>
      </div>

      <div className="tl-pd-right-body">
        {tab === "summary" && (
          <div>
            <div className="tl-pd-field-label" style={{ marginBottom: 8 }}>
              ACTIVE SCOPE
            </div>
            <div className="tl-pd-kv">
              <span>Theme</span>
              <span className="val">
                {activeTheme ? activeTheme.name : "New Draft"}{" "}
                <span className="tl-pd-pill">v{activeTheme?.version ?? 1}</span>
              </span>
            </div>
            <div className="tl-pd-kv">
              <span>Base Universe</span>
              <span className="val">{selectedUniverseName || "MSCI ACWI Core"}</span>
            </div>
            <div className="tl-pd-kv">
              <span>Regions excluded</span>
              <span className="val">{regionsExcludedCount}</span>
            </div>
            <div className="tl-pd-kv">
              <span>GICS sectors excluded</span>
              <span className="val">{sectorsExcludedCount}</span>
            </div>
            <div className="tl-pd-kv">
              <span>Market cap limits</span>
              <span className="val">
                {mcapMin || mcapMax ? `$${mcapMin || "0"}M – $${mcapMax || "∞"}M` : "No limit $0"}
              </span>
            </div>
            <div className="tl-pd-kv">
              <span>Granular Activity vs. Graph</span>
              <span className="val">
                <span className={`tl-pd-pill ${graphReady ? "ok" : "warn"}`}>
                  {graphReady ? "READY" : "Pending Step 2"}
                </span>
              </span>
            </div>

            <div className="tl-pd-field-label" style={{ marginTop: 14, marginBottom: 6 }}>
              ACTIVE PRE-FILTERS (REDUCED UNIVERSE)
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              {cascadeSteps.map((st) => (
                <div key={st.id} className="tl-pd-kv" style={{ padding: "4px 0" }}>
                  <span style={{ fontSize: 11.5 }}>{st.label}</span>
                  <span className="val" style={{ fontSize: 11.5 }}>
                    {st.statusTag ? (
                      <span className={`tl-pd-pill ${st.statusTag === "READY" ? "ok" : "warn"}`} style={{ marginRight: 4 }}>
                        {st.statusTag}
                      </span>
                    ) : null}
                    {st.removed > 0 ? <span className="muted">-{st.removed} → </span> : null}
                    <strong>{st.remaining}</strong>
                  </span>
                </div>
              ))}
              <div className="tl-pd-kv" style={{ borderTop: "1px solid var(--pd-line)", paddingTop: 6 }}>
                <span style={{ fontWeight: 600 }}>Net In-Scope Issuers</span>
                <span className="val">
                  <strong>
                    {inScopeCount} / {totalUniverseCount}
                  </strong>
                </span>
              </div>
            </div>
          </div>
        )}

        {tab === "node" && (
          <div>
            {selectedNode ? (
              <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                  <strong style={{ fontSize: 13 }}>{selectedNode.label}</strong>
                  <button
                    type="button"
                    className="tl-pd-btn pri"
                    disabled={readOnly || selectedNode.status === "Approved"}
                    onClick={() => onApproveNode(selectedNode.id)}
                  >
                    {selectedNode.status === "Approved" ? "Approved" : "Approve Node"}
                  </button>
                </div>
                <div className="tl-pd-kv">
                  <span>Role / Lane</span>
                  <span className="val">{selectedNode.role || selectedNode.node_type || "Core"}</span>
                </div>
                <div className="tl-pd-kv">
                  <span>Status</span>
                  <span className="val">
                    <span className="tl-pd-pill ok">{selectedNode.status ?? "Approved"}</span>
                  </span>
                </div>
                <div className="tl-pd-field-label" style={{ marginTop: 6 }}>
                  CITED BILL OF MATERIALS (BOM)
                </div>
                {selectedNode.bom_lines && selectedNode.bom_lines.length > 0 ? (
                  selectedNode.bom_lines.map((line, i) => (
                    <div key={`${line.component}-${i}`} className="tl-pd-card" style={{ padding: 8 }}>
                      <div style={{ fontWeight: 600, fontSize: 12 }}>{line.component}</div>
                      <div className="muted" style={{ fontSize: 11 }}>
                        {line.share_pct != null ? `${line.share_pct}% share` : "Cited material"}
                        {line.source_ref ? ` · ${line.source_ref}` : ""}
                      </div>
                    </div>
                  ))
                ) : (
                  <div className="tl-pd-paper">
                    <strong>IEA Global Hydrogen Review (Cited BoM):</strong> PEM stack intensity ~0.45 kg Pt/MW and
                    ~0.12 kg Ir/MW; catalyst coating represents key upstream bottleneck.
                  </div>
                )}
              </div>
            ) : (
              <p className="muted">Click any activity node in Step 2 or Step 4 Value-Chain Graph to inspect its BoM and approve it.</p>
            )}
          </div>
        )}

        {tab === "source" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {selectedAuthority ? (
              <div className="tl-pd-paper">
                <div style={{ fontSize: 11, fontWeight: 700, letterSpacing: "0.04em", marginBottom: 4 }}>
                  AUTHORITY READER · {selectedAuthority.authority}
                </div>
                <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 8 }}>{selectedAuthority.title}</div>
                {selectedAuthority.sections.length > 1 && (
                  <div style={{ display: "flex", gap: 4, flexWrap: "wrap", marginBottom: 8 }}>
                    {selectedAuthority.sections.map((s, idx) => (
                      <button
                        key={s.heading}
                        type="button"
                        className={`tl-pd-btn${idx === authSectionIdx ? " pri" : ""}`}
                        onClick={() => setAuthSectionIdx(idx)}
                      >
                        §{idx + 1}
                      </button>
                    ))}
                  </div>
                )}
                {selectedAuthority.sections[Math.min(authSectionIdx, selectedAuthority.sections.length - 1)] ? (
                  <>
                    <div style={{ fontWeight: 600, fontSize: 12, marginBottom: 4 }}>
                      {selectedAuthority.sections[Math.min(authSectionIdx, selectedAuthority.sections.length - 1)].heading}
                    </div>
                    <p style={{ margin: 0, lineHeight: 1.55 }}>
                      {selectedAuthority.sections[Math.min(authSectionIdx, selectedAuthority.sections.length - 1)].text}
                    </p>
                  </>
                ) : (
                  <p className="muted" style={{ margin: 0 }}>No excerpts attached yet.</p>
                )}
              </div>
            ) : selectedActivityRule ? (
              <div className="tl-pd-paper">
                <div style={{ fontSize: 11, fontWeight: 700, marginBottom: 4 }}>
                  {selectedActivityRule.kind === "include" ? "IN-SCOPE ACTIVITY RULE" : "OUT-OF-SCOPE EXCLUSION RULE"}
                </div>
                <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 6 }}>{selectedActivityRule.label}</div>
                <p style={{ margin: 0, lineHeight: 1.5 }}>{selectedActivityRule.rationale}</p>
              </div>
            ) : selectedSourceCitation ? (
              <div className="tl-pd-paper">
                <div style={{ fontSize: 11, fontWeight: 700, marginBottom: 4 }}>FILING EVIDENCE PASSAGE</div>
                <div style={{ fontWeight: 600, fontSize: 12.5, marginBottom: 6 }}>{selectedSourceCitation.title}</div>
                <p style={{ margin: 0, lineHeight: 1.55 }}>{selectedSourceCitation.passage}</p>
              </div>
            ) : selectedCandidateLabel ? (
              <div>
                <div className="tl-pd-field-label" style={{ marginBottom: 6 }}>
                  RADAR SIGNAL · {selectedCandidateLabel}
                </div>
                <SignalChart theme={selectedCandidateTheme} label={selectedCandidateLabel} />
              </div>
            ) : (
              <div className="tl-pd-paper">
                Click any Authoritative Source, Inclusion/Exclusion Activity chip, or Filing Citation to inspect its
                full warm-paper passage here.
              </div>
            )}
          </div>
        )}

        {tab === "audit" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            {selectedIssuerForOverride && (
              <form className="tl-pd-card" onSubmit={submitOverride} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                <div style={{ fontWeight: 600, fontSize: 12.5 }}>
                  Override Exposure: {selectedIssuerForOverride.name}
                </div>
                <select
                  aria-label="Override exposure bucket"
                  className="tl-pd-select"
                  value={overrideBucket}
                  disabled={readOnly}
                  onChange={(e) => setOverrideBucket(e.target.value as ScopeIssuerRow["exposureBucket"])}
                >
                  {(["Pure Play", "Leader", "Enabler", "Transition", "Excluded"] as const).map((b) => (
                    <option key={b} value={b}>
                      {b}
                    </option>
                  ))}
                </select>
                <textarea
                  aria-label="Override rationale"
                  className="tl-pd-textarea"
                  style={{ minHeight: 54 }}
                  placeholder="Mandatory rationale for exposure override…"
                  value={overrideRationale}
                  disabled={readOnly}
                  onChange={(e) => setOverrideRationale(e.target.value)}
                />
                <button
                  type="submit"
                  className="tl-pd-btn pri"
                  disabled={readOnly || !overrideRationale.trim()}
                >
                  Save Audited Override
                </button>
              </form>
            )}

            <div className="tl-pd-field-label">AUDIT TRAIL ({auditEntries.length})</div>
            {auditEntries.length === 0 ? (
              <p className="muted" style={{ margin: 0 }}>
                No overrides recorded yet. Overrides require a non-empty rationale and are appended immutably.
              </p>
            ) : (
              auditEntries.map((entry) => (
                <div key={entry.id} className="tl-pd-card" style={{ padding: 8 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11.5 }}>
                    <strong>{entry.target}</strong>
                    <span className="muted">{entry.timestamp}</span>
                  </div>
                  <div style={{ fontSize: 11.5, marginTop: 2 }}>
                    {entry.action} · <span className="muted">{entry.actor}</span>
                  </div>
                  <div className="muted" style={{ fontSize: 11, marginTop: 3 }}>
                    {entry.rationale}
                  </div>
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </aside>
  );
}
