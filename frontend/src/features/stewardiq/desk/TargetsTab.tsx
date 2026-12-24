import { useState } from "react";
import { detailOf } from "../../../lib/board";
import { useMe } from "../../../lib/reviewer";
import type { S } from "../../../types";
import { useListYears } from "./api";
import { Waiting } from "./DeskPage";
import { yearOf } from "./engagementList";
import { useFigures, useTargetsChange } from "./figures/api";
import type { Figures } from "./figures/content";
import { figureYears } from "./figures/FiguresPage";
import { useThemeNames } from "./standardsApi";
import { Icon } from "../../../components/Icon";

type Targets = S["EngagementTargets"];
const TOTAL = "total";
const typedOf = ({ total, themes }: Targets): Record<string, string> =>
  Object.fromEntries(Object.entries({ [TOTAL]: total, ...themes }).map(([key, n]) => [key, String(n ?? "")]));
const numberOf = (typed: string | undefined): number | null => (typed?.trim() ? Number(typed) : null);

function TargetsForm({ figures: { year, targets, engagements } }: { figures: Figures }) {
  const names = useThemeNames();
  const mayChange = useMe()?.role !== "viewer"; // the server decides; until it answers nothing is hidden
  const [typed, setTyped] = useState(() => typedOf(targets));
  const save = useTargetsChange(year);
  const rows = [{ key: TOTAL, name: "All engagements", soFar: engagements.length },
    ...Object.entries(names).map(([key, name]) => ({ key, name, soFar: engagements.filter((e) => e.theme_id === key).length }))];
  const stored = typedOf(targets);
  const changed = rows.some(({ key }) => numberOf(typed[key]) !== numberOf(stored[key]));
  const themes = Object.fromEntries(Object.keys(names).map((key) => [key, numberOf(typed[key])]));
  return (
    <form className="dk-add dk-targets" onSubmit={(e) => { e.preventDefault(); save.mutate({ version: targets.version, total: numberOf(typed[TOTAL]), themes }); }}>
      <table className="co-table dk-table dk-plain dk-people">
        <thead><tr><th scope="col">Engagements</th><th scope="col">{`Target ${year}`}</th><th scope="col" className="r">So far</th></tr></thead>
        <tbody>
          {rows.map(({ key, name, soFar }) => (
            <tr key={key}>
              <td>{key === TOTAL ? <b>{name}</b> : name}</td>
              <td><input type="number" className="dk-days" min={0} max={999} step={1} placeholder="None" aria-label={`Target, ${name}`} disabled={!mayChange} value={typed[key] ?? ""} onChange={(e) => { setTyped({ ...typed, [key]: e.target.value }); save.reset(); }} /></td>
              <td className="r dk-n-held">{soFar}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {save.isError && <p className="error-text" role="alert">{detailOf(save.error)}</p>}
      {mayChange && <div className="dk-actions"><button type="submit" className="btn-primary" disabled={!changed || save.isPending} aria-busy={save.isPending}><Icon name="Save" />Save</button></div>}
    </form>
  );
}

/** `#/stewardiq/settings/targets` (spec engagement-votes-targets, decision 8): how many engagements to hold in a year. */
export function TargetsTab() {
  const [year, setYear] = useState(() => yearOf(null));
  const years = figureYears((useListYears().data ?? []).map((y) => y.year), year);
  const query = useFigures([year]);
  const figures = query.figures?.[0];
  return (
    <>
      <div className="pf-filters dk-bar">
        <select aria-label="Year" value={year} onChange={(e) => setYear(Number(e.target.value))}>{years.map((y) => <option key={y} value={y}>{`Year ${y}`}</option>)}</select>
      </div>
      <p className="muted">How many engagements we want to hold in the year. An engagement counts once the company has answered.</p>
      <Waiting query={query} />
      {figures && <TargetsForm key={`${year} ${figures.targets.version}`} figures={figures} />}
    </>
  );
}
