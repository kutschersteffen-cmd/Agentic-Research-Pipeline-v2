import { useMemo } from "react";
import { projectHref } from "../../../../../lib/argusProjects";
import { dayMonth } from "../../../../../lib/issuer360";
import type { Project } from "../../../../../types";
import type { Portfolio } from "./impactApi";

export interface Chosen { portfolio: Portfolio; day: string; /** The list before `day`, to compare with. */ before: string | undefined }

/** The portfolio and the day the address names; the first portfolio and its newest day where it names none. */
export function useChosen(portfolios: Portfolio[], search: string): Chosen {
  return useMemo(() => {
    const params = new URLSearchParams(search);
    const portfolio = portfolios.find((p) => p.portfolio_id === params.get("portfolio")) ?? portfolios[0];
    const at = Math.max(0, portfolio.dates.findIndex((d) => d.as_of_date === params.get("day")));
    const asked = portfolio.dates.find((d) => d.as_of_date === params.get("before") && d.as_of_date < portfolio.dates[at].as_of_date);
    return { portfolio, day: portfolio.dates[at].as_of_date, before: (asked ?? portfolio.dates[at + 1])?.as_of_date };
  }, [portfolios, search]);
}

/** An address of the project that keeps the chosen portfolio and day. */
export function listHref(project: Project, tab: string, chosen: { portfolio: string; day: string }, more: Record<string, string> = {}): string {
  return `${projectHref(project.project_id, tab)}?${new URLSearchParams({ portfolio: chosen.portfolio, day: chosen.day, ...more })}`;
}

export function ListPicker({ portfolios, chosen, onChoose }: { portfolios: Portfolio[]; chosen: Chosen; onChoose: (portfolio: string, day: string) => void }) {
  const { portfolio, day } = chosen;
  return (
    <div className="gbi-picker">
      {portfolios.length > 1 ? (
        <label className="field-label inline-label">Portfolio
          <select value={portfolio.portfolio_id} onChange={(e) => onChoose(e.target.value, portfolios.find((p) => p.portfolio_id === e.target.value)!.dates[0].as_of_date)}>
            {portfolios.map((p) => <option key={p.portfolio_id} value={p.portfolio_id}>{p.name}</option>)}
          </select>
        </label>
      ) : <strong>{portfolio.name}</strong>}
      <label className="field-label inline-label">Holdings of
        <select value={day} onChange={(e) => onChoose(portfolio.portfolio_id, e.target.value)}>
          {portfolio.dates.map((d) => <option key={d.as_of_date} value={d.as_of_date}>{dayMonth(d.as_of_date)}</option>)}
        </select>
      </label>
    </div>
  );
}
