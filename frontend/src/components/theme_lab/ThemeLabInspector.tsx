import { useState } from "react";
import { SignalChart } from "../workbench/SignalChart";
import type { RadarTheme, Taxonomy } from "../../types";
import type {
  ActivityScopeRule,
  AuditTrailEntry,
  AuthoritySourceItem,
  CascadeStepResult,
  ExposureBucket,
  ExposureRow,
  ProposalDGraphNode,
  RoleMode,
  ScopeIssuerRow,
} from "./themeLabModel";

/** The panes Theme Lab puts in the app's context panel (spec workbench-shell 3.1). The page keeps their data; each pane draws it
 * with the classes of the workbench (`tl-pd-*`). */
export type InspectorPane = "summary" | "node" | "source" | "audit" | "waterfall" | "done";

type IssuersProp = { issuers: ScopeIssuerRow[] };

/** Glasbox: the issuers that finished all six stages. */
export function GlasboxDonePane({ issuers }: IssuersProp) {
  const doneIssuers = issuers.filter((c) => !c.failed && c.gbStage >= 6);
  return (
  <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
    {doneIssuers.map((c) => (
      <div key={c.id} className="tl-pd-card" style={{ padding: 8 }}>
        <div style={{ fontWeight: 600, fontSize: 12 }}>{c.name}</div>
        <div className="mono muted" style={{ fontSize: 11 }}>
          {c.exposureBucket} · {c.revenueSharePct}% rev · {Math.round(c.confidence * 100)}% conf
        </div>
      </div>
    ))}
  </div>
  );
}

/** Glasbox: the six stages of one issuer (the first that failed, else the first). */
export function GlasboxWaterfallPane({ issuers }: IssuersProp) {
  const focusCo = issuers.find((c) => c.failed) ?? issuers[0] ?? null;
    const spans = [
      { lbl: "01 · Rules & Cheap Filters", left: 0, w: 8, dur: "0.02s", stage: 1 },
      { lbl: "02 · Read (Docling / Hybrid)", left: 8, w: 16, dur: "0.88s", stage: 2 },
      { lbl: "03 · Funnel (Embed → Rerank → Role-NLI)", left: 24, w: 16, dur: "0.62s", stage: 3 },
      { lbl: "04 · Extract (16 std fields / act)", left: 40, w: 30, dur: "2.05s", stage: 4 },
      { lbl: "05 · Cross-Model Verify", left: 70, w: 22, dur: "1.34s", stage: 5 },
      { lbl: "06 · Commit (Audit Store)", left: 92, w: 8, dur: "0.05s", stage: 6 },
    ];
  return (
  <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
    {focusCo && (
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <strong style={{ fontSize: 12.5 }}>{focusCo.name}</strong>
        <span className={`tl-pd-pill ${focusCo.failed ? "warn" : "ok"}`}>
          {focusCo.failed ? "FAILED" : `STAGE ${focusCo.gbStage}/6`}
        </span>
      </div>
    )}
    <div className="tl-pd-field-label">STAGE WATERFALL</div>
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      {spans.map((sp) => {
        const st = focusCo
          ? focusCo.failed && focusCo.gbStage === sp.stage
            ? "fail"
            : focusCo.gbStage >= sp.stage
              ? "done"
              : "idle"
          : "done";
        return (
          <div key={sp.lbl}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11 }}>
              <span>{sp.lbl}</span>
              <span className="mono muted">{st === "idle" ? "pending" : st === "fail" ? "error" : sp.dur}</span>
            </div>
            <div className="tl-pd-wf-bg">
              <div
                className={`tl-pd-wf-bar ${st}`}
                style={{ left: `${sp.left}%`, width: st === "idle" ? "0%" : `${sp.w}%` }}
              />
            </div>
          </div>
        );
      })}
    </div>
    <div className="tl-pd-paper" style={{ fontSize: 11.5 }}>
      <strong>Funnel &amp; Role-NLI Diagnostics</strong>
      <div style={{ marginTop: 4 }}>
        Retrieval Gate: <code>k1=40 → k2=8 (≥1.5) → Role-NLI ≥0.65</code>
      </div>
      <div style={{ marginTop: 2 }}>
        Role Check: Active Producer <code>0.91</code> vs. User <code>0.06</code> vs. Future JV <code>0.03</code>
      </div>
    </div>
  </div>
  );
}

