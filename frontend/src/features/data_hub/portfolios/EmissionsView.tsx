import type { S } from "../../../types";
import { totals } from "./figures";
import { formatCount, formatIntensity } from "./format";
import { withLine } from "./viewWidgets";
import { WidgetBoard, type SharedBoard } from "./WidgetBoard";
import type { PortfolioWidget, Side } from "./widgets";
import { LoadError } from "../../../components/LoadError";

type History = { data: S["EmissionsHistory"][]; isPending: boolean; isError: boolean };
/** The figures over time of one or two portfolios as one read. */
export const joinedHistories = (reads: { data?: S["EmissionsHistory"][]; isPending: boolean; isError: boolean }[]): History =>
  ({ data: reads.flatMap((r) => r.data ?? []), isPending: reads.some((r) => r.isPending), isError: reads.some((r) => r.isError) });

export function EmissionsView({ board, widgets, onChange, scope3, onScope3, history }: {
  board: SharedBoard;
  widgets: PortfolioWidget[];
  onChange: (widgets: PortfolioWidget[]) => void;
  scope3: boolean;
  onScope3: (scope3: boolean) => void;
  history: History;
}) {
  const hasLine = withLine(history.data).length > 0;
  return (
    <>
      <Scopes sides={board.sides} scope3={scope3} onChange={onScope3} />
      <WidgetBoard
        {...board}
        widgets={widgets}
        onChange={onChange}
        drawn={(widget, grip) => (widget.id !== "t" || hasLine ? null : (
          <section className="wg" aria-label={widget.title}>
            <header className="wg-head">{grip}<div><h2>{widget.title}</h2></div></header>
            <WhyNoLine history={history} />
          </section>
        ))}
      />
    </>
  );
}

/** Which emissions count, and what the figures are made of. */
function Scopes({ sides, scope3, onChange }: { sides: Side[]; scope3: boolean; onChange: (scope3: boolean) => void }) {
  const [first, second] = sides.map((side) => totals(side.positions));
  const unknown = sides[0].positions.filter((p) => p.financed_12 == null).length;
  return (
    <div className="pf-filters">
      <label className="pf-field">Scopes
        <select value={scope3 ? "123" : "12"} onChange={(e) => onChange(e.target.value === "123")}>
          <option value="12">Scope 1 + 2</option>
          <option value="123">Scope 1 + 2 + 3</option>
        </select>
      </label>
      <p className="muted">
        {"Market value ÷ EVIC × emissions, summed over the holdings (PCAF). "}
        {second
          ? `${formatIntensity(first.financed_per_eur_m)} against ${formatIntensity(second.financed_per_eur_m)} tCO2e per EUR m invested.`
          : `${formatCount(first.financed_emissions_tco2e)} tCO2e in total, ${formatIntensity(first.financed_per_eur_m)} tCO2e per EUR m invested. Holdings without data are left out, not counted as zero (${formatCount(unknown)}).`}
      </p>
    </div>
  );
}

/** Why there is no line over time. */
function WhyNoLine({ history }: { history: History }) {
  if (history.isError) return <LoadError what="The figures over time" />;
  if (history.isPending) return <p className="muted pf-line-to-come loading" role="status">Loading the figures over time…</p>;
  return <p className="muted">Only one month is loaded. The line appears from the second month on.</p>;
}
