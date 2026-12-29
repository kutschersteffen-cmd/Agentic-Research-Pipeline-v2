import { useMemo, useState } from "react";
import { calcHref } from "../../../lib/argusCalculations";
import { projectHref } from "../../../lib/argusProjects";
import { useContextSelection, useShowPanel, type PanelSelection } from "../../../lib/contextPanel";
import type { Project, ProjectMatrix } from "../../../types";
import { CellSource } from "./CellSource";
import { cellLookup, changeOf, sectorOf, statusLabel, TOO_FEW, valueText, type Cell } from "./compare";

export interface Picked { companyId: string; fieldId: string; year: number }

/** A value, a number with its unit. */
export function Value({ cell }: { cell: Pick<Cell, "value" | "unit" | "status"> | undefined }) {
  const hasUnit = !!cell?.unit && typeof cell.value === "number" && cell.status !== "not_disclosed";
  return <><span className="mono">{valueText(cell)}</span>{hasUnit && <small> {cell.unit}</small>}</>;
}

export function Status({ cell }: { cell: Cell | undefined }) {
  return <span className={cell?.status === "needs_you" ? "aprj-need" : "aprj-dim"}>{statusLabel(cell)}</span>;
}

function ValueDetail({ project, matrix, picked }: { project: Project; matrix: ProjectMatrix; picked: Picked }) {
  const { companyId, fieldId, year } = picked;
  const at = cellLookup(matrix);
  const field = matrix.fields.find((f) => f.field_id === fieldId)!;
  const cell = at(companyId, fieldId, year);
  const prior = at(companyId, fieldId, year - 1);
  const sector = sectorOf(matrix, field, year, companyId);
  return (
    <div className="aprj-value">
      <dl className="aprj-facts">
        <dt>{year}</dt><dd><Value cell={cell} /></dd>
        <dt>{year - 1}</dt><dd><Value cell={prior} /></dd>
        <dt>Change</dt><dd className="mono">{changeOf(matrix, cell, prior)?.text ?? "–"}</dd>
        <dt>Sector median</dt><dd>{sector.median === null ? TOO_FEW : <Value cell={{ value: sector.median, unit: sector.unit, status: "calculated" }} />}</dd>
        <dt>Status</dt><dd><Status cell={cell} /></dd>
        <dt>Schema version</dt><dd className="mono">{cell?.schema_version ?? "–"}</dd>
      </dl>
      {cell?.status === "needs_you" && <p><a href={projectHref(project.project_id, "review")}>Decide it in Review</a></p>}
      {cell?.calculation && <p><a href={calcHref(project.project_id, cell.calculation.calculation_id, companyId, year)}>Open the calculation</a></p>}
      {cell && <><h3 className="aprj-sub">Source</h3><CellSource key={`${cell.run_id}/${cell.item_key}`} cell={cell} /></>}
    </div>
  );
}

/** Shows the picked value in the right panel: what it is, what it compares with, where it was read. */
export function useValuePanel(project: Project, matrix: ProjectMatrix | undefined, picked: Picked | null) {
  const selection = useMemo<PanelSelection | null>(() => {
    const company = matrix?.companies.find((c) => c.company_id === picked?.companyId);
    const field = matrix?.fields.find((f) => f.field_id === picked?.fieldId);
    if (!picked) return null;
    if (!matrix) return { title: "Value", tabs: {}, panes: [{ id: "value", label: "Value", content: <p className="muted loading" role="status">Loading…</p> }] };
    if (!company || !field) return null;
    return { title: `${company.name} · ${field.name}`, tabs: {}, panes: [{ id: "value", label: "Value", content: <ValueDetail project={project} matrix={matrix} picked={picked} /> }] };
  }, [project, matrix, picked]);
  useContextSelection(selection);
}

interface ValuePick { picked: Picked | null; pick: (value: Picked) => void }

/** The value a person clicked in a table; it opens in the right panel. A table of one indicator names it, so the panel empties with another. */
export function useValuePick(project: Project, matrix: ProjectMatrix, fieldId?: string): ValuePick {
  const [last, setPicked] = useState<Picked | null>(null);
  const picked = fieldId && last?.fieldId !== fieldId ? null : last;
  const showPanel = useShowPanel();
  useValuePanel(project, matrix, picked);
  return { picked, pick: (value) => { setPicked(value); showPanel(); } };
}

/** A table cell with a value to click; without one it reads `–`. */
export function ValueCell({ cell, on: { picked, pick }, className = "" }: { cell: Cell | undefined; on: ValuePick; className?: string }) {
  const isPicked = !!cell && picked?.companyId === cell.company_id && picked.fieldId === cell.field_id && picked.year === cell.year;
  return (
    <td className={`aprj-num aprj-cell ${className}`} data-needs-review={cell?.status === "needs_you" || undefined}>
      {cell
        ? <button type="button" className="aprj-cell-button" aria-pressed={isPicked} onClick={() => pick({ companyId: cell.company_id, fieldId: cell.field_id, year: cell.year })}><Value cell={cell} /></button>
        : <Value cell={cell} />}
    </td>
  );
}
