import { useId, type ReactNode } from "react";
import type { Figure, WidgetChartType } from "./figure";
import { WidgetChart } from "./WidgetChart";
import { Icon } from "../../Icon";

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

type FrameProps = Pick<WidgetProps, "subtitle" | "editing" | "note"> & {
  title: ReactNode;
  /** The handle that moves the widget in a grid. */
  grip?: ReactNode;
  /** The switch and the buttons at the end of the title line. */
  controls?: ReactNode;
  children: ReactNode;
};

/** Title line, content and note of any widget, also of one without a chart. */
export function WidgetFrame({ title, subtitle, editing = false, note, grip, controls, children }: FrameProps) {
  const heading = useId();
  return (
    <section className={editing ? "wg wg-editing" : "wg"} aria-labelledby={heading}>
      <header className="wg-head">
        {grip}
        <div>
          <h2 id={heading}>{title}</h2>
          {subtitle && subtitle !== title && <p>{subtitle}</p>}
        </div>
        {controls}
      </header>
      {children}
      {note && <p className="wg-note">{note}</p>}
    </section>
  );
}

export function Widget({ title, subtitle, show, onShow, chart, figure, table, values, editing = false, onEdit, onExport, grip, note }: WidgetProps) {
  const controls = (
    <>
      <ShowSwitch show={show} onShow={onShow} />
      <button type="button" className="wg-button" onClick={onExport}><Icon name="Download" />Export</button>
      <button type="button" className="wg-button" aria-pressed={editing} onClick={onEdit}><Icon name="Edit" />Edit</button>
    </>
  );
  return (
    <WidgetFrame title={title} subtitle={subtitle} editing={editing} note={note} grip={grip} controls={controls}>
      {show === "table" ? table : <WidgetChart type={chart} figure={figure} values={values} />}
    </WidgetFrame>
  );
}

/** `all`: the switch is for every widget of the page. */
export function ShowSwitch({ show, onShow, all = false }: Pick<WidgetProps, "show" | "onShow"> & { all?: boolean }) {
  return (
    <span className="wg-switch" role="group" aria-label={all ? "Show all widgets as" : "Show as"}>
      <button type="button" aria-pressed={show === "chart"} onClick={() => onShow("chart")}>{all ? "Charts" : "Chart"}</button>
      <button type="button" aria-pressed={show === "table"} onClick={() => onShow("table")}>{all ? "Tables" : "Table"}</button>
    </span>
  );
}
