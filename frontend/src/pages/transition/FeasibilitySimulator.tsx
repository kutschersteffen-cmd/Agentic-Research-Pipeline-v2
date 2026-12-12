import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  DEFAULT_FEASIBILITY_CONFIG, PILLARS, PILLAR_LABEL, companyFeasibility,
  type BarrierPillar, type FeasibilityConfig,
} from "../../lib/transitionFeasibility";
import { workbench, type Rating } from "../../lib/transitionWorkbench";

const RATINGS: readonly Rating[] = ["H", "M", "L"];

function fmtDelta(d: number): { text: string; cls: string } {
  const r = Math.round(d * 10) / 10;
  if (r > 0) return { text: `+${r.toFixed(1)}`, cls: "ti-delta-pos" };
  if (r < 0) return { text: r.toFixed(1), cls: "ti-delta-neg" };
  return { text: "0.0", cls: "ti-delta-zero" };
}

/** Live 4-pillar feasibility weight & binding-constraint simulator (spec transition-intel-4stage-flow §5). */
export function FeasibilitySimulator({ projectId }: { projectId: string }) {
  const [config, setConfig] = useState<FeasibilityConfig>(DEFAULT_FEASIBILITY_CONFIG);
  const analysisQ = useQuery({
    queryKey: ["transition", "analysis", projectId],
    queryFn: () => workbench.analysis(projectId),
  });
  const matrixQ = useQuery({
    queryKey: ["transition", "matrix", projectId],
    queryFn: () => workbench.matrix(projectId),
  });

  const setWeight = (p: BarrierPillar, val: number) =>
    setConfig((c) => ({ ...c, weights: { ...c.weights, [p]: val } }));
  const setRatingScore = (r: Rating, val: number) => {
    if (!Number.isFinite(val)) return;
    setConfig((c) => ({ ...c, ratingScores: { ...c.ratingScores, [r]: Math.max(0, Math.min(100, val)) } }));
  };

  const companies = analysisQ.data?.companies ?? [];

  return (
    <div className="ti-sim-grid">
      <section className="card ti-card ti-sim-controls" aria-labelledby="ti-sim-controls-h">
        <div className="ti-quadrant-head">
          <h2 id="ti-sim-controls-h">4-pillar feasibility controls</h2>
          <button
            type="button"
            className="secondary"
            onClick={() => setConfig(DEFAULT_FEASIBILITY_CONFIG)}
          >
            Reset defaults
          </button>
        </div>

        <label className="ti-sim-slider-row">
          <span className="ti-sim-slider-head">
            <span>Binding-constraint penalty</span>
            <span className="mono">{config.bindingBlend}%</span>
          </span>
          <input
            type="range"
            min={0}
            max={100}
            value={config.bindingBlend}
            aria-label="Binding-constraint penalty"
            onChange={(e) => setConfig((c) => ({ ...c, bindingBlend: Number(e.target.value) }))}
          />
        </label>

        <div className="ti-sim-weights">
          {PILLARS.map((p) => (
            <label key={p} className="ti-sim-slider-row">
              <span className="ti-sim-slider-head">
                <span>{PILLAR_LABEL[p]} weight</span>
                <span className="mono">{config.weights[p]}</span>
              </span>
              <input
                type="range"
                min={0}
                max={100}
                value={config.weights[p]}
                aria-label={`${PILLAR_LABEL[p]} weight`}
                onChange={(e) => setWeight(p, Number(e.target.value))}
              />
            </label>
          ))}
        </div>

        <div className="ti-sim-scores">
          {RATINGS.map((r) => (
            <label key={r} className="ti-field">
              {r} score
              <input
                type="number"
                min={0}
                max={100}
                value={config.ratingScores[r]}
                aria-label={`${r} score`}
                onChange={(e) => setRatingScore(r, Number(e.target.value))}
              />
            </label>
          ))}
        </div>
      </section>

      <section className="card ti-card" aria-labelledby="ti-sim-impact-h">
        <div className="ti-quadrant-head">
          <h2 id="ti-sim-impact-h">Portfolio feasibility impact</h2>
          <span className="muted ti-sub">Updates live as you adjust weights</span>
        </div>
        {(analysisQ.isError || matrixQ.isError) && (
          <p className="error-text" role="alert">{((analysisQ.error ?? matrixQ.error) as Error).message}</p>
        )}
        {analysisQ.isPending && <p className="muted" role="status">Loading…</p>}
        {analysisQ.data && companies.length === 0 && (
          <p className="muted">No issuers in scope yet to simulate.</p>
        )}
        {companies.length > 0 && (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Issuer</th>
                  <th>Baseline</th>
                  <th>Simulated</th>
                  <th>Delta</th>
                  <th>Binding pillar</th>
                </tr>
              </thead>
              <tbody>
                {companies.map((c) => {
                  const base = companyFeasibility(c, matrixQ.data, DEFAULT_FEASIBILITY_CONFIG);
                  const sim = companyFeasibility(c, matrixQ.data, config);
                  const delta = fmtDelta(sim.score - base.score);
                  return (
                    <tr key={c.issuer_ref} data-testid={`sim-row-${c.issuer_ref}`}>
                      <td>
                        <span>{c.company}</span>
                        <div className="muted ti-sub">{[c.sector, c.region].filter(Boolean).join(" · ")}</div>
                      </td>
                      <td className="mono">{base.score.toFixed(1)}</td>
                      <td className="mono">{sim.score.toFixed(1)}</td>
                      <td className={`mono ${delta.cls}`}>{delta.text}</td>
                      <td>{sim.bindingPillar ? PILLAR_LABEL[sim.bindingPillar] : "None"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
