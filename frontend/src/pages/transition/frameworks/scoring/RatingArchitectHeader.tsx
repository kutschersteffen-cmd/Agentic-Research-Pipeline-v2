import type { Scoring } from "../../../../lib/frameworks";
import { ArchitectureBlueprint } from "./ArchitectureBlueprint";

const ARCHITECTURES: Array<{ id: Scoring["architecture"]; label: string; hint: string }> = [
  { id: "pillar", label: "Multi-Pillar", hint: "Weighted / Power Mean / Matrix / Notching / Ladder" },
  { id: "flat", label: "Flat Checklist", hint: "Unweighted pass/fail + mandatory safeguard gate" },
  { id: "staged", label: "Staged Maturity", hint: "Sequential non-compensatory level staircase" },
  { id: "canvas", label: "Visual Canvas (DAG)", hint: "Free-form node-and-wire graph with cycle guard" },
];

const PARADIGMS: Array<{ id: Scoring["paradigm"]; label: string; desc: string }> = [
  { id: "weighted", label: "Weighted Mean", desc: "Fully compensatory linear average across pillars." },
  { id: "powermean", label: "Power Mean (M_p)", desc: "Continuously tunes substitutability via parameter p (p=1 linear, p=0 geometric, p<0 penalizes laggards)." },
  { id: "matrix", label: "2D Matrix", desc: "Cross-tabulates two primary dimensions and penalizes ambition/execution divergence." },
  { id: "notching", label: "Baseline + Notching", desc: "Applies discrete weak-pillar penalties and leader bonuses to a baseline score." },
  { id: "ladder", label: "Gated Ladder", desc: "Caps overall score whenever the weakest pillar breaches a floor threshold." },
];

export function RatingArchitectHeader({
  scoring,
  change,
  locked,
}: {
  scoring: Scoring;
  change: (s: Scoring) => void;
  locked: boolean;
}) {
  const arch = scoring.architecture ?? "pillar";
  const paradigm = scoring.paradigm ?? "weighted";
  const flatCfg = scoring.flat_config ?? { mode: "pct" as const, mandatory_policy: "flag" as const, mandatory_cap: 45, mandatory_override_grade: null };
  const stagedCfg = scoring.staged_config ?? { stages: 4, unlock_pct: 75, require_mandatory_per_stage: true };
  const pVal = scoring.power_mean_p ?? 1;

  return (
    <section aria-label="Rating Architect" className="ra-header-grid">
      <div className="ra-controls">
        <div>
          <h2>01 · Rating Architecture</h2>
          <p className="help-text">Choose how indicators synthesize into the final rating.</p>
          <div className="ra-pill-row" role="group" aria-label="Rating architecture">
            {ARCHITECTURES.map((a) => (
              <button
                key={a.id}
                type="button"
                className="ra-pill"
                aria-pressed={arch === a.id}
                disabled={locked}
                title={a.hint}
                onClick={() =>
                  change({
                    ...scoring,
                    architecture: a.id,
                    canvas_graph:
                      a.id === "canvas" && !scoring.canvas_graph
                        ? { nodes: [{ id: "n_bkt", kind: "bucket", label: "Rating Scale Output", x: 520, y: 120, config: {} }], edges: [] }
                        : scoring.canvas_graph,
                  })
                }
              >
                {a.label}
              </button>
            ))}
          </div>
        </div>

        {arch === "pillar" && (
          <div>
            <h2>02 · Synthesis Paradigm</h2>
            <div className="ra-pill-row" role="group" aria-label="Synthesis paradigm">
              {PARADIGMS.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  className="ra-pill"
                  aria-pressed={paradigm === m.id}
                  disabled={locked}
                  title={m.desc}
                  onClick={() => change({ ...scoring, paradigm: m.id })}
                >
                  {m.label}
                </button>
              ))}
            </div>
            <p className="help-text" style={{ marginTop: 6 }}>
              {PARADIGMS.find((m) => m.id === paradigm)?.desc}
            </p>
            {paradigm === "powermean" && (
              <label className="field-label" style={{ maxWidth: 260, marginTop: 8 }}>
                Power Mean parameter p = {pVal}
                <input
                  type="range"
                  aria-label="Power Mean p"
                  min={-2}
                  max={2}
                  step={0.5}
                  value={pVal}
                  disabled={locked}
                  onChange={(e) => change({ ...scoring, power_mean_p: Number(e.target.value) })}
                />
              </label>
            )}
          </div>
        )}

        {arch === "flat" && (
          <div className="ra-inline-fields">
            <label className="field-label">
              Mandatory breach policy
              <select
                aria-label="Mandatory breach policy"
                value={flatCfg.mandatory_policy}
                disabled={locked}
                onChange={(e) =>
                  change({
                    ...scoring,
                    flat_config: { ...flatCfg, mandatory_policy: e.target.value as "flag" | "cap" | "override" },
                  })
                }
              >
                <option value="flag">Flag only</option>
                <option value="cap">Cap score</option>
                <option value="override">Override grade</option>
              </select>
            </label>
            {flatCfg.mandatory_policy === "cap" && (
              <label className="field-label">
                Mandatory cap
                <input
                  type="number"
                  aria-label="Mandatory cap"
                  value={flatCfg.mandatory_cap}
                  disabled={locked}
                  onChange={(e) => change({ ...scoring, flat_config: { ...flatCfg, mandatory_cap: Number(e.target.value) } })}
                />
              </label>
            )}
          </div>
        )}

        {arch === "staged" && (
          <div className="ra-inline-fields">
            <label className="field-label">
              Maturity stages
              <input
                type="number"
                aria-label="Maturity stages"
                min={2}
                max={6}
                value={stagedCfg.stages}
                disabled={locked}
                onChange={(e) => change({ ...scoring, staged_config: { ...stagedCfg, stages: Number(e.target.value) } })}
              />
            </label>
            <label className="field-label">
              Stage unlock threshold (%)
              <input
                type="number"
                aria-label="Stage unlock threshold"
                min={50}
                max={100}
                value={stagedCfg.unlock_pct}
                disabled={locked}
                onChange={(e) => change({ ...scoring, staged_config: { ...stagedCfg, unlock_pct: Number(e.target.value) } })}
              />
            </label>
          </div>
        )}
      </div>

      <ArchitectureBlueprint scoring={scoring} />
    </section>
  );
}
