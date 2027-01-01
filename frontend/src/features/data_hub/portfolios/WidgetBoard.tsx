import { useMemo, type ReactNode } from "react";
import { EditWidgetPanel } from "../../../components/charts/widget/EditWidgetPanel";
import { moved } from "../../../components/charts/widget/grid";
import { Widget } from "../../../components/charts/widget/Widget";
import { WidgetGrid } from "../../../components/charts/widget/WidgetGrid";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { FigureTable, inFile } from "./FigureTable";
import type { Group } from "./figures";
import type { ExportWidget } from "./exportFile";
import { OUR_TITLES, copyOf } from "./dashboards";
import { GROUPS, changed, companyOf, contentOf, measureText, titleOf, type Content, type OpenRow, type PortfolioWidget, type Side } from "./widgets";

/** The content of a widget that shows something of its own; null for one that shows a grouping of the holdings. */
export type OwnContent = (widget: PortfolioWidget, onOpen?: OpenRow) => Content | null;

export type WidgetBoardProps = {
  widgets: PortfolioWidget[];
  onChange: (widgets: PortfolioWidget[]) => void;
  sides: Side[];
  /** Write the numbers on the charts. */
  values: boolean;
  /** The id of the widget whose settings are open. */
  editing: string | null;
  onEdit: (id: string | null) => void;
  onExport: (id: string) => void;
  onOpen: OpenRow;
  /** The widgets of a dashboard: each can show anything, and widgets can be copied and removed. */
  free?: boolean;
  /** A widget that the view draws itself; null for all others. */
  drawn?: (widget: PortfolioWidget, grip: ReactNode) => ReactNode;
  own?: OwnContent;
};
/** What the page hands to the board of every view. */
export type SharedBoard = Omit<WidgetBoardProps, "widgets" | "onChange" | "free" | "drawn">;

const WIDTHS: PortfolioWidget["width"][] = [2, 3, 6];

/** The widgets of a view over the holdings of a portfolio, or of two side by side: moved by their grip, changed in the right panel. */
export function WidgetBoard({ widgets, onChange, sides, values, editing, onEdit, onExport, onOpen, free = false, drawn, own }: WidgetBoardProps) {
  const edit = (id: string, change: Partial<PortfolioWidget>) => onChange(widgets.map((w) => {
    if (w.id !== id) return w;
    return own?.(w) ? { ...w, ...change } : changed(w, change, OUR_TITLES, sides.length); // its own content fits every choice it offers
  }));
  const edited = widgets.find((w) => w.id === editing);
  return (
    <>
      <WidgetGrid items={widgets.map((w) => ({ id: w.id, title: titleOf(w), width: w.width, widths: WIDTHS }))}
        onChange={(placed) => onChange(placed.map(({ id, width }) => ({ ...widgets.find((w) => w.id === id)!, width: width as PortfolioWidget["width"] })))}>
        {(id, grip) => {
          const widget = widgets.find((w) => w.id === id)!;
          return drawn?.(widget, grip) ?? (
            <PortfolioFigure
              widget={widget}
              grip={grip}
              sides={sides}
              own={own}
              values={values}
              editing={id === editing}
              onShow={(show) => edit(id, { show })}
              onEdit={() => onEdit(id === editing ? null : id)}
              onExport={() => onExport(id)}
              onOpen={onOpen}
            />
          );
        }}
      </WidgetGrid>
      {edited && (
        <SidePanel title="Edit widget" tab="Widget" onClose={() => onEdit(null)}>
          <EditPanel widget={edited} widgets={widgets} content={own?.(edited) ?? contentOf(sides, edited)} free={free} onEdit={onEdit} onEdited={(change) => edit(edited.id, change)} onChange={onChange} />
        </SidePanel>
      )}
    </>
  );
}

const MOST_TABLE_ROWS = 200;

function PortfolioFigure({ widget, grip, sides, own, values, editing, onShow, onEdit, onExport, onOpen }: {
  widget: PortfolioWidget;
  grip: ReactNode;
  sides: Side[];
  own?: OwnContent;
  values: boolean;
  editing: boolean;
  onShow: (show: PortfolioWidget["show"]) => void;
  onEdit: () => void;
  onExport: () => void;
  onOpen: OpenRow;
}) {
  const { subtitle, figure, name, rows, columns, onOpen: open, note } = useMemo(() => own?.(widget, onOpen) ?? contentOf(sides, widget, onOpen), [sides, widget, own, onOpen]);
  const cut = widget.show === "table" && rows.length > MOST_TABLE_ROWS;
  return (
    <Widget
      title={titleOf(widget)}
      subtitle={subtitle}
      show={widget.show}
      onShow={onShow}
      chart={widget.chart}
      figure={figure}
      values={values}
      table={<FigureTable name={name} rows={rows.slice(0, MOST_TABLE_ROWS)} columns={columns} onOpen={open} logoOf={name === GROUPS.company.label ? companyOf : undefined} />}
      grip={grip}
      editing={editing}
      onEdit={onEdit}
      onExport={onExport}
      note={cut ? `The first ${MOST_TABLE_ROWS} of ${rows.length.toLocaleString("en-US")} rows. An export has them all.` : note}
    />
  );
}

const option = (group: Group) => ({ id: group, label: GROUPS[group].label });

function EditPanel({ widget, widgets, content, free, onEdit, onEdited, onChange }: {
  widget: PortfolioWidget;
  widgets: PortfolioWidget[];
  content: Content;
  free: boolean;
  onEdit: (id: string | null) => void;
  onEdited: (change: Partial<PortfolioWidget>) => void;
  onChange: (widgets: PortfolioWidget[]) => void;
}) {
  const { id, group, split_by, ...settings } = widget;
  const at = widgets.findIndex((w) => w.id === id);
  const duplicate = () => {
    const copy = copyOf(widget);
    onChange(widgets.toSpliced(at + 1, 0, copy));
    onEdit(copy.id);
  };
  const remove = () => {
    onEdit(null);
    onChange(widgets.filter((w) => w.id !== id));
  };
  return (
    <EditWidgetPanel
      settings={{ ...settings, group: free ? group : undefined, splitBy: split_by ?? null }}
      onChange={({ splitBy, ...change }) => onEdited({ ...(change as Partial<PortfolioWidget>), ...(splitBy !== undefined && { split_by: splitBy as Group | null }) })}
      offer={content.offer}
      comparedBy={content.comparedBy}
      groups={free ? (Object.keys(GROUPS) as Group[]).map(option) : undefined}
      measures={content.measures.map((m) => ({ id: m, label: measureText(group, m).label }))}
      splits={content.offer.splits ? GROUPS[group].splits.map(option) : []}
      actions={
        <div className="wg-actions">
          <button type="button" className="wg-button" disabled={at === 0} onClick={() => onChange(moved(widgets, id, at - 1))}>Move forward</button>
          <button type="button" className="wg-button" disabled={at === widgets.length - 1} onClick={() => onChange(moved(widgets, id, at + 1))}>Move back</button>
          {free && <button type="button" className="wg-button" onClick={duplicate}>Duplicate</button>}
          {free && <button type="button" className="wg-button" onClick={remove}>Remove</button>}
        </div>
      }
      onDone={() => onEdit(null)}
    />
  );
}

/** A widget as it goes into a file: all rows, with bare numbers. */
export function inExport(widget: PortfolioWidget, sides: Side[], own?: OwnContent): ExportWidget {
  const { subtitle, name, rows, columns, figure } = own?.(widget) ?? contentOf(sides, widget);
  return { title: titleOf(widget), subtitle, ...inFile(name, rows, columns), chart: widget.chart, figure };
}
