import type { ReactNode } from "react";
import { SideMark } from "./FigureTable";
import type { ExportWidget } from "./exportFile";
import { groupRows, totals } from "./figures";
import { formatCount, formatDifference, formatIntensity, formatPoints, formatRelative, formatScore, formatShare, formatVolume } from "./format";
import { SIDE_COLORS, inPercent, joinedRows, type PortfolioWidget, type Side } from "./widgets";
import { Icon } from "../../../components/Icon";

type Totals = ReturnType<typeof totals>;
/** `difference` is left out where only the relative distance says something. */
type Compared = { label: string; unit?: string; of: (t: Totals) => number | null; format: (value: number | null) => string; difference?: (value: number) => string };

const FIGURES: Compared[] = [
  { label: "Volume", of: (t) => t.market_value_eur, format: formatVolume },
  { label: "Holdings", of: (t) => t.holdings, format: formatCount, difference: formatCount },
  { label: "ESG score", unit: "of 10", of: (t) => t.esg, format: formatScore, difference: formatScore },
  { label: "WACI", unit: "tCO2e/EUR m", of: (t) => t.waci, format: formatIntensity },
  { label: "Financed emissions", unit: "tCO2e", of: (t) => t.financed_emissions_tco2e, format: formatCount },
  { label: "Per EUR m invested", unit: "tCO2e", of: (t) => t.financed_per_eur_m, format: formatIntensity },
  { label: "Emissions coverage", of: (t) => t.coverage, format: formatShare, difference: formatPoints },
];

/** The key figures of two portfolios, and how far the first is from the second. */
export function ComparedFigures({ sides }: { sides: Side[] }) {
  const [a, b] = sides.map((side) => totals(side.positions));
  const distance = ({ of, difference }: Compared) => {
    const [x, y] = [of(a), of(b)];
    return difference ? formatDifference(x, y, difference) : formatRelative(x, y);
  };
  const volumes = `The volumes differ: ${formatVolume(a.market_value_eur)} and ${formatVolume(b.market_value_eur)}. Compare emissions per EUR m invested, not the totals.`;
  return (
    <>
      <SideBySide figures={FIGURES.map((figure) => ({ label: figure.label, unit: figure.unit, values: [a, b].map((side) => figure.format(figure.of(side))), distance: distance(figure) }))} />
      <p className="muted pf-legend" title={`${sides[0].name} compared with ${sides[1].name}`}>{`Third line: ${sides[0].name} compared with ${sides[1].name}.`}</p>
      {volumesDiffer(a, b) && (
        <p className="muted pf-legend" title={volumes}>{volumes}</p>
      )}
    </>
  );
}

/** Key figures with one value per portfolio, below each other. */
export function SideBySide({ figures }: { figures: { label: string; unit?: string; values: string[]; distance?: string }[] }) {
  return (
    <dl className="key-figures pf-compared">
      {figures.map(({ label, unit, values, distance }) => (
        <div key={label}>
          <dt title={label}>{label}{unit && <small> {unit}</small>}</dt>
          {values.map((value, i) => <dd key={i}><SideMark color={SIDE_COLORS[i]} />{value}</dd>)}
          {distance !== undefined && <dd className="pf-distance">{distance}</dd>}
        </div>
      ))}
    </dl>
  );
}

const volumesDiffer = (a: Totals, b: Totals) => Math.abs(a.market_value_eur / b.market_value_eur - 1) > 0.05;

/** The strongest field, in percent of the palette colour: the text of the page stays readable on it. */
const STRONGEST = 70;
const FAINTEST = 10;

/** The weight of each sector in each region, the first portfolio minus the second. */
function differencesOf(sides: Side[]) {
  const labels = (group: "sector" | "region") => joinedRows(sides, group).sort((x, y) => (y.sides[0].weight ?? 0) - (x.sides[0].weight ?? 0)).map((row) => row.label);
  const [sectors, regions] = [labels("sector"), labels("region")];
  const weights = sides.map(({ positions }) => {
    const whole = totals(positions).market_value_eur;
    const bySector = new Map(groupRows(positions, "sector").map((row) => [row.label, new Map(groupRows(row.positions, "region").map((r) => [r.label, r.figures.market_value ?? 0]))]));
    return (sector: string, region: string) => (bySector.get(sector)?.get(region) ?? 0) / whole;
  });
  return { sectors, regions, differences: sectors.map((sector) => regions.map((region) => weights[0](sector, region) - weights[1](sector, region))) };
}

const MAP_TITLE = "Sector by region, difference in weight";

/** With two portfolios the second widget of `Sectors & regions` shows where they differ. */
export const isDifference = (widget: PortfolioWidget, sides: Side[]) => widget.id === "a2" && sides.length > 1;

export function differenceInExport(sides: Side[]): ExportWidget {
  const { sectors, regions, differences } = differencesOf(sides);
  return {
    title: MAP_TITLE,
    subtitle: `Percentage points, ${sides[0].name} minus ${sides[1].name}`,
    columns: ["Sector", ...regions],
    rows: sectors.map((sector, i) => [sector, ...differences[i].map(inPercent)]),
    chart: "heatmap",
  };
}

/** Where two portfolios differ. */
export function DifferenceMap({ sides, grip, onExport }: { sides: Side[]; grip: ReactNode; onExport: () => void }) {
  const { sectors, regions, differences } = differencesOf(sides);
  const largest = Math.max(...differences.flat().map(Math.abs));
  const field = (difference: number) => {
    const text = formatDifference(difference, 0, formatPoints).replace(" pp", "");
    if (!/[1-9]/.test(text)) return { text: "" };
    const strength = FAINTEST + ((STRONGEST - FAINTEST) * Math.abs(difference)) / largest;
    return { text, background: `color-mix(in srgb, var(--d${SIDE_COLORS[difference > 0 ? 0 : 1]}) ${strength}%, transparent)` };
  };
  return (
    <section className="wg" aria-label={MAP_TITLE}>
      <header className="wg-head">
        {grip}
        <div><h2>{MAP_TITLE}</h2></div>
        <button type="button" className="wg-button" onClick={onExport}><Icon name="Download" />Export</button>
      </header>
      <p className="wg-note">
        Percentage points. <SideMark color={SIDE_COLORS[0]} />{`more in ${sides[0].name} `}<SideMark color={SIDE_COLORS[1]} />{`more in ${sides[1].name}`}
      </p>
      <div className="table-wrap">
        <table className="data-table pf-table pf-figures pf-map">
          <thead><tr><th>Sector</th>{regions.map((region) => <th key={region} className="r">{region}</th>)}</tr></thead>
          <tbody>
            {sectors.map((sector, i) => (
              <tr key={sector}>
                <td>{sector}</td>
                {regions.map((region, j) => {
                  const { text, background } = field(differences[i][j]);
                  return <td key={region} className="r" style={{ background }}>{text}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
