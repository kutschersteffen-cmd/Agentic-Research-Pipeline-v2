import { HiddenRows } from "../../../components/ui/HiddenRows";
import { FacetBars } from "../../../components/ui/FacetBars";
import { Select } from "../../../components/ui/Select";
import { useMemo } from "react";
import { EditWidgetPanel } from "../../../components/charts/widget/EditWidgetPanel";
import { Widget } from "../../../components/charts/widget/Widget";
import { ONE_LINE_PER_ROW, showsParts } from "../../../components/charts/widget/figure";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { SidePanel } from "../../../components/workbench/SidePanel";
import type { ExportWidget } from "./exportFile";
import { EXTRA_COLUMNS, factColumn } from "./facts";
import { FigureTable, inFile, type FileColumn } from "./FigureTable";
import type { Measure } from "./figures";
import { formatCount, formatShare } from "./format";
import { FACETS, FIRST_ROWS, MORE_ROWS, PLACES, facetRows, listed, ordersFor, overlap, type HeldIn, type Holdings } from "./holdings";
import { COMPARED_BY, comparedColumns, figureOf, joinedRows, largestFirst, measureColumns, measureText, offerOf, subtitleOf, type OpenRow, type PortfolioWidget, type Side, type WidgetRow } from "./widgets";

const MEASURES: Measure[] = ["weight", "market_value", "financed_emissions", "esg", "waci"];
const COMPARED_MEASURES = MEASURES.slice(0, 3);
/** The bars of a chart that stands alone. */
const MOST_BARS = 25;

const place = (label: string, id: "sector" | "country"): FileColumn<WidgetRow> =>
  ({ label, fileLabel: label, text: (row) => row.positions[0][id], value: (row) => row.positions[0][id] });

/** What the Holdings view shows, for the page and for a file. */
export function holdingsShown(sides: Side[], holdings: Holdings, onOpen?: OpenRow) {
  const compared = sides.length > 1;
  const { columns, widget } = holdings;
  const rows = listed(joinedRows(sides, "company"), holdings, sides.map((side) => side.name));
  const parts = widget.show === "chart" && showsParts(widget.chart);
  const measures = (compared ? COMPARED_MEASURES : MEASURES).filter((m) => !parts || measureText("company", m).additive);
  const measure = measures.includes(widget.measure) ? widget.measure : measures[0];
  const title = widget.title || `Holdings, ${formatCount(rows.length)}`;
  const settings: PortfolioWidget = { id: "h", group: "company", split_by: null, width: 6, ...widget, title, measure };
  const extra = EXTRA_COLUMNS.filter((fact) => columns.includes(fact.id)).map(factColumn);
  const own = [place("Sector", "sector"), place("Country", "country")];
  return {
    rows,
    measures,
    settings,
    subtitle: subtitleOf(settings, sides.length),
    columns: compared
      ? [...own, ...extra, ...comparedColumns("company", measure, sides)]
      : [...own, ...measureColumns("company", ["market_value", "weight", "esg", "waci", "financed_emissions"]), ...extra],
    figure: { ...figureOf(sides, settings, onOpen, largestFirst(rows, measure)), limit: MOST_BARS },
  };
}

export function holdingsInExport(sides: Side[], holdings: Holdings): ExportWidget {
  const { rows, settings, subtitle, columns, figure } = holdingsShown(sides, holdings);
  return { title: settings.title, subtitle, ...inFile("Company", rows, columns), chart: settings.chart, figure };
}

