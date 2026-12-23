import { useQuery } from "@tanstack/react-query";
import type { S } from "../../../types";
import { releasedValuesQuery } from "../release/api";
import { formatCount, formatShare } from "./format";

type DatasetCover = { key: string; project: string; year: number; companies: number; share: number };

/** Per dataset: how many held companies have a value in it, and their share of the portfolio's volume. */
export function coverOf(values: S["ReleasedValue"][], positions: S["PortfolioPosition"][]): DatasetCover[] {
  const volume = positions.reduce((sum, p) => sum + p.market_value_eur, 0);
  const datasets = new Map<string, { project: string; year: number; companies: Set<string> }>();
  for (const { project_id, project, year, company_id, value } of values) {
    if (value === null) continue; // confirmed as not disclosed
    const key = `${project_id}/${year}`;
    if (!datasets.has(key)) datasets.set(key, { project, year, companies: new Set() });
    datasets.get(key)!.companies.add(company_id);
  }
  return [...datasets].map(([key, { project, year, companies }]) => {
    const covered = positions.filter((p) => p.company_id && companies.has(p.company_id));
    return { key, project, year, companies: covered.length, share: volume ? covered.reduce((sum, p) => sum + p.market_value_eur, 0) / volume : 0 };
  }).filter((dataset) => dataset.companies > 0);
}

/** `Argus datasets` on a portfolio page; nothing without a released dataset that covers a company held. */
export function ArgusDatasets({ portfolio }: { portfolio: S["PortfolioPositions"] }) {
  const query = useQuery(releasedValuesQuery({ portfolio: portfolio.portfolio_id }));
  const datasets = coverOf(query.data ?? [], portfolio.positions);
  if (!query.isError && datasets.length === 0) return null;
  return (
    <section className="wg pf-below" aria-label="Argus datasets">
      <header className="wg-head"><div><h2>Argus datasets</h2></div></header>
      {query.isError ? <p className="error-text">The datasets could not be loaded.</p> : (
        <div className="table-wrap">
          <table className="data-table pf-table pf-figures">
            <thead><tr><th>Dataset</th><th className="r">Year</th><th className="r">Companies with a value</th><th className="r">Share of weight</th></tr></thead>
            <tbody>{datasets.map((d) => <tr key={d.key}><td>{d.project}</td><td className="r">{d.year}</td><td className="r">{formatCount(d.companies)}</td><td className="r">{formatShare(d.share)}</td></tr>)}</tbody>
          </table>
        </div>
      )}
    </section>
  );
}
