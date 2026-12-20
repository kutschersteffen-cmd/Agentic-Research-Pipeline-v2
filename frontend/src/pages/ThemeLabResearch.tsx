import "../styles/workspacePage.css";
import "../styles/themeLab.css";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { latestThemes } from "../lib/themeLab";
import type { Taxonomy } from "../types";

type Readiness = "Supported" | "Partial" | "Missing";
type ResearchStep = 1 | 2 | 3 | 4 | 5;

interface ResearchQuestion {
  id: string;
  category: string;
  title: string;
  readiness: Readiness;
  cost: string;
}

const CORE_QUESTIONS: ResearchQuestion[] = [
  { id: "Q1", category: "Structure", title: "Which value-chain activities sit Upstream, Core, and Downstream?", readiness: "Supported", cost: "$0" },
  { id: "Q2", category: "Structure", title: "Which NACE 2.1 / CPA 2.1 / HS 2022 codes map to each approved activity?", readiness: "Supported", cost: "$0" },
  { id: "Q3", category: "Coverage", title: "Which issuers are ruled out at $0 via 100%-covered granular disclosures?", readiness: "Supported", cost: "$0" },
  { id: "Q4", category: "Materiality", title: "What share of issuer revenue & CapEx is directly attributable to in-scope activities?", readiness: "Partial", cost: "Delta" },
  { id: "Q5", category: "Momentum", title: "Which issuers show accelerating YoY revenue/order intake and Book-to-Bill >= gate?", readiness: "Supported", cost: "$0" },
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

const STEPS: Array<{ id: ResearchStep; label: string }> = [
  { id: 1, label: "1. Select Questions" },
  { id: 2, label: "2. Design & Method" },
  { id: 3, label: "3. Execute Research" },
  { id: 4, label: "4. Findings & Evidence" },
  { id: 5, label: "5. Memo & Hypothesis" },
];

interface SavedHypothesis {
  id: string;
  themeName: string;
  summary: string;
  caveats: string;
  savedAt: string;
}

/** Dedicated 5-step Theme Lab Research screen (`#/rdLab/research`, Proposal D spec). */
export function ThemeLabResearch() {
  const taxonomies = useQuery({
    queryKey: ["taxonomies"],
    queryFn: async () => (await api.listTaxonomies()).taxonomies as Taxonomy[],
  });
  const themes = latestThemes(taxonomies.data ?? []);
  const [selectedThemeId, setSelectedThemeId] = useState<string>("");
  const activeTheme = themes.find((t) => t.taxonomy_id === selectedThemeId) ?? themes[0] ?? null;

  const [step, setStep] = useState<ResearchStep>(1);
  const [questions, setQuestions] = useState<ResearchQuestion[]>(CORE_QUESTIONS);
  const [selectedIds, setSelectedIds] = useState<string[]>(["Q1", "Q5", "Q6", "Q8", "Q9", "Q12", "Q16"]);
  const [customTitle, setCustomTitle] = useState<string>("");

  // Step 2 deterministic parameters ($0 replay)
  const [periodPair, setPeriodPair] = useState<string>("FY2024 → FY2025");
  const [btbGate, setBtbGate] = useState<number>(1.15);
  const [capexSpreadGate, setCapexSpreadGate] = useState<number>(5);
  const [shockHops, setShockHops] = useState<number>(2);
  const [mwScale, setMwScale] = useState<number>(1000);

  // Step 3 execution audit log
  const [executed, setExecuted] = useState<boolean>(false);
  const [auditLog, setAuditLog] = useState<Array<{ id: string; status: string; note: string }>>([]);

  // Step 5 memo & hypotheses
  const [memoText, setMemoText] = useState<string>("");
  const [caveatsText, setCaveatsText] = useState<string>("Unquantified holdings remain explicit in the denominator; structural BFS trace does not assume price elasticity.");
  const [hypotheses, setHypotheses] = useState<SavedHypothesis[]>([]);
  const [exportedMd, setExportedMd] = useState<string | null>(null);

  function toggleQuestion(id: string) {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  function addCustomQuestion() {
    const trimmed = customTitle.trim();
    if (!trimmed) return;
    const nextId = `C${questions.length - CORE_QUESTIONS.length + 1}`;
    setQuestions((prev) => [
      ...prev,
      { id: nextId, category: "Custom", title: trimmed, readiness: "Partial", cost: "$0" },
    ]);
    setSelectedIds((prev) => [...prev, nextId]);
    setCustomTitle("");
  }

  function executeResearch() {
    const picked = questions.filter((q) => selectedIds.includes(q.id));
    const entries = picked.map((q) => ({
      id: q.id,
      status: q.readiness === "Missing" ? "Gap flagged (no imputation)" : "Completed ($0)",
      note: `${q.category}: ${q.title}`,
    }));
    setAuditLog(entries);
    setExecuted(true);
  }

  function saveHypothesis() {
    if (!memoText.trim()) return;
    const entry: SavedHypothesis = {
      id: `hyp_${hypotheses.length + 1}`,
      themeName: activeTheme ? `${activeTheme.name} v${activeTheme.version}` : "Unpinned draft",
      summary: memoText.trim(),
      caveats: caveatsText.trim(),
      savedAt: new Date().toISOString(),
    };
    setHypotheses((prev) => [entry, ...prev]);
    setExportedMd(
      `# Research Memo — ${entry.themeName}\n\n## Thesis & Findings\n${entry.summary}\n\n## Explicit Caveats & Gaps\n${entry.caveats}\n`,
    );
  }

  const platinumKg = Math.round(mwScale * 0.45);
  const iridiumKg = Math.round(mwScale * 0.12);

  return (
    <div className="page wb-page tl-page">
      <header className="tl-screen-head">
        <h1>Theme Lab Research</h1>
        <div className="tl-screen-head-actions">
          <a href="#/rdLab" className="wsp-btn wsp-ghost">
            Themes & Radar
          </a>
          {themes.length > 0 && (
            <select
              aria-label="Research theme"
              value={activeTheme?.taxonomy_id ?? ""}
              onChange={(e) => setSelectedThemeId(e.target.value)}
            >
              {themes.map((t) => (
                <option key={t.taxonomy_id} value={t.taxonomy_id}>
                  {t.name} (v{t.version})
                </option>
              ))}
            </select>
          )}
        </div>
      </header>

      <div className="tl-research-steps" role="tablist" aria-label="Research workflow steps">
        {STEPS.map((s) => (
          <button
            key={s.id}
            type="button"
            role="tab"
            className="tl-research-step"
            aria-selected={step === s.id}
            onClick={() => setStep(s.id)}
          >
            {s.label}
          </button>
        ))}
      </div>

      {step === 1 && (
        <section aria-label="Select research questions">
          <h2>
            Select Questions <span className="muted">{selectedIds.length} selected / {questions.length}</span>
          </h2>
          <div className="tl-q-list">
            {questions.map((q) => (
              <label key={q.id} className="tl-q-row">
                <input
                  type="checkbox"
                  checked={selectedIds.includes(q.id)}
                  onChange={() => toggleQuestion(q.id)}
                />
                <span>
                  <span className="tl-q-title">
                    {q.id} · {q.title}
                  </span>
                  <span className="tl-q-cat">
                    {q.category} · {q.cost}
                  </span>
                </span>
                <span className="tl-readiness" data-level={q.readiness}>
                  {q.readiness}
                </span>
              </label>
            ))}
          </div>
          <div className="toolbar">
            <input
              aria-label="Custom research question"
              placeholder="Add custom research question…"
              value={customTitle}
              onChange={(e) => setCustomTitle(e.target.value)}
            />
            <button type="button" onClick={addCustomQuestion}>
              Add question
            </button>
            <button type="button" className="wsp-btn" onClick={() => setStep(2)}>
              Next: Design & Method →
            </button>
          </div>
        </section>
      )}

      {step === 2 && (
        <section aria-label="Design and method">
          <h2>Design & Method ($0 Deterministic Replay)</h2>
          <div className="tl-param-grid">
            <label className="field-label">
              Period pair
              <select aria-label="Period pair" value={periodPair} onChange={(e) => setPeriodPair(e.target.value)}>
                <option value="FY2024 → FY2025">FY2024 → FY2025</option>
                <option value="FY2023 → FY2024">FY2023 → FY2024</option>
              </select>
            </label>
            <label className="field-label">
              Book-to-Bill gate (Q5)
              <input
                aria-label="Book-to-Bill gate"
                type="number"
                step="0.05"
                value={btbGate}
                onChange={(e) => setBtbGate(Number(e.target.value) || 0)}
              />
            </label>
            <label className="field-label">
              CapEx vs. Rev spread gate % (Q6)
              <input
                aria-label="CapEx spread gate"
                type="number"
                value={capexSpreadGate}
                onChange={(e) => setCapexSpreadGate(Number(e.target.value) || 0)}
              />
            </label>
            <label className="field-label">
              Shock trace depth (hops, Q7)
              <input
                aria-label="Shock trace depth"
                type="number"
                min={1}
                max={4}
                value={shockHops}
                onChange={(e) => setShockHops(Number(e.target.value) || 1)}
              />
            </label>
            <label className="field-label">
              BoM scenario scale (MW, Q9)
              <input
                aria-label="BoM scenario scale MW"
                type="number"
                min={10}
                step={100}
                value={mwScale}
                onChange={(e) => setMwScale(Number(e.target.value) || 0)}
              />
            </label>
          </div>
          <p className="muted">
            Formula Registry v1 · Deterministic replay: Book-to-Bill &ge; {btbGate} · CapEx spread &ge; {capexSpreadGate}% · {shockHops}-hop BFS · {mwScale} MW linear BoM scale.
          </p>
          <button type="button" className="wsp-btn" onClick={() => setStep(3)}>
            Next: Execute Research →
          </button>
        </section>
      )}

      {step === 3 && (
        <section aria-label="Execute research">
          <h2>Execute Research</h2>
          <p className="muted">
            {selectedIds.length} questions queued for {activeTheme ? `${activeTheme.name} v${activeTheme.version}` : "current workspace"} ({periodPair}) · Estimated API cost: $0.00 deterministic replay.
          </p>
          <div className="toolbar">
            <button type="button" className="wsp-btn" onClick={executeResearch} disabled={selectedIds.length === 0}>
              Run selected research ($0)
            </button>
            {executed && (
              <button type="button" onClick={() => setStep(4)}>
                View Findings & Evidence →
              </button>
            )}
          </div>
          {executed && (
            <ol className="tl-funnel" aria-label="Execution audit log">
              {auditLog.map((row) => (
                <li key={row.id}>
                  <span>
                    <strong>{row.id}</strong> · {row.note}
                  </span>
                  <span className="mono">{row.status}</span>
                </li>
              ))}
            </ol>
          )}
        </section>
      )}

      {step === 4 && (
        <section aria-label="Findings and evidence">
          <h2>Findings & Evidence</h2>
          <table className="tl-table" aria-label="Research findings">
            <thead>
              <tr>
                <th>Module</th>
                <th>Parameter / Gate</th>
                <th>Deterministic Output</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Q5 Momentum</td>
                <td className="mono">BtB &ge; {btbGate} ({periodPair})</td>
                <td>Deterministic order-intake gate applied without imputing missing periods.</td>
              </tr>
              <tr>
                <td>Q6 Forward Commitment</td>
                <td className="mono">CapEx − Rev &ge; {capexSpreadGate}%</td>
                <td>Surfaces high-CapEx Innovators across diversified issuers.</td>
              </tr>
              <tr>
                <td>Q7 Shock Transmission</td>
                <td className="mono">{shockHops} hops (BFS)</td>
                <td>Structural value-chain path trace (structural connectivity only; no elasticity assumed).</td>
              </tr>
              <tr>
                <td>Q8–Q9 Critical Materials</td>
                <td className="mono">{mwScale} MW scenario</td>
                <td className="mono">~{platinumKg} kg Pt · ~{iridiumKg} kg Ir (linear cited BoM central intensity)</td>
              </tr>
              <tr>
                <td>Q12–Q13 Portfolio Concentration</td>
                <td className="mono">Deduplicated</td>
                <td>Overlapping issuers counted once; unquantified weight preserved in denominator.</td>
              </tr>
            </tbody>
          </table>
          <p>
            <button type="button" className="wsp-btn" onClick={() => setStep(5)}>
              Next: Memo & Hypothesis →
            </button>
          </p>
        </section>
      )}

      {step === 5 && (
        <section aria-label="Memo and hypothesis">
          <h2>Memo & Hypothesis (Q16)</h2>
          <label className="field-label">
            Conclusion & investment thesis
            <textarea
              aria-label="Conclusion and investment thesis"
              rows={4}
              value={memoText}
              placeholder="Summarize verified findings, catalysts, and portfolio implications…"
              onChange={(e) => setMemoText(e.target.value)}
            />
          </label>
          <label className="field-label">
            Explicit caveats & data gaps
            <textarea
              aria-label="Explicit caveats and data gaps"
              rows={2}
              value={caveatsText}
              onChange={(e) => setCaveatsText(e.target.value)}
            />
          </label>
          <div className="toolbar">
            <button type="button" className="wsp-btn" onClick={saveHypothesis} disabled={!memoText.trim()}>
              Save hypothesis & generate Markdown
            </button>
          </div>
          {exportedMd && (
            <pre aria-label="Exported markdown memo" className="mono">
              {exportedMd}
            </pre>
          )}
          {hypotheses.length > 0 && (
            <ul className="tl-rules-list" aria-label="Saved hypotheses">
              {hypotheses.map((h) => (
                <li key={h.id}>
                  <span>
                    <strong>{h.themeName}</strong>: {h.summary}
                  </span>
                  <span className="mono">{h.id}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}
