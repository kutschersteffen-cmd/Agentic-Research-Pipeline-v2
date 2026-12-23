import { DifferenceMap, isDifference } from "./Compared";
import type { Group } from "./figures";
import { WidgetBoard, type SharedBoard } from "./WidgetBoard";
import { GROUPS, lower, type PortfolioWidget } from "./widgets";

export function AllocationView({ board, widgets, onChange }: { board: SharedBoard; widgets: PortfolioWidget[]; onChange: (widgets: PortfolioWidget[]) => void }) {
  return (
    <>
      <GroupBy widgets={widgets} onChange={onChange} />
      <WidgetBoard
        {...board}
        widgets={widgets}
        onChange={onChange}
        drawn={(widget, grip) => (isDifference(widget, board.sides) ? <DifferenceMap sides={board.sides} grip={grip} onExport={() => board.onExport(widget.id)} /> : null)}
      />
    </>
  );
}

/** What the first widget groups by. */
function GroupBy({ widgets, onChange }: { widgets: PortfolioWidget[]; onChange: (widgets: PortfolioWidget[]) => void }) {
  const choices: Group[] = ["sector", "region", "country"];
  const pick = (group: Group) => onChange(widgets.map((w) => (w.id === "a" ? { ...w, group, split_by: null, title: `By ${lower(GROUPS[group].label)}` } : w)));
  return (
    <div className="pf-filters">
      <label className="pf-field">Group by
        <select value={widgets.find((w) => w.id === "a")!.group} onChange={(e) => pick(e.target.value as Group)}>
          {choices.map((group) => <option key={group} value={group}>{GROUPS[group].label}</option>)}
        </select>
      </label>
    </div>
  );
}
