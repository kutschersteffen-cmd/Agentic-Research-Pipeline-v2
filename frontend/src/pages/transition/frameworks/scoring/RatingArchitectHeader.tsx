import type { Scoring } from "../../../../lib/frameworks";
import { ArchitectureBlueprint } from "./ArchitectureBlueprint";

const ARCHITECTURES: Array<{ id: Scoring["architecture"]; label: string; hint: string }> = [
  { id: "pillar", label: "Multi-Pillar", hint: "Weighted / Power Mean / Matrix / Notching / Ladder" },
  { id: "flat", label: "Flat Checklist", hint: "Unweighted pass/fail + mandatory safeguard gate" },
  { id: "staged", label: "Staged Maturity", hint: "Sequential non-compensatory level staircase" },
  { id: "canvas", label: "Visual Canvas (DAG)", hint: "Free-form node-and-wire graph with cycle guard" },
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
  const flatCfg = scoring.flat_config ?? { mode: "pct" as const, mandatory_policy: "flag" as const, mandatory_cap: 45, mandatory_override_grade: null };
  const stagedCfg = scoring.staged_config ?? { stages: 4, unlock_pct: 75, require_mandatory_per_stage: true };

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
          {arch !== "pillar" && (
            <p className="help-text" role="status">
              Not scored yet: architecture {arch}. You can save this draft; it cannot be submitted until the live engine supports it.
            </p>
          )}
        </div>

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
