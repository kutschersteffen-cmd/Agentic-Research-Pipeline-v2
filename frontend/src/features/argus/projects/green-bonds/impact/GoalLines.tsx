import type { GoalFigure, GoalMeasure } from "./impactApi";
import { amountText, GOAL_MEASURES } from "./words";

const NOTES: Record<GoalFigure["kind"], (f: GoalFigure) => string> = {
  counted: () => "",
  average: (f) => `. Divided by ${amountText(f.years)} years`,
  upper_limit: (f) => `. Financed part not stated, so an upper limit${f.years === 1 ? "" : `; divided by ${amountText(f.years)} years`}`,
};
const sum = (figures: GoalFigure[]) => figures.reduce((total, f) => total + f.amount, 0);

/** What the reports measure for other goals than CO₂: one line for each measure, what counts apart from what is only an upper limit. */
export function GoalLines({ figures, open }: { figures: GoalFigure[]; open?: boolean }) {
  return (Object.keys(GOAL_MEASURES) as GoalMeasure[]).map((measure) => {
    const own = figures.filter((f) => f.measure === measure).sort((a, b) => Number(a.kind === "upper_limit") - Number(b.kind === "upper_limit") || b.amount - a.amount);
    if (own.length === 0) return null;
    const { name, unit } = GOAL_MEASURES[measure];
    const known = own.filter((f) => f.kind !== "upper_limit");
    const limits = own.filter((f) => f.kind === "upper_limit");
    return (
      <details key={measure} className="gbi-line" open={open}>
        <summary>
          {name}: {known.length > 0 && <><span className="mono">{amountText(sum(known))}</span> {unit}</>}
          {limits.length > 0 && <>{known.length > 0 && ", and "}at most <span className="mono">{amountText(sum(limits))}</span> {known.length > 0 ? "more" : unit}</>}
        </summary>
        <table className="plain-table">
          <thead><tr><th scope="col">Bond</th><th scope="col" className="gbo-num">In the report</th><th scope="col" className="gbo-num">Held part</th></tr></thead>
          <tbody>
            {own.map((f) => (
              <tr key={`${f.security_id}:${f.ref}`}>
                <td>{f.bond}<small className="muted gbo-under">{f.label}, page {f.page}{NOTES[f.kind](f)}</small></td>
                <td className="mono gbo-num">{amountText(f.stated)}</td><td className="mono gbo-num">{f.kind === "upper_limit" && "≤ "}{amountText(f.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    );
  });
}
