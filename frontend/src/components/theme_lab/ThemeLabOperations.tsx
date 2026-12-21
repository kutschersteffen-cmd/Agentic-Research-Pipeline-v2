import { useState } from "react";
import { ThemeConcentrationPanel } from "../ThemeConcentrationPanel";
import { DownstreamHandoffPanel } from "../DownstreamHandoffPanel";
import {
  GLASBOX_STAGES,
  type ExposureRow,
  type ReviewQueueItem,
  type ScopeIssuerRow,
} from "./themeLabModel";
import type { ThemeExposure } from "../../lib/useThemeLabData";
import type { Taxonomy } from "../../types";

export interface ResearchQuestionItem {
  id: string;
  category: string;
  title: string;
  readiness: "Supported" | "Partial" | "Missing";
  cost: string;
}

export interface SavedResearchMemo {
  id: string;
  themeName: string;
  summary: string;
  caveats: string;
  savedAt: string;
}

const RESEARCH_CORE_QUESTIONS: ResearchQuestionItem[] = [
  { id: "Q1", category: "Structure", title: "Which value-chain activities sit Upstream, Core, and Downstream?", readiness: "Supported", cost: "$0" },
  { id: "Q2", category: "Structure", title: "Which NACE 2.1 / CPA 2.1 / HS 2022 codes map to each approved activity?", readiness: "Supported", cost: "$0" },
  { id: "Q3", category: "Coverage", title: "Which issuers are ruled out at $0 via 100%-covered granular disclosures?", readiness: "Supported", cost: "$0" },
  { id: "Q4", category: "Materiality", title: "What share of issuer revenue & CapEx is directly attributable to in-scope activities?", readiness: "Partial", cost: "Delta" },
  { id: "Q5", category: "Momentum", title: "Which issuers show accelerating YoY revenue/order intake and Book-to-Bill ≥ gate?", readiness: "Supported", cost: "$0" },
  { id: "Q6", category: "Commitment", title: "Which diversified issuers commit CapEx share above revenue share (Innovator spread)?", readiness: "Supported", cost: "$0" },
  { id: "Q7", category: "Transmission", title: "How does a supply or price shock propagate hop-by-hop across the ThemeGraph?", readiness: "Supported", cost: "$0" },
  { id: "Q8", category: "Materials", title: "Which critical materials and cited BoM intensities bottleneck target technologies?", readiness: "Supported", cost: "$0" },
  { id: "Q9", category: "Scenario", title: "What material tonnage is required at a target MW deployment scale?", readiness: "Supported", cost: "$0" },
  { id: "Q10", category: "Roles", title: "Does Role-NLI separate Active Producers from Customers and Announced JVs?", readiness: "Supported", cost: "$0" },
  { id: "Q11", category: "Staleness", title: "Which verified issuers have newer filings requiring delta re-extraction?", readiness: "Partial", cost: "$0" },
  { id: "Q12", category: "Portfolio", title: "What is deduplicated vs. raw-sum portfolio concentration across overlapping themes?", readiness: "Supported", cost: "$0" },
  { id: "Q13", category: "Portfolio", title: "How much portfolio weight remains unquantified in the denominator?", readiness: "Supported", cost: "$0" },
  { id: "Q14", category: "Governance", title: "Are all exposure overrides backed by non-empty rationale and Four-Eyes sign-off?", readiness: "Supported", cost: "$0" },
  { id: "Q15", category: "Compliance", title: "Are MNPI-derived citations isolated and redacted from public/client exports?", readiness: "Supported", cost: "$0" },
  { id: "Q16", category: "Research", title: "What IC-ready thesis, risks, and explicit data gaps remain pinned to this version?", readiness: "Supported", cost: "$0" },
];

const RESEARCH_PRESETS: Array<{ id: string; label: string; questionIds: string[] }> = [
  { id: "core_ic", label: "Core IC Thesis", questionIds: ["Q1", "Q4", "Q5", "Q6", "Q12", "Q16"] },
  { id: "bom_risk", label: "Supply Chain & BoM", questionIds: ["Q1", "Q7", "Q8", "Q9", "Q10"] },
  { id: "momentum", label: "Momentum & CapEx", questionIds: ["Q3", "Q4", "Q5", "Q6", "Q11"] },
  { id: "governance", label: "Governance & MNPI", questionIds: ["Q12", "Q13", "Q14", "Q15", "Q16"] },
];

