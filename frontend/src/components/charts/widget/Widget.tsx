import { useId, type ReactNode } from "react";
import type { Figure, WidgetChartType } from "./figure";
import { WidgetChart } from "./WidgetChart";

/** The frame of one widget: one question, answered as a chart or as a table. It draws what it is given; the page that shows
 * it holds the settings, builds the figure and the table, and knows what the numbers mean. */

export type WidgetShow = "chart" | "table";

export type WidgetProps = {
  title: string;
  /** What is shown, for example `Weight by sector`. */
  subtitle?: string;
  show: WidgetShow;
  onShow: (show: WidgetShow) => void;
  chart: WidgetChartType;
  figure: Figure;
  table: ReactNode;
  /** Write the numbers on the chart. */
  values?: boolean;
  /** Its edit panel is open. */
  editing?: boolean;
  onEdit: () => void;
  onExport: () => void;
  /** The handle a WidgetGrid moves it by. */
  grip?: ReactNode;
  note?: string;
};

export function Widget({ title, subtitle, show, onShow, chart, figure, table, values, editing = false, onEdit, onExport, grip, note }: WidgetProps) {
  const heading = useId();
  return (
    <section className={editing ? "wg wg-editing" : "wg"} aria-labelledby={heading}>
      <header className="wg-head">
        {grip}
        <div>
          <h2 id={heading}>{title}</h2>
          {subtitle && subtitle !== title && <p>{subtitle}</p>}
        </div>
        <ShowSwitch show={show} onShow={onShow} />
        <button type="button" className="wg-button" onClick={onExport}>Export</button>
        <button type="button" className="wg-button" aria-pressed={editing} onClick={onEdit}>Edit</button>
      </header>
      {show === "table" ? table : <WidgetChart type={chart} figure={figure} values={values} />}
      {note && <p className="wg-note">{note}</p>}
    </section>
  );
}

export function ShowSwitch({ show, onShow }: Pick<WidgetProps, "show" | "onShow">) {
  return (
    <span className="wg-switch" role="group" aria-label="Show as">
      <button type="button" aria-pressed={show === "chart"} onClick={() => onShow("chart")}>Chart</button>
      <button type="button" aria-pressed={show === "table"} onClick={() => onShow("table")}>Table</button>
    </span>
  );
}