export function HoldingsView({ sides, holdings, onChange, values, editing, onEdit, onExport, onOpen, onColumns, onSend }: {
  sides: Side[];
  holdings: Holdings;
  onChange: (holdings: Holdings) => void;
  /** Write the numbers on the charts. */
  values: boolean;
  editing: boolean;
  onEdit: (open: boolean) => void;
  onExport: () => void;
  onOpen: OpenRow;
  onColumns: () => void;
  onSend: () => void;
}) {
  const { rows, measures, settings, subtitle, columns, figure } = useMemo(() => holdingsShown(sides, holdings, onOpen), [sides, holdings, onOpen]);
  const change = (widget: Partial<Holdings["widget"]>) => onChange({ ...holdings, widget: { ...holdings.widget, ...widget } });
  const compared = sides.length > 1;
  const isTable = settings.show === "table";
  const left = rows.length - holdings.shown;
  const all = useMemo(() => joinedRows(sides, "company").length, [sides]);
  const barsLeftOut = !isTable && ONE_LINE_PER_ROW.includes(settings.chart) && rows.length > MOST_BARS;
  return (
    <>
      {compared && <Overlap sides={sides} />}
      <HoldingsFilters sides={sides} holdings={holdings} onChange={(next) => onChange({ ...holdings, ...next, shown: FIRST_ROWS })} />
      {rows.length === 0 ? <p className="muted" role="status">No holdings match.</p> : (
        <Widget
          title={settings.title}
          subtitle={subtitle}
          show={settings.show}
          onShow={(show) => change({ show })}
          chart={settings.chart}
          figure={figure}
          values={values}
          table={<FigureTable name="Company" rows={rows.slice(0, holdings.shown)} columns={columns} onOpen={(row) => onOpen("company", row)} />}
          editing={editing}
          onEdit={() => onEdit(!editing)}
          onExport={onExport}
          note={barsLeftOut ? `Shown: the ${MOST_BARS} largest of ${formatCount(rows.length)}.` : undefined}
        />
      )}
      <HiddenRows hidden={all - rows.length} unit={["company is", "companies are"]} onShowAll={() => onChange({ ...holdings, search: "", sector: "", region: "", country: "", heldIn: "either", shown: FIRST_ROWS })} />
      <div className="pf-filters">
        {isTable && left > 0 && (
          <button type="button" onClick={() => onChange({ ...holdings, shown: holdings.shown + MORE_ROWS })}>{`Show ${Math.min(MORE_ROWS, left)} more`}</button>
        )}
        <button type="button" onClick={onColumns}>Columns and views</button>
        <button type="button" disabled={sendable(rows).length === 0} onClick={onSend}>{`Send ${formatCount(sendable(rows).length)} ${sendable(rows).length === 1 ? "company" : "companies"} to …`}</button>
      </div>
      {editing && (
        <SidePanel title="Edit widget" tab="Widget" onClose={() => onEdit(false)}>
          <EditWidgetPanel
            settings={{ title: settings.title, show: settings.show, chart: settings.chart, measure: settings.measure, splitBy: null }}
            onChange={({ splitBy: _, ...next }) => change(next as Partial<Holdings["widget"]>)}
            offer={offerOf("company", sides.length)}
            measures={measures.map((m) => ({ id: m, label: measureText("company", m).label }))}
            splits={[]}
            comparedBy={compared ? COMPARED_BY : undefined}
            onDone={() => onEdit(false)}
          />
        </SidePanel>
      )}
    </>
  );
}

/** The companies that other areas know, by their registry id, else by their universe id; cash and unknown securities are not among them. */
export const sendable = (rows: WidgetRow[]) => rows.flatMap(({ positions: [p] }) => p.company_id ?? p.universe_keys[0] ?? []);

function Overlap({ sides }: { sides: Side[] }) {
  const { weight, both, first, second } = useMemo(() => overlap(joinedRows(sides, "company")), [sides]);
  return (
    <KeyFigures
      figures={[
        { label: "Overlap", value: formatShare(weight), unit: "of the weight is the same" },
        { label: "In both", value: formatCount(both), unit: "companies" },
        { label: `Only in ${sides[0].name}`, value: formatCount(first), unit: "companies" },
        { label: `Only in ${sides[1].name}`, value: formatCount(second), unit: "companies" },
      ]}
    />
  );
}

function HoldingsFilters({ sides, holdings, onChange }: { sides: Side[]; holdings: Holdings; onChange: (change: Partial<Holdings>) => void }) {
  const names = useMemo(() => sides.map((side) => side.name), [sides]);
  const joined = useMemo(() => joinedRows(sides, "company"), [sides]);
  const positions = sides.flatMap((side) => side.positions);
  const orders = ordersFor(names);
  const facets = useMemo(() => FACETS.map((f) => ({ ...f, rows: facetRows(joined, holdings, names, f.id) })), [joined, holdings, names]);
  const held: Record<HeldIn, string> = { either: "Either portfolio", both: "Both portfolios", first: `Only ${names[0]}`, second: `Only ${names[1]}` };
  return (
    <>
    <div className="pf-filters">
      <label className="pf-field">Search
        <input type="search" placeholder="Company" value={holdings.search} onChange={(e) => onChange({ search: e.target.value })} />
      </label>
      {names.length > 1 && (
        <label className="pf-field">Held in
          <Select value={holdings.heldIn} options={Object.entries(held).map(([id, label]) => ({ value: id as HeldIn, label }))} onChange={(heldIn) => onChange({ heldIn })} />
        </label>
      )}
      {PLACES.filter(({ id }) => id === "region").map(({ id, label }) => (
        <label className="pf-field" key={id}>{label}
          {/* a value chosen on another portfolio stays, also when this one has nothing there */}
          <Select value={holdings[id]} onChange={(value) => onChange({ [id]: value })}
            options={[{ value: "", label: "All" }, ...[...new Set([...positions.map((p) => p[id]), ...(holdings[id] ? [holdings[id]] : [])])].sort().map((value) => ({ value, label: value }))]} />
        </label>
      ))}
      <label className="pf-field">Sort by
        <Select value={orders.some((o) => o.id === holdings.sortBy) ? holdings.sortBy : orders[0].id} options={orders.map((o) => ({ value: o.id, label: o.label }))} onChange={(sortBy) => onChange({ sortBy })} />
      </label>
    </div>
    <div className="pf-facets">{facets.map((f) => <FacetBars key={f.id} label={f.label} rows={f.rows} value={holdings[f.id]} onChange={(value) => onChange({ [f.id]: value })} />)}</div>
    </>
  );
}
