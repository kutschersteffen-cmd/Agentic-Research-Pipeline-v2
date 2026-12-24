import { useQuery } from "@tanstack/react-query";
import { NEW_DASHBOARD, READY_MADE, addedWidget, dashboardsQuery, isReadyMade, opened, type OpenDashboard } from "./dashboards";
import { Icon } from "../../../components/Icon";

const NEW = "new";
const ready = (name: string) => `ready:${name}`;
const own = (id: string) => `own:${id}`;

/** Which dashboard the Overview shows, and the buttons that save it and add a widget to it. */
export function DashboardBar({ dashboard, onOpen, onSave, onAdded }: {
  dashboard: OpenDashboard;
  onOpen: (dashboard: OpenDashboard) => void;
  onSave: () => void;
  onAdded: (dashboard: OpenDashboard, widgetId: string) => void;
}) {
  const saved = useQuery(dashboardsQuery).data ?? [];
  const pick = (value: string) => {
    if (dashboard.edited && !window.confirm(`Discard the changes to ${dashboard.name}?`)) return;
    if (value === NEW) return onOpen(NEW_DASHBOARD);
    const found = READY_MADE.find((d) => ready(d.name) === value) ?? saved.find((d) => own(d.id) === value);
    if (found) onOpen(opened(found));
  };
  const add = () => {
    const widget = addedWidget();
    onAdded({ ...dashboard, widgets: [...dashboard.widgets, widget], edited: true }, widget.id);
  };
  const current = dashboard.id ? own(dashboard.id) : isReadyMade(dashboard.name) ? ready(dashboard.name) : NEW;
  return (
    <div className="pf-filters">
      <label className="pf-field pf-wide">Dashboard
        <select value={current} onChange={(e) => pick(e.target.value)}>
          <optgroup label="Ready-made dashboards">{READY_MADE.map((d) => <option key={d.name} value={ready(d.name)}>{d.name}</option>)}</optgroup>
          {saved.length > 0 && <optgroup label="My dashboards">{saved.map((d) => <option key={d.id} value={own(d.id)}>{d.name}</option>)}</optgroup>}
          <option value={NEW}>New empty dashboard</option>
        </select>
      </label>
      <button type="button" className="wg-button" onClick={onSave}><Icon name="Save" />Save</button>
      {dashboard.edited && <span className="muted">Edited, not saved</span>}
      <button type="button" className="btn-primary pf-end" onClick={add}>+ Add widget</button>
    </div>
  );
}