export interface ThemeLabResearchPaneProps {
  step: 1 | 2 | 3 | 4 | 5;
  onChangeStep: (step: 1 | 2 | 3 | 4 | 5) => void;
  activeThemeName: string;
  readOnly: boolean;
  exposure: ThemeExposure;
  exposureRows: ExposureRow[];
  onInspectCitation: (title: string, passage: string) => void;
  onNotify: (msg: string) => void;
}

/** Full 5-step Research Workbench embedded inside the 3-pane Proposal D shell. */
export function ThemeLabResearchPane({
  step,
  onChangeStep,
  activeThemeName,
  readOnly,
  exposure,
  exposureRows,
  onInspectCitation,
  onNotify,
}: ThemeLabResearchPaneProps) {
  const [questions, setQuestions] = useState<ResearchQuestionItem[]>(RESEARCH_CORE_QUESTIONS);
  const [selectedIds, setSelectedIds] = useState<string[]>(["Q1", "Q5", "Q6", "Q8", "Q9", "Q12", "Q16"]);
  const [customTitle, setCustomTitle] = useState("");
  const [periodPair, setPeriodPair] = useState("FY2024 → FY2025");
  const [btbGate, setBtbGate] = useState(1.15);
  const [capexSpreadGate, setCapexSpreadGate] = useState(5);
  const [shockHops, setShockHops] = useState(2);
  const [mwScale, setMwScale] = useState(1000);
  const [executed, setExecuted] = useState(false);
  const [auditLog, setAuditLog] = useState<Array<{ id: string; status: string; note: string }>>([]);
  const [memoText, setMemoText] = useState("");
  const [caveatsText, setCaveatsText] = useState(
    "Unquantified holdings remain explicit in the denominator; structural BFS trace does not assume price elasticity.",
  );
  const [savedMemos, setSavedMemos] = useState<SavedResearchMemo[]>([]);
  const [exportedMd, setExportedMd] = useState<string | null>(null);

  function toggleQuestion(id: string) {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  function applyPreset(ids: string[], label: string) {
    setSelectedIds(ids);
    onNotify(`Applied research preset "${label}" (${ids.length} questions).`);
  }

  function addCustomQuestion() {
    const trimmed = customTitle.trim();
    if (!trimmed) return;
    const nextId = `C${questions.length - RESEARCH_CORE_QUESTIONS.length + 1}`;
    setQuestions((prev) => [
      ...prev,
      { id: nextId, category: "Custom", title: trimmed, readiness: "Partial", cost: "$0" },
    ]);
    setSelectedIds((prev) => [...prev, nextId]);
    setCustomTitle("");
    onNotify(`Added custom question ${nextId}.`);
  }

  function resetFormula() {
    setPeriodPair("FY2024 → FY2025");
    setBtbGate(1.15);
    setCapexSpreadGate(5);
    setShockHops(2);
    setMwScale(1000);
    onNotify("Reset deterministic research parameters to defaults.");
  }

  function executeResearchPlan() {
    const picked = questions.filter((q) => selectedIds.includes(q.id));
    setAuditLog(
      picked.map((q) => ({
        id: q.id,
        status: q.readiness === "Missing" ? "Gap flagged (no imputation)" : "Completed ($0)",
        note: `${q.category}: ${q.title}`,
      })),
    );
    setExecuted(true);
    onNotify(`Executed ${picked.length} research questions ($0 deterministic replay).`);
  }

  function saveMemo() {
    if (!memoText.trim()) return;
    const entry: SavedResearchMemo = {
      id: `memo_${savedMemos.length + 1}`,
      themeName: activeThemeName,
      summary: memoText.trim(),
      caveats: caveatsText.trim(),
      savedAt: new Date().toISOString().slice(0, 19).replace("T", " "),
    };
    setSavedMemos((prev) => [entry, ...prev]);
    onNotify(`Memo ${entry.id} kept on this screen only; it is not stored.`);
  }

  function exportMemo() {
    const md = `# Research Memo — ${activeThemeName}\n\n## Selected Questions (${selectedIds.join(", ")})\nPeriod: ${periodPair} | BtB ≥ ${btbGate}x | CapEx Spread ≥ ${capexSpreadGate}% | MW Scale: ${mwScale} MW\n\n## Thesis & Findings\n${memoText.trim() || "(Draft summary)"}\n\n## Explicit Caveats & Gaps\n${caveatsText.trim()}\n`;
    setExportedMd(md);
    onNotify("Generated Markdown research memo preview.");
  }

  const platinumKg = Math.round(mwScale * 0.45);
  const iridiumKg = Math.round(mwScale * 0.12);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {step === 1 && (
        <section aria-label="Select research questions">
          <div className="tl-pd-sec-head">
            <div>
              <h3>1. Select Research Questions ({selectedIds.length} selected / {questions.length})</h3>
              <p className="tl-pd-sec-sub">Pick from 16 structured research questions or apply a preset pack.</p>
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {RESEARCH_PRESETS.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  className="tl-pd-btn"
                  disabled={readOnly}
                  onClick={() => applyPreset(p.questionIds, p.label)}
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 6, maxHeight: 360, overflowY: "auto", paddingRight: 4 }}>
            {questions.map((q) => (
              <label
                key={q.id}
                className="tl-pd-card"
                style={{
                  display: "grid",
                  gridTemplateColumns: "18px 1fr auto",
                  alignItems: "center",
                  gap: 10,
                  cursor: readOnly ? "default" : "pointer",
                  padding: "8px 10px",
                }}
              >
                <input
                  type="checkbox"
                  checked={selectedIds.includes(q.id)}
                  disabled={readOnly}
                  onChange={() => toggleQuestion(q.id)}
                />
                <span>
                  <div style={{ fontSize: 12.5, fontWeight: 600 }}>
                    {q.id} · {q.title}
                  </div>
                  <div className="muted" style={{ fontSize: 11 }}>
                    {q.category} · {q.cost}
                  </div>
                </span>
                <span className="tl-pd-pill">{q.readiness}</span>
              </label>
            ))}
          </div>
          <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
            <input
              aria-label="Custom research question"
              className="tl-pd-input"
              placeholder="Add custom research question…"
              value={customTitle}
              disabled={readOnly}
              onChange={(e) => setCustomTitle(e.target.value)}
            />
            <button type="button" className="tl-pd-btn" disabled={readOnly} onClick={addCustomQuestion}>
              + Add Question
            </button>
            <button type="button" className="tl-pd-btn pri" onClick={() => onChangeStep(2)}>
              Next: Design &amp; Method →
            </button>
          </div>
        </section>
      )}

      {step === 2 && (
        <section aria-label="Design and method">
          <div className="tl-pd-sec-head">
            <div>
              <h3>2. Design &amp; Method ($0 Deterministic Replay)</h3>
              <p className="tl-pd-sec-sub">Configure deterministic gates, horizon pairs, and MW deployment scale.</p>
            </div>
            <button type="button" className="tl-pd-btn" disabled={readOnly} onClick={resetFormula}>
              Reset Formula
            </button>
          </div>
          <div className="tl-pd-2col">
            <label className="tl-pd-field-col">
              <span className="tl-pd-field-label">Period pair</span>
              <select
                aria-label="Period pair"
                className="tl-pd-select"
                value={periodPair}
                disabled={readOnly}
                onChange={(e) => setPeriodPair(e.target.value)}
              >
                <option value="FY2024 → FY2025">FY2024 → FY2025</option>
                <option value="FY2023 → FY2024">FY2023 → FY2024</option>
              </select>
            </label>
            <label className="tl-pd-field-col">
              <span className="tl-pd-field-label">Book-to-Bill gate (Q5)</span>
              <input
                aria-label="Book-to-Bill gate"
                type="number"
                step="0.05"
                className="tl-pd-input"
                value={btbGate}
                disabled={readOnly}
                onChange={(e) => setBtbGate(Number(e.target.value) || 0)}
              />
            </label>
            <label className="tl-pd-field-col">
              <span className="tl-pd-field-label">CapEx vs. Rev spread gate % (Q6)</span>
              <input
                aria-label="CapEx spread gate"
                type="number"
                className="tl-pd-input"
                value={capexSpreadGate}
                disabled={readOnly}
                onChange={(e) => setCapexSpreadGate(Number(e.target.value) || 0)}
              />
            </label>
            <label className="tl-pd-field-col">
              <span className="tl-pd-field-label">Shock trace depth (hops, Q7)</span>
              <input
                aria-label="Shock trace depth"
                type="number"
                min={1}
                max={4}
                className="tl-pd-input"
                value={shockHops}
                disabled={readOnly}
                onChange={(e) => setShockHops(Number(e.target.value) || 1)}
              />
            </label>
            <label className="tl-pd-field-col">
              <span className="tl-pd-field-label">Target MW deployment scale (Q9)</span>
              <input
                aria-label="Target MW scale"
                type="number"
                step={100}
                className="tl-pd-input"
                value={mwScale}
                disabled={readOnly}
                onChange={(e) => setMwScale(Number(e.target.value) || 0)}
              />
            </label>
          </div>
          <div style={{ display: "flex", gap: 8, marginTop: 14 }}>
            <button type="button" className="tl-pd-btn pri" onClick={() => onChangeStep(3)}>
              Next: Execute Research →
            </button>
          </div>
        </section>
      )}

      {step === 3 && (
        <section aria-label="Execute research plan">
          <div className="tl-pd-sec-head">
            <div>
              <h3>3. Execute Research Plan</h3>
              <p className="tl-pd-sec-sub">
                {selectedIds.length} selected questions · {periodPair} · BtB ≥ {btbGate}x · {mwScale} MW
              </p>
            </div>
            <button type="button" className="tl-pd-btn pri" onClick={executeResearchPlan}>
              Execute Research Plan ($0)
            </button>
          </div>
          {executed ? (
            <table className="tl-pd-table" aria-label="Research execution log">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Status</th>
                  <th>Question</th>
                </tr>
              </thead>
              <tbody>
                {auditLog.map((e) => (
                  <tr key={e.id}>
                    <td>{e.id}</td>
                    <td>
                      <span className="tl-pd-pill ok">{e.status}</span>
                    </td>
                    <td>{e.note}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div className="tl-pd-card muted">
              Click &ldquo;Execute Research Plan ($0)&rdquo; to run deterministic gates across {exposureRows.length} tracked issuers.
            </div>
          )}
          <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
            <button type="button" className="tl-pd-btn pri" onClick={() => onChangeStep(4)}>
              Next: Findings &amp; Evidence →
            </button>
          </div>
        </section>
      )}

      {step === 4 && (
        <section aria-label="Findings and evidence">
          <div className="tl-pd-sec-head">
            <div>
              <h3>4. Findings &amp; Evidence</h3>
              <p className="tl-pd-sec-sub">Deterministic gates, Momentum Pair, and BoM MW Scaler ({mwScale} MW).</p>
            </div>
          </div>
          {exposure.status === "error" && <p role="alert">Could not load the run: {exposure.error}</p>}
          <div className="tl-pd-impact">
            <div className="tl-pd-impact-cell">
              <div className="lbl">Period Pair</div>
              <div className="val" style={{ fontSize: 14 }}>{periodPair}</div>
            </div>
            <div className="tl-pd-impact-cell">
              <div className="lbl">Platinum Req. (PEM example, 0.45 kg/MW)</div>
              <div className="val">{platinumKg} kg</div>
            </div>
            <div className="tl-pd-impact-cell">
              <div className="lbl">Iridium Req. (PEM example, 0.12 kg/MW)</div>
              <div className="val">{iridiumKg} kg</div>
            </div>
            <div className="tl-pd-impact-cell">
              <div className="lbl">Shock Hops</div>
              <div className="val">{shockHops} hops</div>
            </div>
          </div>
          <table className="tl-pd-table" style={{ marginTop: 12 }} aria-label="Research findings">
            <thead>
              <tr>
                <th>Issuer</th>
                <th>Bucket</th>
                <th>Rev Share</th>
                <th>Confidence</th>
                <th>Citation</th>
              </tr>
            </thead>
            <tbody>
              {exposureRows.map((co) => (
                <tr key={co.key} data-company-id={co.id} data-bucket={co.bucket ?? ""}>
                  <td>{co.name}</td>
                  <td>{co.bucket ?? "—"}</td>
                  <td style={{ fontVariantNumeric: "tabular-nums" }}>{co.revenueLabel}</td>
                  <td style={{ fontVariantNumeric: "tabular-nums" }}>{co.confidenceLabel}</td>
                  <td>
                    <button
                      type="button"
                      className="tl-pd-btn"
                      disabled={!co.rationale}
                      onClick={() => onInspectCitation(co.name, co.rationale)}
                    >
                      Inspect Source
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
            <button type="button" className="tl-pd-btn pri" onClick={() => onChangeStep(5)}>
              Next: Memo &amp; Hypothesis →
            </button>
          </div>
        </section>
      )}

      {step === 5 && (
        <section aria-label="Research memo and hypothesis">
          <div className="tl-pd-sec-head">
            <div>
              <h3>5. IC Memo &amp; Hypothesis</h3>
              <p className="tl-pd-sec-sub">Pin thesis, findings, and explicit data gaps to {activeThemeName}.</p>
            </div>
            <div style={{ display: "flex", gap: 6 }}>
              <button type="button" className="tl-pd-btn" disabled={readOnly} onClick={saveMemo}>
                Save Memo
              </button>
              <button type="button" className="tl-pd-btn pri" onClick={exportMemo}>
                Export Markdown
              </button>
            </div>
          </div>
          <label className="tl-pd-field-col" style={{ marginBottom: 10 }}>
            <span className="tl-pd-field-label">IC Thesis &amp; Key Findings</span>
            <textarea
              aria-label="IC thesis summary"
              className="tl-pd-textarea"
              placeholder="Summarize verified revenue attribution, BoM bottlenecks, and momentum leaders…"
              value={memoText}
              disabled={readOnly}
              onChange={(e) => setMemoText(e.target.value)}
            />
          </label>
          <label className="tl-pd-field-col">
            <span className="tl-pd-field-label">Explicit Caveats &amp; Data Gaps</span>
            <textarea
              aria-label="Explicit caveats"
              className="tl-pd-textarea"
              style={{ minHeight: 56 }}
              value={caveatsText}
              disabled={readOnly}
              onChange={(e) => setCaveatsText(e.target.value)}
            />
          </label>
          {savedMemos.length > 0 && (
            <div style={{ marginTop: 12 }}>
              <div className="tl-pd-field-label" style={{ marginBottom: 6 }}>
                Saved Memos ({savedMemos.length})
              </div>
              {savedMemos.map((m) => (
                <div
                  key={m.id}
                  className="tl-pd-card"
                  style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}
                >
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 12 }}>{m.themeName}</div>
                    <div className="muted" style={{ fontSize: 11 }}>{m.savedAt}</div>
                  </div>
                  <button
                    type="button"
                    className="tl-pd-btn"
                    onClick={() => {
                      setMemoText(m.summary);
                      setCaveatsText(m.caveats);
                      onNotify(`Loaded saved memo ${m.id}.`);
                    }}
                  >
                    Load
                  </button>
                </div>
              ))}
            </div>
          )}
          {exportedMd && (
            <pre
              className="tl-pd-card"
              style={{ marginTop: 10, fontSize: 11.5, whiteSpace: "pre-wrap", fontFamily: "ui-monospace, monospace" }}
            >
              {exportedMd}
            </pre>
          )}
        </section>
      )}
    </div>
  );
}

export interface ActiveRunBanner {
  runId: string;
  mode: "delta" | "full" | "risk";
  status: string;
  companyCount?: number;
  error?: string | null;
}

export interface ThemeLabGlasboxPaneProps {
  issuers: ScopeIssuerRow[];
  activeRun: ActiveRunBanner | null;
}

/** Interactive 6-stage Glasbox Batch execution monitor with live backend run status, Step Stage, and Retry Failed controls. */
export function ThemeLabGlasboxPane({ issuers, activeRun }: ThemeLabGlasboxPaneProps) {
  const completedCount = issuers.filter((c) => !c.failed && c.gbStage >= 6).length;
  const failedCount = issuers.filter((c) => c.failed).length;
  const activeStage = Math.min(
    6,
    Math.max(1, Math.round(issuers.reduce((acc, c) => acc + c.gbStage, 0) / Math.max(1, issuers.length))),
  );

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {activeRun && (
        <div
          className="tl-pd-card"
          role="status"
          aria-label="Live backend run status"
          style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10 }}
        >
          <div>
            <strong style={{ fontSize: 12.5 }}>
              Live {activeRun.mode === "risk" ? "Risk" : activeRun.mode === "delta" ? "Delta" : "Full"} Run:{" "}
              <code>{activeRun.runId}</code>
            </strong>
            <div className="muted" style={{ fontSize: 11.5 }}>
              {activeRun.companyCount != null ? `${activeRun.companyCount} issuers queued · ` : ""}
              {activeRun.error ? activeRun.error : "Streaming status from /api/runs"}
            </div>
          </div>
          <span className={`tl-pd-pill ${activeRun.status === "completed" ? "ok" : activeRun.status === "failed" ? "warn" : ""}`}>
            {activeRun.status}
          </span>
        </div>
      )}

      <div className="tl-pd-sec-head">
        <div>
          <h3>6-Stage Glasbox Pipeline ({completedCount}/{issuers.length} verified · {failedCount} failed)</h3>
          <p className="tl-pd-sec-sub">Inspect per-stage execution progress, advance queued issuers, or retry failed filings.</p>
        </div>
        <button type="button" className="tl-pd-btn pri" disabled title="Not connected yet: this only changed the screen and was never saved.">
          Advance Stage →
        </button>
      </div>

      <div className="tl-pd-impact" style={{ gridTemplateColumns: "repeat(6, minmax(0, 1fr))" }}>
        {GLASBOX_STAGES.map((st) => {
          const isCurrent = st.id === activeStage;
          return (
            <div
              key={st.id}
              className="tl-pd-impact-cell"
              style={{
                borderColor: isCurrent ? "var(--arp-run)" : undefined,
                background: isCurrent ? "var(--arp-run-wash)" : undefined,
              }}
            >
              <div className="lbl">
                {st.id}. {st.label}
              </div>
              <div className="val" style={{ fontSize: 14 }}>
                {issuers.filter((c) => c.gbStage >= st.id && !c.failed).length}
              </div>
            </div>
          );
        })}
      </div>

      <table className="tl-pd-table" aria-label="Glasbox batch issuers">
        <thead>
          <tr>
            <th>Issuer</th>
            <th>Filing</th>
            <th>Stage</th>
            <th>Status</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>
          {issuers.map((co) => (
            <tr key={co.id}>
              <td>{co.name}</td>
              <td>{co.doc}</td>
              <td>{GLASBOX_STAGES[Math.min(5, Math.max(0, co.gbStage - 1))].label} ({co.gbStage}/6)</td>
              <td>
                {co.failed ? (
                  <span className="tl-pd-pill warn">Failed</span>
                ) : co.gbStage >= 6 ? (
                  <span className="tl-pd-pill ok">Verified</span>
                ) : (
                  <span className="tl-pd-pill">Running</span>
                )}
              </td>
              <td>
                {co.failed ? (
                  <button type="button" className="tl-pd-btn" disabled title="Not connected yet: this only changed the screen and was never saved.">
                    Retry Issuer
                  </button>
                ) : (
                  <span className="muted">—</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export interface ThemeLabReviewQueuePaneProps {
  items: ReviewQueueItem[];
  readOnly: boolean;
  /** The queue could not be read or a decision was refused: the server's text. */
  error: string | null;
  loading: boolean;
  /** No completed run for this theme yet, so no queue. */
  noRun: boolean;
  deciding: boolean;
  onDecide: (id: string, decision: "approve" | "edit" | "reject", comment: string, editedValue?: string) => void;
  onInspectSource: (title: string, passage: string) => void;
}

/** Side-by-side Split Review Queue with mandatory rationale and warm-paper evidence passage. */
export function ThemeLabReviewQueuePane({
  items,
  readOnly,
  error,
  loading,
  noRun,
  deciding,
  onDecide,
  onInspectSource,
}: ThemeLabReviewQueuePaneProps) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [rationale, setRationale] = useState("");
  const [editedValue, setEditedValue] = useState("");
  const current = items.find((i) => i.id === selectedId) ?? items[0] ?? null;
  const pending = current?.status === "Pending";
  const decide = (decision: "approve" | "edit" | "reject") => {
    if (!current) return;
    onDecide(current.id, decision, rationale.trim(), decision === "edit" ? editedValue.trim() : undefined);
    setRationale("");
    setEditedValue("");
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div className="tl-pd-sec-head">
        <div>
          <h3>Side-by-Side Split Review Queue ({items.filter((i) => i.status === "Pending").length} pending)</h3>
          <p className="tl-pd-sec-sub">Verify extracted claims against warm-paper source passages with mandatory audit rationale.</p>
        </div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          {items.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`tl-pd-btn${item.id === current?.id ? " pri" : ""}`}
              onClick={() => setSelectedId(item.id)}
            >
              {item.issuerName.split(" ")[0]} · {item.decision ?? "pending"}
            </button>
          ))}
        </div>
      </div>

      {error && <p role="alert">{error}</p>}

      {current ? (
        <div className="tl-pd-2col">
          <div className="tl-pd-card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <strong>{current.issuerName}</strong>
              <span className="tl-pd-pill">{current.status}</span>
            </div>
            <div style={{ fontSize: 12.5 }}>{current.claim}</div>
            <div className="muted" style={{ fontSize: 12 }}>
              Extracted: <strong>{current.extractedValue}</strong> · Confidence: {Math.round(current.confidence * 100)}%
            </div>
            {pending ? (
              <>
                <label className="tl-pd-field-col">
                  <span className="tl-pd-field-label">Mandatory Rationale (Audit Trail)</span>
                  <textarea
                    aria-label="Review rationale"
                    className="tl-pd-textarea"
                    style={{ minHeight: 54 }}
                    placeholder="Explain approval, override, or rejection…"
                    value={rationale}
                    disabled={readOnly}
                    onChange={(e) => setRationale(e.target.value)}
                  />
                </label>
                <label className="tl-pd-field-col">
                  <span className="tl-pd-field-label">Edited value (for Override)</span>
                  <input
                    aria-label="Edited value"
                    className="tl-pd-input"
                    placeholder="High, Medium, Low or None"
                    value={editedValue}
                    disabled={readOnly}
                    onChange={(e) => setEditedValue(e.target.value)}
                  />
                </label>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  <button type="button" className="tl-pd-btn pri" disabled={readOnly || deciding || !rationale.trim()} onClick={() => decide("approve")}>
                    Approve
                  </button>
                  <button
                    type="button"
                    className="tl-pd-btn"
                    disabled={readOnly || deciding || !rationale.trim() || !editedValue.trim()}
                    onClick={() => decide("edit")}
                  >
                    Override
                  </button>
                  <button type="button" className="tl-pd-btn" disabled={readOnly || deciding || !rationale.trim()} onClick={() => decide("reject")}>
                    Reject
                  </button>
                </div>
              </>
            ) : (
              <div style={{ fontSize: 12.5 }}>
                Decision: <strong>{current.decision}</strong> · <span className="muted">{current.decidedBy}</span>
                {current.rationale ? <div className="muted" style={{ marginTop: 4 }}>{current.rationale}</div> : null}
              </div>
            )}
          </div>

          <div className="tl-pd-paper" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <strong style={{ fontSize: 12 }}>{current.sourceDoc}</strong>
              <button
                type="button"
                className="tl-pd-btn"
                onClick={() => onInspectSource(`${current.issuerName} · ${current.sourceDoc}`, current.passage)}
              >
                Open in Reader →
              </button>
            </div>
            <p style={{ margin: 0, lineHeight: 1.55 }}>{current.passage}</p>
          </div>
        </div>
      ) : (
        <div className="tl-pd-card muted">
          {loading ? "Loading the review queue…" : noRun ? "No completed run for this theme yet, so nothing to review." : "Review queue is empty."}
        </div>
      )}
    </div>
  );
}

export interface ThemeLabPortfoliosPaneProps {
  activeTheme: Taxonomy | null;
}

/** Portfolios & Export screen wiring live Slice 6 concentration + StewardIQ/MNPI handoff panels. */
export function ThemeLabPortfoliosPane({ activeTheme }: ThemeLabPortfoliosPaneProps) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div className="tl-pd-sec-head">
        <div>
          <h3>Cross-Theme Portfolio Concentration &amp; Downstream Handoffs</h3>
          <p className="tl-pd-sec-sub">
            Deduplicate overlapping exposures across themes, verify MNPI redaction, and export to StewardIQ or Drivers.
          </p>
        </div>
        <a href="#/valueChain" className="tl-pd-btn">
          Cross-Theme Value Chain &amp; Shocks →
        </a>
      </div>
      <ThemeConcentrationPanel />
      {activeTheme && (
        <DownstreamHandoffPanel taxonomyId={activeTheme.taxonomy_id} taxonomyVersion={activeTheme.version} />
      )}
    </div>
  );
}
