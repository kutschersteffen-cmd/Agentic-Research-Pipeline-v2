// The widgets of the views ESG, Financed emissions and Exclusions that show more than one grouping of the holdings.
import type { S } from "../../../types";
import { ruleName } from "./exclusions";
import { NO_FIGURES, excludes, type Measure, type Position, type Rule } from "./figures";
import { formatCount, formatSmallShare, formatTonnes } from "./format";
import type { OwnContent } from "./WidgetBoard";
import { COMPARED_BY, SECTOR, SIDE_COLORS, comparedColumns, contentOf, inPercent, joinedRows, largestFirst, measureColumns, sideColumns, withRated, type Content, type OpenRow, type PortfolioWidget, type Side, type WidgetRow } from "./widgets";

type History = S["EmissionsHistory"];
export type Simulation = { rules: Rule[]; out: Position[]; after: Position[] };

/** The content of the widgets that a view does not group by itself, for the page and for a file. */
export function ownContentOf(sides: Side[], histories: History[], simulation: Simulation): OwnContent {
  return (widget, onOpen) => {
    switch (widget.id) {
      case "e4": return lowestScores(sides, widget, onOpen);
      case "t": return overTime(histories, sides);
      case "f3": return emissionsByCompany(sides, widget, onOpen);
      case "x1": return beforeAndAfter(sides, simulation.after, widget);
      case "x2": return excludedCompanies(sides[0], simulation, widget, onOpen);
      default: return null;
    }
  };
}

/** Rows chosen by the view, in the order it gives them, without a scatter chart or a split. */
function chosenRows(sides: Side[], widget: PortfolioWidget, onOpen: OpenRow | undefined, rows: WidgetRow[], own: { measures: Measure[]; columns: Content["columns"]; limit: number; additive?: boolean }): Content {
  const { additive = true, limit, ...rest } = own;
  const content = contentOf(sides, widget, onOpen, rows);
  return {
    ...content,
    ...rest,
    offer: { compared: sides.length, additive },
    figure: { ...content.figure, scatter: undefined, additive: additive && content.figure.additive, limit },
  };
}

const LOWEST = { bars: 10, rows: 60, compared: 12 };

function lowestScores(sides: Side[], widget: PortfolioWidget, onOpen?: OpenRow): Content {
  const score = (row: WidgetRow) => row.positions[0].esg ?? Infinity;
  const rated = joinedRows(sides, "company").filter((row) => row.positions[0].esg != null).sort((a, b) => score(a) - score(b));
  if (sides.length === 1) {
    const content = chosenRows(sides, widget, onOpen, rated.slice(0, LOWEST.rows), { measures: ["esg"], columns: [SECTOR, ...measureColumns("company", ["weight", "esg"])], limit: LOWEST.bars, additive: false });
    return { ...content, subtitle: withRated(content.subtitle, sides[0].positions) };
  }
  const content = chosenRows(sides, widget, onOpen, rated.slice(0, LOWEST.compared), {
    measures: ["weight", "market_value"],
    columns: [SECTOR, ...measureColumns("company", ["esg"]), ...comparedColumns("company", widget.measure, sides)],
    limit: LOWEST.compared,
    additive: false,
  });
  return widget.measure === "weight" ? { ...content, figure: { ...content.figure, format: formatSmallShare } } : content;
}

const MOST_BARS = 15;

function emissionsByCompany(sides: Side[], widget: PortfolioWidget, onOpen?: OpenRow): Content {
  const known = joinedRows(sides, "company").filter((row) => row.positions[0].financed_12 != null);
  const measures: Measure[] = ["financed_emissions"];
  if (sides.length > 1) {
    const distance = ({ sides: [a, b] }: WidgetRow) => Math.abs((a.financed_emissions ?? 0) - (b.financed_emissions ?? 0));
    return chosenRows(sides, widget, onOpen, known.sort((a, b) => distance(b) - distance(a)), { measures, columns: [SECTOR, ...comparedColumns("company", widget.measure, sides)], limit: MOST_BARS });
  }
  const whole = known.reduce((total, row) => total + (row.figures.financed_emissions ?? 0), 0);
  const share = (row: WidgetRow) => (whole ? (row.figures.financed_emissions ?? 0) / whole : null);
  return chosenRows(sides, widget, onOpen, largestFirst(known, "financed_emissions"), {
    measures,
    columns: [
      SECTOR,
      ...measureColumns("company", ["market_value", "per_eur_m", "financed_emissions"]),
      { label: "Share", fileLabel: "Share of the financed emissions (%)", figure: true, text: (row) => formatSmallShare(share(row)), value: (row) => inPercent(share(row)) },
    ],
    limit: MOST_BARS,
  });
}

