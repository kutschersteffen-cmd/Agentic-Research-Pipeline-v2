import { Fragment } from "react";
import { COLUMNS, KINDS, milestoneText, percentText, type ColumnId } from "./kinds";
import type { ClassifiedCompany } from "./valuesApi";

/** The six values of every company, grouped by kind. One colour for all: the higher a value, the stronger it is. What is not stated is striped, because it is not zero. */

const cellOf = (c: ClassifiedCompany, id: ColumnId) => c[id];
const strength = (v: number, max: number) => 8 + 52 * Math.min(1, Math.max(0, v) / (max || 1));

export function ValueHeat({ companies, onPick, picked }: { companies: ClassifiedCompany[]; onPick: (id: string) => void; picked: string | null }) {
  const max = Object.fromEntries(COLUMNS.map(({ id }) => [id, Math.max(0, ...companies.map((c) => (id === "milestone" ? 0 : (cellOf(c, id) as number | null) ?? 0)))])) as Record<ColumnId, number>;
  return (
    <>
      <div className="tb-table-wrap tl-frame">
        <table className="tb-table tl-blocks tl-heat">
          <thead><tr><th scope="col">Company</th>{COLUMNS.map((c) => <th key={c.id} scope="col">{c.name}</th>)}</tr></thead>
          {KINDS.map((k) => {
            const group = companies.filter((c) => c.kind === k.id);
            return group.length === 0 ? null : (
              <Fragment key={k.id}>
                <tbody>
                  <tr className="tl-group"><th colSpan={COLUMNS.length + 1} scope="colgroup">{k.name} <span className="muted">{group.length}</span></th></tr>
                  {group.map((c) => (
                    <tr key={c.company_id}>
                      <th scope="row"><button type="button" className="tb-link" aria-pressed={picked === c.company_id} onClick={() => onPick(c.company_id)}>{c.name}</button></th>
                      {COLUMNS.map(({ id, name }) => {
                        const v = cellOf(c, id);
                        const text = id === "milestone" ? milestoneText(v as string | null) : percentText(v as number | null, id.endsWith("change"));
                        return text === null
                          ? <td key={id} data-label={name} className="tl-stripe"><span className="tl-sr">Not stated</span></td>
                          : <td key={id} data-label={name} style={id === "milestone" ? undefined : { background: `color-mix(in srgb, var(--c0) ${strength(v as number, max[id])}%, transparent)` }}>{text}</td>;
                      })}
                    </tr>
                  ))}
                </tbody>
              </Fragment>
            );
          })}
        </table>
      </div>
      <p className="muted">The stronger the colour, the higher the value. Striped, and left out on a phone: the report does not state it. Not stated is not zero.</p>
    </>
  );
}
