import "./funnel.css";
import { perDot } from "./funnelState";
import { layDots } from "./layout";

/** The line below a strip: what a dot is. */
const dotLine = (companies: number): string => {
  const each = perDot(companies);
  return each === 1 ? "One dot is one company." : `One dot is ${each} companies.`;
};

/**
 * A still strip of dots for one stage: `companies` come in, `goOn` of them go on (blue), the others stay grey. It narrows to the right.
 * Search shows it between its stages; the growing funnel of Run is `FunnelDots`.
 */
export function FunnelStrip({ companies, goOn, total = companies, width, height = 56, label }: { companies: number; goOn: number; /** all companies of the funnel: a stage with half of them is half as wide */ total?: number; width: number; height?: number; label?: string }) {
  const each = perDot(total);
  const into = Math.ceil(companies / each), stay = Math.min(Math.round(goOn / each), into);
  const { dots, size } = layDots(into, stay, Math.max(1, width), height, Math.max(1, Math.ceil(total / each)));
  return (
    <figure className="tl-strip">
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label ?? `${goOn} of ${companies} companies go on`}>
        {dots.map((d, k) => <circle key={k} className={k < stay ? "tl-dot on" : "tl-dot out"} cx={d.x} cy={height / 2 + d.y} r={Math.max(0.9, size * 0.32)} />)}
      </svg>
      <figcaption className="muted">{dotLine(total)}</figcaption>
    </figure>
  );
}
