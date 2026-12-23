import { ChartTypes, Choice, WidthSwitch } from "../../../components/charts/widget/EditWidgetPanel";
import { ShowSwitch } from "../../../components/charts/widget/Widget";
import { keyFiguresOf } from "./KeyFigures";
import type { Dimension } from "./cube";
import {  SPECIAL, changed, dimensionsOf, hasChart, hasChartTypes, splitsOf, whyNotHere, widthsOf, type Kind, type Page, type Widget } from "./layouts";
import { MEASURES, type Measure } from "./measures";
import { DIMENSIONS } from "./names";

const BESIDE: Measure[] = ["meetings", "items", "fund_votes", "against_management", "for_pct", "against_pct"];
const MOST_BESIDE = 3;
const ALL_MEASURES = (Object.keys(MEASURES) as Measure[]).map((id) => ({ id, label: MEASURES[id].label }));
const toggled = <T,>(list: T[], item: T, on: boolean) => (on ? [...list, item] : list.filter((x) => x !== item));

/** The settings of one widget, in the right panel. Every change is seen at once; `Done` only closes the panel. */
export function EditPanel({ page, widget, onChange, onDone, onRemove }: { page: Page; widget: Widget; onChange: (widget: Widget) => void; onDone: () => void; onRemove: () => void }) {
  const w = widget;
  const set = (change: Partial<Widget>) => onChange(changed(w, change));
  const isChart = w.kind === "chart";
  const special = SPECIAL[page] ?? [];
  const pick = (value: string) => {
    const kind = special.find((s) => s.kind === value)?.kind as Kind | undefined;
    set(kind ? { kind, table: false, chart: "ranking", measure: "items", hide: [] } : { kind: "chart", group_by: value as Dimension });
  };
  return (
    <div className="wg-edit">
      {hasChartTypes(w.kind) && <ChartTypes chosen={w.table ? null : w.chart} whyNot={(type) => whyNotHere(type, w)} onPick={(chart) => set({ chart, table: false })} />}
      <label className="wg-field">What to show
        <select value={isChart ? w.group_by : w.kind} onChange={(e) => pick(e.target.value)}>
          <optgroup label="Made for this page">{special.map((s) => <option key={s.kind} value={s.kind}>{s.title}</option>)}</optgroup>
          <optgroup label="Any analysis">{dimensionsOf(page).map((d) => <option key={d} value={d}>{DIMENSIONS[d]}</option>)}</optgroup>
        </select>
      </label>
      {isChart && (
        <>
          <Choice label="Measure" value={w.measure} options={ALL_MEASURES} disabled={w.chart === "diverging" || w.chart === "scatter"} onChange={(measure) => set({ measure: measure as Measure, more: w.more.filter((m) => m !== measure) })} />
          <fieldset className="wg-field va-checks" disabled={w.then_by !== null}>
            <legend>Show beside it</legend>
            {BESIDE.filter((m) => m !== w.measure).map((m) => (
              <label key={m} className="va-check">
                <input type="checkbox" checked={w.more.includes(m)} disabled={!w.more.includes(m) && w.more.length >= MOST_BESIDE} onChange={(e) => set({ more: toggled(w.more, m, e.target.checked) })} />{MEASURES[m].label}
              </label>
            ))}
          </fieldset>
          <Choice label="Split by" value={w.then_by ?? ""} disabled={!splitsOf(w.group_by).length} options={[{ id: "", label: "No split" }, ...splitsOf(w.group_by).map((d) => ({ id: d, label: DIMENSIONS[d] }))]}
            onChange={(d) => set({ then_by: (d || null) as Dimension | null })} />
        </>
      )}
      {w.kind === "key_figures" && (
        <fieldset className="wg-field va-checks">
          <legend>Figures</legend>
          {keyFiguresOf(page).map((name) => <label key={name} className="va-check"><input type="checkbox" checked={!w.hide.includes(name)} onChange={(e) => set({ hide: toggled(w.hide, name, !e.target.checked) })} />{name}</label>)}
        </fieldset>
      )}
      {hasChart(w.kind) && <div className="wg-field">Show as<ShowSwitch show={w.table ? "table" : "chart"} onShow={(show) => set({ table: show === "table" })} /></div>}
      <WidthSwitch width={w.size} widths={widthsOf(w.kind)} onChange={(size) => set({ size })} />
      <label className="wg-field">Title<input type="text" value={w.title} maxLength={120} onChange={(e) => onChange({ ...w, title: e.target.value })} /></label>
      <div className="va-actions">
        <button type="button" className="va-button va-main" onClick={onDone}>Done</button>
        <button type="button" className="va-button" onClick={onRemove}>Remove</button>
      </div>
    </div>
  );
}