export function SummaryPane({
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
}: {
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
}) {
  return (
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
      <div className="tl-pd-kv" style={{ borderTop: "1px solid var(--arp-line)", paddingTop: 6 }}>
        <span style={{ fontWeight: 600 }}>Net In-Scope Issuers</span>
        <span className="val">
          <strong>
            {inScopeCount} / {totalUniverseCount}
          </strong>
        </span>
      </div>
    </div>
  </div>
  );
}

export function NodePane({
  selectedNode,
  role,
  approving,
  error,
  onApprove,
}: {
  selectedNode: ProposalDGraphNode | null;
  role: RoleMode;
  approving: boolean;
  /** The server's text when it refused the approval. */
  error: string | null;
  onApprove: (node: ProposalDGraphNode) => void;
}) {
  return (
  <div>
    {selectedNode ? (
      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
          <strong style={{ fontSize: 13 }}>{selectedNode.label}</strong>
          <button
            type="button"
            className="tl-pd-btn pri"
            disabled={selectedNode.status !== "Proposed" || role !== "approver" || selectedNode.hasQuote === false || approving}
            title={
              selectedNode.status !== "Proposed"
                ? undefined
                : role !== "approver"
                  ? "Approving a node needs the approver role."
                  : selectedNode.hasQuote === false
                    ? "Approving needs a source with a quote."
                    : undefined
            }
            onClick={() => onApprove(selectedNode)}
          >
            {selectedNode.status === "Proposed" ? "Approve Node" : (selectedNode.status ?? "Approved")}
          </button>
        </div>
        {error && <p role="alert" style={{ margin: 0 }}>{error}</p>}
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
  );
}

export function SourcePane({
  selectedAuthority,
  selectedActivityRule,
  selectedSourceCitation,
  selectedCandidateLabel,
  selectedCandidateTheme,
}: {
  selectedAuthority: AuthoritySourceItem | null;
  selectedActivityRule: ActivityScopeRule | null;
  selectedSourceCitation: { title: string; passage: string } | null;
  selectedCandidateLabel: string | null;
  selectedCandidateTheme?: RadarTheme;
}) {
  const [authSectionIdx, setAuthSectionIdx] = useState(0);
  return (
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
  );
}

const TIERS = ["High", "Medium", "Low", "None"] as const;

function OverrideForm({
  row,
  readOnly,
  saving,
  onSaveOverride,
}: {
  row: ExposureRow;
  readOnly: boolean;
  saving: boolean;
  onSaveOverride: (row: ExposureRow, tier: ExposureBucket, rationale: string) => void;
}) {
  const [tier, setTier] = useState<ExposureBucket>(row.bucket ?? "High");
  const [rationale, setRationale] = useState("");
  const blocked = readOnly || saving || !rationale.trim() || tier === row.bucket;

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (blocked) return;
    onSaveOverride(row, tier, rationale.trim());
    setRationale("");
  }

  return (
    <form className="tl-pd-card" onSubmit={submit} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <div style={{ fontWeight: 600, fontSize: 12.5 }}>
        Override Exposure: {row.name} (now {row.bucket})
      </div>
      <select
        aria-label="Override exposure bucket"
        className="tl-pd-select"
        value={tier}
        disabled={readOnly}
        onChange={(e) => setTier(e.target.value as ExposureBucket)}
      >
        {TIERS.map((b) => (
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
        value={rationale}
        disabled={readOnly}
        onChange={(e) => setRationale(e.target.value)}
      />
      <button type="submit" className="tl-pd-btn pri" disabled={blocked}>
        Save Audited Override
      </button>
    </form>
  );
}

export function AuditPane({
  selectedRow,
  readOnly,
  saving,
  error,
  onReload,
  onSaveOverride,
  auditEntries,
}: {
  selectedRow: ExposureRow | null;
  readOnly: boolean;
  saving: boolean;
  /** The server's text when it refused the override (a newer workspace version, a ratified theme). */
  error: string | null;
  onReload: () => void;
  onSaveOverride: (row: ExposureRow, tier: ExposureBucket, rationale: string) => void;
  auditEntries: AuditTrailEntry[];
}) {
  return (
  <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
    {selectedRow?.bucket && (
      <OverrideForm key={`${selectedRow.key}-${selectedRow.bucket}`} row={selectedRow} readOnly={readOnly} saving={saving} onSaveOverride={onSaveOverride} />
    )}
    {error && (
      <div role="alert" className="tl-pd-card">
        <p style={{ margin: "0 0 6px" }}>{error}</p>
        <button type="button" className="tl-pd-btn" onClick={onReload}>
          Reload
        </button>
      </div>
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
  );
}
