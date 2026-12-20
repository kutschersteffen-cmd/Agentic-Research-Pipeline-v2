import type { Scoring } from "../../../../lib/frameworks";

const ARCH_NOTES: Record<string, { title: string; summary: string; formula: string }> = {
  flat: {
    title: "Flat Checklist Architecture",
    summary: "All criteria evaluated equally on a flat pass/fail plane, with mandatory safeguard gates (Flag, Cap, or Override).",
    formula: "Score = ScaleMin + (Passed / Total) × (ScaleMax − ScaleMin)",
  },
  staged: {
    title: "Staged Maturity Staircase",
    summary: "Sequential non-compensatory levels: failing an earlier stage's unlock % locks all higher maturity tiers.",
    formula: "Unlocked(L) ⇔ Unlocked(L−1) ∧ Pass%(L) ≥ Unlock%",
  },
  pillar: {
    title: "Multi-Pillar Synthesis Hierarchy",
    summary: "Indicators roll up into weighted pillars, then synthesize via Weighted Mean, Power Mean M_p, 2D Matrix, Notching, or Gated Ladder.",
    formula: "M_p(x) = ( Σ w_i · x_i^p )^(1/p)",
  },
  canvas: {
    title: "Visual Rating Canvas (DAG)",
    summary: "Directed acyclic graph combining Indicator, Group, Logic (AND/OR/MIN/MAX), Conditional Rule (main/cond ports), and Rating Bucket nodes.",
    formula: "Topological Evaluation (Kahn Cycle Guard)",
  },
};

export function ArchitectureBlueprint({ scoring }: { scoring: Scoring }) {
  const arch = scoring.architecture ?? "pillar";
  const paradigm = scoring.paradigm ?? "weighted";
  const p = scoring.power_mean_p ?? 1;
  const info = ARCH_NOTES[arch] ?? ARCH_NOTES.pillar;
  const scale = scoring.scale_config ?? { min: 0, max: 100, unit: "%" };

  return (
    <aside className="ra-blueprint" aria-label="Architecture Blueprint">
      <div className="ra-bp-head">
        <span className="ra-sq" />
        <strong>{info.title}</strong>
      </div>
      <p className="muted" style={{ margin: 0, fontSize: 12 }}>{info.summary}</p>
      <svg viewBox="0 0 340 130" width="100%" height="130" role="img" aria-label={`${info.title} diagram`} className="ra-bp-svg">
        {arch === "flat" && (
          <>
            {[16, 46, 76, 106].map((y, idx) => (
              <g key={y}>
                <rect x="10" y={y - 10} width="78" height="20" rx="2" className="ra-svg-node" />
                <text x="49" y={y + 4} textAnchor="middle" className="ra-svg-txt">{idx === 0 ? "Mandatory" : `Check ${idx}`}</text>
                <line x1="88" y1={y} x2="145" y2="64" className="ra-svg-edge" />
              </g>
            ))}
            <rect x="145" y="44" width="84" height="40" rx="2" className="ra-svg-accent" />
            <text x="187" y="68" textAnchor="middle" className="ra-svg-txt">Pass % + Gate</text>
            <line x1="229" y1="64" x2="256" y2="64" className="ra-svg-edge" />
            <rect x="256" y="44" width="74" height="40" rx="2" className="ra-svg-node" />
            <text x="293" y="68" textAnchor="middle" className="ra-svg-txt">Rating Scale</text>
          </>
        )}
        {arch === "staged" && (
          <>
            {[0, 1, 2, 3].map((i) => (
              <g key={i}>
                <rect x={14 + i * 78} y={88 - i * 22} width="68" height="28" rx="2" className={i < 2 ? "ra-svg-accent" : "ra-svg-node"} />
                <text x={48 + i * 78} y={106 - i * 22} textAnchor="middle" className="ra-svg-txt">Stage {i + 1}</text>
                {i < 3 && <line x1={82 + i * 78} y1={102 - i * 22} x2={92 + i * 78} y2={80 - i * 22} className="ra-svg-edge" />}
              </g>
            ))}
          </>
        )}
        {arch === "pillar" && (
          <>
            {[24, 64, 104].map((y, idx) => (
              <g key={y}>
                <rect x="10" y={y - 12} width="84" height="24" rx="2" className="ra-svg-node" />
                <text x="52" y={y + 4} textAnchor="middle" className="ra-svg-txt">Pillar {idx + 1}</text>
                <line x1="94" y1={y} x2="140" y2="64" className="ra-svg-edge" />
              </g>
            ))}
            <rect x="140" y="40" width="96" height="48" rx="2" className="ra-svg-accent" />
            <text x="188" y="61" textAnchor="middle" className="ra-svg-txt">{paradigm.toUpperCase()}</text>
            <text x="188" y="76" textAnchor="middle" className="ra-svg-sub">{paradigm === "powermean" ? `p = ${p}` : "Synthesis"}</text>
            <line x1="236" y1="64" x2="260" y2="64" className="ra-svg-edge" />
            <rect x="260" y="44" width="70" height="40" rx="2" className="ra-svg-node" />
            <text x="295" y="68" textAnchor="middle" className="ra-svg-txt">{scoring.grades.length} Bands</text>
          </>
        )}
        {arch === "canvas" && (
          <>
            <rect x="10" y="20" width="66" height="26" rx="2" className="ra-svg-node" />
            <text x="43" y="37" textAnchor="middle" className="ra-svg-txt">Indicator</text>
            <rect x="10" y="82" width="66" height="26" rx="2" className="ra-svg-node" />
            <text x="43" y="99" textAnchor="middle" className="ra-svg-txt">Cond Gate</text>
            <rect x="114" y="48" width="72" height="32" rx="2" className="ra-svg-accent" />
            <text x="150" y="68" textAnchor="middle" className="ra-svg-txt">Logic / Rule</text>
            <rect x="228" y="48" width="96" height="32" rx="2" className="ra-svg-node" />
            <text x="276" y="68" textAnchor="middle" className="ra-svg-txt">Rating Bucket</text>
            <line x1="76" y1="33" x2="114" y2="58" className="ra-svg-edge" />
            <line x1="76" y1="95" x2="114" y2="70" className="ra-svg-edge-cond" />
            <line x1="186" y1="64" x2="228" y2="64" className="ra-svg-edge" />
          </>
        )}
      </svg>
      <div className="ra-bp-meta">
        <code>{info.formula}</code>
        <span className="muted" style={{ fontSize: 11 }}>
          Scale: {scale.min}–{scale.max}{scale.unit} · {scoring.grades.length} rating labels
        </span>
      </div>
    </aside>
  );
}
