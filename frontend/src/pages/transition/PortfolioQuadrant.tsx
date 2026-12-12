import {
  DEFAULT_FEASIBILITY_CONFIG, companyFeasibility, matchesQuadrantFilter, quadrantOf,
  type QuadrantFilter, type QuadrantKey,
} from "../../lib/transitionFeasibility";
import { companyHref, type CompanyRow, type Matrix } from "../../lib/transitionWorkbench";

const FILTERS: readonly [QuadrantFilter, string][] = [
  ["all", "All issuers"],
  ["credible_feasible", "Credible & feasible"],
  ["structural_headwinds", "Structural headwinds"],
  ["plan_gaps", "Plan gaps"],
];

const DOT_CLASS: Record<QuadrantKey, string> = {
  credible_feasible: "ti-q-dot-ok",
  structural_headwinds: "ti-q-dot-warn",
  laggard_supportive: "ti-q-dot-neutral",
  plan_gaps: "ti-q-dot-bad",
};

interface Props {
  companies: CompanyRow[];
  matrix: Matrix | undefined;
  projectId: string;
  filter: QuadrantFilter;
  onFilter: (next: QuadrantFilter) => void;
}

/** Linked 2D Credibility × Feasibility quadrant plot on Plan Analysis (spec transition-intel-4stage-flow §2). */
export function PortfolioQuadrant({ companies, matrix, projectId, filter, onFilter }: Props) {
  const points = companies
    .map((row) => {
      const cred = row.walk_talk.walk_pct ?? 0;
      const feas = companyFeasibility(row, matrix, DEFAULT_FEASIBILITY_CONFIG).score;
      return { row, cred, feas, quadrant: quadrantOf(cred, feas) };
    })
    .filter((p) => matchesQuadrantFilter(p.quadrant, filter));

  const xOf = (cred: number) => 56 + (Math.max(0, Math.min(100, cred)) / 100) * 664;
  const yOf = (feas: number) => 176 - (Math.max(0, Math.min(100, feas)) / 100) * 156;

  return (
    <section className="card ti-card ti-quadrant-card" aria-labelledby="ti-quadrant-title">
      <div className="ti-quadrant-head">
        <div>
          <h2 id="ti-quadrant-title">Ambition vs. real-world headroom</h2>
          <p className="muted ti-sub">Separates credible plans in supportive markets from credible plans facing structural barriers. Click any point to open the company dossier.</p>
        </div>
      </div>
      <div className="ti-quadrant-filters" role="group" aria-label="Quadrant filter">
        {FILTERS.map(([key, label]) => (
          <button
            key={key}
            type="button"
            aria-pressed={filter === key}
            onClick={() => onFilter(key)}
          >
            {label}
          </button>
        ))}
      </div>
      <svg
        className="ti-quadrant-svg"
        viewBox="0 0 760 212"
        role="img"
        aria-label="Credibility versus feasibility quadrant map"
      >
        <rect x="56" y="20" width="332" height="78" className="ti-q-bg-neutral" />
        <rect x="388" y="20" width="332" height="78" className="ti-q-bg-ok" />
        <rect x="56" y="98" width="332" height="78" className="ti-q-bg-bad" />
        <rect x="388" y="98" width="332" height="78" className="ti-q-bg-warn" />
        <line x1="56" y1="20" x2="56" y2="176" className="ti-q-axis" />
        <line x1="56" y1="176" x2="720" y2="176" className="ti-q-axis" />
        <line x1="388" y1="20" x2="388" y2="176" className="ti-q-mid" />
        <line x1="56" y1="98" x2="720" y2="98" className="ti-q-mid" />
        <text x="66" y="34" className="ti-q-label">Laggard in supportive market</text>
        <text x="398" y="34" className="ti-q-label ti-q-label-ok">Credible &amp; feasible</text>
        <text x="66" y="168" className="ti-q-label ti-q-label-bad">Structurally blocked / uncredible</text>
        <text x="710" y="168" textAnchor="end" className="ti-q-label ti-q-label-warn">Credible — structural headwinds</text>
        <text x="388" y="202" textAnchor="middle" className="ti-q-label">Plan credibility / Walk score (0 → 100)</text>
        <text x="16" y="98" textAnchor="middle" className="ti-q-label" transform="rotate(-90 16 98)">Feasibility</text>
        {points.map(({ row, cred, feas, quadrant }) => {
          const cx = xOf(cred);
          const cy = yOf(feas);
          const right = cx > 540;
          const labelY = cy < 36 ? cy + 16 : cy + 4;
          return (
            <a
              key={row.issuer_ref}
              href={companyHref(row.issuer_ref, undefined, projectId)}
              aria-label={row.company}
              className="ti-q-marker"
            >
              <circle cx={cx} cy={cy} r="6.5" className={DOT_CLASS[quadrant]} />
              <text
                x={cx + (right ? -11 : 11)}
                y={labelY}
                textAnchor={right ? "end" : "start"}
                className="ti-q-dot-label"
              >
                {`${row.company} (${Math.round(cred)}/${Math.round(feas)})`}
              </text>
            </a>
          );
        })}
      </svg>
    </section>
  );
}
