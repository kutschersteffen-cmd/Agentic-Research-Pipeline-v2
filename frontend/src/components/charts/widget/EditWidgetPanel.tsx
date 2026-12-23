import type { ReactNode } from "react";
import "../../../styles/widgets.css";
import { WIDGET_CHARTS, showsSplit, whyNot, type Offer, type WidgetChartType } from "./figure";
import { WIDTH_LABEL, type WidgetWidth } from "./grid";
import { ShowSwitch, type WidgetShow } from "./Widget";

/** The settings of one widget, for the right panel. Every change applies at once; `Done` only closes the panel. */


export type WidgetSettings = {
  title: string;
  show: WidgetShow;
  chart: WidgetChartType;
  measure: string;
  splitBy: string | null;
  /** What the rows are; left out when the widget always shows the same. */
  group?: string;
  /** Left out when the widget does not stand in a grid. */
  width?: WidgetWidth;
};
type Option = { id: string; label: string };

export type EditWidgetPanelProps = {
  settings: WidgetSettings;
  onChange: (change: Partial<WidgetSettings>) => void;
  offer: Offer;
  groups?: Option[];
  measures: Option[];
  splits: Option[];
  /** What the series are when things are compared, for example `The two portfolios`; it takes the place of a split. */
  comparedBy?: string;
  /** More buttons, for example to move or remove the widget. */
  actions?: ReactNode;
  onDone: () => void;
};

export function EditWidgetPanel({ settings, onChange, offer, groups, measures, splits, comparedBy, actions, onDone }: EditWidgetPanelProps) {
  const { title, show, chart, measure, splitBy, group, width } = settings;
  const canSplit = showsSplit(chart) && !comparedBy && splits.length > 0;
  return (
    <div className="wg-edit">
      <ChartTypes chosen={show === "chart" ? chart : null} whyNot={(type) => whyNot(type, offer)} onPick={(type) => onChange({ chart: type, show: "chart" })} />
      {groups && <Choice label="What to show" value={group ?? ""} options={groups} onChange={(id) => onChange({ group: id })} />}
      {measures.length > 1 && <Choice label="Measure" value={measure} options={measures} disabled={chart === "scatter"} onChange={(id) => onChange({ measure: id })} />}
      {canSplit
        ? <Choice label="Split by" value={splitBy ?? splits[0].id} options={splits} onChange={(id) => onChange({ splitBy: id })} />
        : <Choice label="Split by" value="" options={[{ id: "", label: comparedBy ?? "No split" }]} disabled />}
      <div className="wg-field">Show as<ShowSwitch show={show} onShow={(next) => onChange({ show: next })} /></div>
      {width && <WidthSwitch width={width} widths={[2, 3, 6]} onChange={(next) => onChange({ width: next })} />}
      <label className="wg-field">Title<input type="text" value={title} onChange={(e) => onChange({ title: e.target.value })} /></label>
      {actions}
      <button type="button" className="wg-done" onClick={onDone}>Done</button>
    </div>
  );
}

/** The twelve chart types; one that does not fit is disabled and says why. */
export function ChartTypes({ chosen, whyNot, onPick }: { chosen: WidgetChartType | null; whyNot: (type: WidgetChartType) => string | null; onPick: (type: WidgetChartType) => void }) {
  return (
    <div className="wg-types" role="group" aria-label="Chart">
      {WIDGET_CHARTS.map(({ id, label, icon }) => {
        const reason = whyNot(id);
        return (
          <button key={id} type="button" aria-pressed={chosen === id} disabled={reason !== null} title={reason ?? undefined} onClick={() => onPick(id)}>
            <svg viewBox="0 0 32 24" fill="none" stroke="currentColor" strokeWidth={id === "scatter" ? 4 : 1.6} strokeLinecap="round" aria-hidden="true"><path d={icon} /></svg>
            {label}
          </button>
        );
      })}
    </div>
  );
}

export function WidthSwitch({ width, widths, onChange }: { width: WidgetWidth; widths: WidgetWidth[]; onChange: (width: WidgetWidth) => void }) {
  return (
    <div className="wg-field">Width
      <span className="wg-switch" role="group" aria-label="Width">
        {widths.map((w) => <button key={w} type="button" aria-pressed={width === w} onClick={() => onChange(w)}>{WIDTH_LABEL[w]}</button>)}
      </span>
    </div>
  );
}

export function Choice({ label, value, options, disabled = false, onChange }: { label: string; value: string; options: Option[]; disabled?: boolean; onChange?: (id: string) => void }) {
  return (
    <label className="wg-field">{label}
      <select value={value} disabled={disabled} onChange={(e) => onChange?.(e.target.value)}>
        {options.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
      </select>
    </label>
  );
}
