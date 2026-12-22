import { useMemo, type ReactNode } from "react";
import { EditWidgetPanel } from "../../../components/charts/widget/EditWidgetPanel";
import { Widget } from "../../../components/charts/widget/Widget";
import { WidgetGrid, moved } from "../../../components/charts/widget/WidgetGrid";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { FigureTable, inFile } from "./FigureTable";
import type { Group, Position } from "./figures";
import type { ExportWidget } from "./exportFile";
import { OUR_TITLES, copyOf } from "./dashboards";
import { GROUPS, changed, columnsOf, figureOf, measureText, measuresFor, offerOf, rowsOf, subtitleOf, titleOf, type PortfolioWidget } from "./widgets";

/** The widgets of a view over the holdings of a portfolio: moved by their grip, changed in the right panel. */
export function WidgetBoard({ widgets, onChange, positions, values, editing, onEdit, onExport, free = false }: {
  widgets: PortfolioWidget[];
  onChange: (widgets: PortfolioWidget[]) => void;
  positions: Position[];
  /** Write the numbers on the charts. */
  values: boolean;
  /** The id of the widget whose settings are open. */
  editing: string | null;
  onEdit: (id: string | null) => void;
  onExport: (id: string) => void;
  /** The widgets of a dashboard: each can show anything, and widgets can be copied and removed. */
  free?: boolean;
}) {
  const edit = (id: string, change: Partial<PortfolioWidget>) => onChange(widgets.map((w) => (w.id === id ? changed(w, change, OUR_TITLES) : w)));
  const order = (ids: string[]) => onChange(ids.map((id) => widgets.find((w) => w.id === id)!));
  const edited = widgets.find((w) => w.id === editing);
  return (
    <>
      <WidgetGrid items={widgets.map((w) => ({ ...w, title: titleOf(w) }))} onOrder={order}>
        {({ id }, grip) => (
          <PortfolioFigure
            widget={widgets.find((w) => w.id === id)!}
            grip={grip}
            positions={positions}
            values={values}
            editing={id === editing}
            onShow={(show) => edit(id, { show })}
            onEdit={() => onEdit(id === editing ? null : id)}
            onExport={() => onExport(id)}
          />
        )}
      </WidgetGrid>
      {edited && (
        <SidePanel title="Edit widget" tab="Widget" onClose={() => onEdit(null)}>
          <EditPanel widget={edited} widgets={widgets} free={free} onEdit={onEdit} onEdited={(change) => edit(edited.id, change)} onChange={onChange} onOrder={order} />
        </SidePanel>
      )}
    </>
  );
}

const MOST_TABLE_ROWS = 200;

function PortfolioFigure({ widget, grip, positions, values, editing, onShow, onEdit, onExport }: {
  widget: PortfolioWidget;
  grip: ReactNode;
  positions: Position[];
  values: boolean;
  editing: boolean;
  onShow: (show: PortfolioWidget["show"]) => void;
  onEdit: () => void;
  onExport: () => void;
}) {
  const figure = useMemo(() => figureOf(positions, widget), [positions, widget]);
  const rows = useMemo(() => rowsOf(positions, widget), [positions, widget]);
  const cut = widget.show === "table" && rows.length > MOST_TABLE_ROWS;
  return (
    <Widget
      title={titleOf(widget)}
      subtitle={subtitleOf(widget)}
      show={widget.show}
      onShow={onShow}
      chart={widget.chart}
      figure={figure}
      values={values}
      table={<FigureTable name={GROUPS[widget.group].label} rows={rows.slice(0, MOST_TABLE_ROWS)} columns={columnsOf(widget)} />}
      grip={grip}
      editing={editing}
      onEdit={onEdit}
      onExport={onExport}
      note={cut ? `The first ${MOST_TABLE_ROWS} of ${rows.length.toLocaleString("en-US")} rows. An export has them all.` : undefined}
    />
  );
}

const option = (group: Group) => ({ id: group, label: GROUPS[group].label });

function EditPanel({ widget, widgets, free, onEdit, onEdited, onChange, onOrder }: {
  widget: PortfolioWidget;
  widgets: PortfolioWidget[];
  free: boolean;
  onEdit: (id: string | null) => void;
  onEdited: (change: Partial<PortfolioWidget>) => void;
  onChange: (widgets: PortfolioWidget[]) => void;
  onOrder: (ids: string[]) => void;
}) {
  const { id, group, split_by, ...settings } = widget;
  const ids = widgets.map((w) => w.id);
  const at = ids.indexOf(id);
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
      offer={offerOf(group)}
      groups={free ? (Object.keys(GROUPS) as Group[]).map(option) : undefined}
      measures={measuresFor(widget).map((m) => ({ id: m, label: measureText(group, m).label }))}
      splits={GROUPS[group].splits.map(option)}
      actions={
        <div className="wg-actions">
          <button type="button" className="wg-button" disabled={at === 0} onClick={() => onOrder(moved(ids, id, ids[at - 1], false))}>Move forward</button>
          <button type="button" className="wg-button" disabled={at === ids.length - 1} onClick={() => onOrder(moved(ids, id, ids[at + 1], true))}>Move back</button>
          {free && <button type="button" className="wg-button" onClick={duplicate}>Duplicate</button>}
          {free && <button type="button" className="wg-button" onClick={remove}>Remove</button>}
        </div>
      }
      onDone={() => onEdit(null)}
    />
  );
}

/** A widget as it goes into a file: all rows, with bare numbers. */
export function inExport(widget: PortfolioWidget, positions: Position[]): ExportWidget {
  return {
    title: titleOf(widget),
    subtitle: subtitleOf(widget),
    ...inFile(GROUPS[widget.group].label, rowsOf(positions, widget), columnsOf(widget)),
    chart: widget.chart,
    figure: figureOf(positions, widget),
  };
}
