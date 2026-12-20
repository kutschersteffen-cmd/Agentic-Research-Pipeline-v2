export type WorkbenchScreen = "overview" | "builder" | "research" | "glasbox" | "review" | "portfolio";
export type BuilderStep = 1 | 2 | 3 | 4;
export type ResearchStepNum = 1 | 2 | 3 | 4 | 5;
export type DotState = "done" | "run" | "warn" | "fail" | "idle";

interface Props {
  versionLabel: string;
  screen: WorkbenchScreen;
  builderStep: BuilderStep;
  researchStep: ResearchStepNum;
  builderOpen: boolean;
  researchOpen: boolean;
  onToggleBuilder: () => void;
  onToggleResearch: () => void;
  onScreen: (s: WorkbenchScreen) => void;
  onBuilderStep: (n: BuilderStep) => void;
  onResearchStep: (n: ResearchStepNum) => void;
  stepDots: Record<BuilderStep, DotState>;
  researchDots: Record<ResearchStepNum, DotState>;
  glasboxDot: DotState;
  reviewDot: DotState;
  portfolioDot: DotState;
}

const BUILDER_STEPS: Array<[BuilderStep, string]> = [
  [1, "Define & Pre-Screen"],
  [2, "ThemeGraph"],
  [3, "Issuer Scope & Filings"],
  [4, "Analytics & Ratify"],
];

const RESEARCH_STEPS: Array<[ResearchStepNum, string]> = [
  [1, "Select Questions"],
  [2, "Design & Method"],
  [3, "Execute Research"],
  [4, "Findings & Evidence"],
  [5, "Memo & Hypothesis"],
];

/** Zone 1 — Proposal D simplified left process panel with uniform 6px 2px-radius status dots. */
export function ThemeLabLeftPane({
  versionLabel,
  screen,
  builderStep,
  researchStep,
  builderOpen,
  researchOpen,
  onToggleBuilder,
  onToggleResearch,
  onScreen,
  onBuilderStep,
  onResearchStep,
  stepDots,
  researchDots,
  glasboxDot,
  reviewDot,
  portfolioDot,
}: Props) {
  return (
    <aside className="tl-pd-left" aria-label="Theme Lab">
      <div className="tl-pd-pane-head">
        <div className="tl-pd-pane-title">
          <span className="tl-pd-pane-sq" aria-hidden="true" />
          <h2>Theme Lab</h2>
        </div>
        <span className="mono dim">{versionLabel}</span>
      </div>

      <nav className="tl-pd-scroll tl-pd-nav-body" aria-label="Theme Lab screens">
        <div className="tl-pd-nav-sec">
          <div className="tl-pd-nav-lbl">Workflow</div>

          <div className={`tl-pd-proc-row${screen === "overview" ? " on" : ""}`}>
            <button
              type="button"
              className="tl-pd-proc-btn"
              aria-current={screen === "overview" ? "page" : undefined}
              onClick={() => onScreen("overview")}
            >
              <span className="tl-pd-dot done" aria-hidden="true" />
              <span>Themes &amp; Radar</span>
            </button>
          </div>

          <div>
            <div className={`tl-pd-proc-row${screen === "builder" && !builderOpen ? " on" : ""}`}>
              <button
                type="button"
                className="tl-pd-proc-btn"
                aria-current={screen === "builder" && !builderOpen ? "page" : undefined}
                onClick={() => onScreen("builder")}
              >
                <span className={`tl-pd-dot ${stepDots[4] === "done" ? "done" : "run"}`} aria-hidden="true" />
                <span>Theme Builder</span>
              </button>
              <button
                type="button"
                className="tl-pd-chev"
                aria-label="Toggle Theme Builder steps"
                aria-expanded={builderOpen}
                onClick={onToggleBuilder}
              >
                {builderOpen ? "▾" : "▸"}
              </button>
            </div>
            {builderOpen && (
              <div className="tl-pd-tree">
                {BUILDER_STEPS.map(([n, label]) => {
                  const active = screen === "builder" && builderStep === n;
                  return (
                    <button
                      key={n}
                      type="button"
                      className={`tl-pd-sub${active ? " on" : ""}`}
                      aria-current={active ? "step" : undefined}
                      onClick={() => onBuilderStep(n)}
                    >
                      <span className={`tl-pd-dot ${stepDots[n]}`} aria-hidden="true" />
                      <span className="tl-pd-sub-num">{n}</span>
                      <span>{label}</span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          <div>
            <div className={`tl-pd-proc-row${screen === "research" && !researchOpen ? " on" : ""}`}>
              <button
                type="button"
                className="tl-pd-proc-btn"
                aria-current={screen === "research" && !researchOpen ? "page" : undefined}
                onClick={() => onScreen("research")}
              >
                <span className={`tl-pd-dot ${researchDots[3]}`} aria-hidden="true" />
                <span>Research</span>
              </button>
              <button
                type="button"
                className="tl-pd-chev"
                aria-label="Toggle Research steps"
                aria-expanded={researchOpen}
                onClick={onToggleResearch}
              >
                {researchOpen ? "▾" : "▸"}
              </button>
            </div>
            {researchOpen && (
              <div className="tl-pd-tree">
                {RESEARCH_STEPS.map(([n, label]) => {
                  const active = screen === "research" && researchStep === n;
                  return (
                    <button
                      key={n}
                      type="button"
                      className={`tl-pd-sub${active ? " on" : ""}`}
                      aria-current={active ? "step" : undefined}
                      onClick={() => onResearchStep(n)}
                    >
                      <span className={`tl-pd-dot ${researchDots[n]}`} aria-hidden="true" />
                      <span className="tl-pd-sub-num">{n}</span>
                      <span>{label}</span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        <div className="tl-pd-nav-sec">
          <div className="tl-pd-nav-lbl">Operations</div>
          <div className={`tl-pd-proc-row${screen === "glasbox" ? " on" : ""}`}>
            <button
              type="button"
              className="tl-pd-proc-btn"
              aria-current={screen === "glasbox" ? "page" : undefined}
              onClick={() => onScreen("glasbox")}
            >
              <span className={`tl-pd-dot ${glasboxDot}`} aria-hidden="true" />
              <span>Glasbox Batch</span>
            </button>
          </div>
          <div className={`tl-pd-proc-row${screen === "review" ? " on" : ""}`}>
            <button
              type="button"
              className="tl-pd-proc-btn"
              aria-current={screen === "review" ? "page" : undefined}
              onClick={() => onScreen("review")}
            >
              <span className={`tl-pd-dot ${reviewDot}`} aria-hidden="true" />
              <span>Review &amp; Overrides</span>
            </button>
          </div>
          <div className={`tl-pd-proc-row${screen === "portfolio" ? " on" : ""}`}>
            <button
              type="button"
              className="tl-pd-proc-btn"
              aria-current={screen === "portfolio" ? "page" : undefined}
              onClick={() => onScreen("portfolio")}
            >
              <span className={`tl-pd-dot ${portfolioDot}`} aria-hidden="true" />
              <span>Portfolios &amp; Export</span>
            </button>
          </div>
        </div>
      </nav>

      <div className="tl-pd-legend" aria-label="Status indicator key">
        <span><i style={{ background: "var(--pd-green)" }} />Done</span>
        <span><i style={{ background: "var(--pd-steel-700)" }} />Running</span>
        <span><i style={{ background: "var(--pd-amber-fill)" }} />Review</span>
        <span><i style={{ background: "var(--pd-red-fill)" }} />Issue</span>
      </div>
    </aside>
  );
}