/** Those with at least two months, so that there is a line to draw. */
export const withLine = (histories: History[]) => histories.filter((h) => h.points.length > 1);

/** One line per portfolio, one column per month. */
function overTime(histories: History[], sides: Side[]): Content {
  const compared = sides.length > 1;
  const lines = withLine(histories);
  const noLine = histories.find((h) => !lines.includes(h));
  const months = [...new Set(lines.flatMap((h) => h.points.map((p) => p.as_of.slice(0, 7))))].sort();
  const tonnes = new Map(lines.map((h) => [h.portfolio_id, new Map(h.points.map((p) => [p.as_of.slice(0, 7), p.financed_emissions_tco2e]))]));
  const at = (id: string, month: string) => tonnes.get(id)?.get(month) ?? null;
  return {
    subtitle: "Financed emissions in tCO2e, Scope 1 + 2",
    figure: {
      title: "Financed emissions by month",
      rows: months.map((month) => ({ key: month, label: month, values: lines.map((h) => at(h.portfolio_id, month)) })),
      series: lines.map((h) => ({ name: h.name, color: compared ? SIDE_COLORS[sides.findIndex((side) => side.name === h.name)] : lines.indexOf(h) % 6 })),
      format: formatTonnes,
      ordered: true,
      overTime: true,
      compared: true,
    },
    name: "Portfolio",
    rows: lines.map((h) => ({ key: h.portfolio_id, label: h.name, positions: [], figures: NO_FIGURES, sides: [], held: [] })),
    columns: months.map((month) => ({ label: month, fileLabel: `${month} (tCO2e)`, figure: true, text: (row) => formatCount(at(row.key, month)), value: (row) => at(row.key, month) })),
    offer: { compared: lines.length, overTime: true },
    measures: ["financed_emissions"],
    comparedBy: lines.length > 1 ? (compared ? COMPARED_BY : "The portfolios") : undefined,
    note: noLine && `Only one month is loaded for ${noLine.name}.`,
  };
}

const [BEFORE, AFTER] = [0, 2];

/** The first portfolio before and after the rules, and the second one as it is. */
export function simulatedSides([first, ...others]: Side[], after: Position[]): Side[] {
  return [{ name: "Before", positions: first.positions, color: BEFORE }, { name: "After", positions: after, color: AFTER }, ...others.map((side) => ({ ...side, color: SIDE_COLORS[1] }))];
}

function beforeAndAfter(sides: Side[], after: Position[], widget: PortfolioWidget): Content {
  const columns = simulatedSides(sides, after);
  const content = contentOf(columns, widget);
  return {
    ...content,
    figure: { ...content.figure, scatter: undefined, limit: 20 },
    columns: sideColumns("sector", "weight", columns),
    offer: { compared: columns.length, additive: true },
    measures: ["weight"],
    comparedBy: "Before and after",
  };
}

/** Which companies the rules take out, with their weight in the portfolio as it is. */
function excludedCompanies(side: Side, { rules, out }: Simulation, widget: PortfolioWidget, onOpen?: OpenRow): Content {
  const keys = new Set(out.map((p) => p.key));
  const rows = largestFirst(joinedRows([side], "company").filter((row) => keys.has(row.key)), widget.measure);
  const hit = ({ positions: [p] }: WidgetRow) => rules.filter((rule) => excludes(rule, p)).map((rule) => ruleName(rule, side.positions)).join(", ");
  return chosenRows([side], widget, onOpen, rows, {
    measures: ["weight", "financed_emissions"],
    columns: [{ label: "Rule", fileLabel: "Rule", text: hit, value: hit }, SECTOR, ...measureColumns("company", ["weight", "financed_emissions"])],
    limit: MOST_BARS,
  });
}
