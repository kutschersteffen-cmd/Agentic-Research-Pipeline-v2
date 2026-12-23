import "../../../styles/portfolios.css";
import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import { FileLink } from "../../../components/FileLink";
import { api } from "../../../api/client";
import { ageLabel } from "../../../lib/holdings";
import { when } from "../../../lib/runs";
import type { HolderStatus, PortfolioSummary as PortfolioRef, S } from "../../../types";
import { EsgUpload } from "./EsgUpload";
import { formatCount } from "./format";
import { HoldingsUpload } from "./HoldingsUpload";
import { legalEntityOf, styleLabel, styleOf } from "./labels";
import { MonthlyRun } from "./MonthlyRun";
import { holdersQuery, portfoliosQuery, summaryQuery } from "./queries";

/** `#/portfolios/load` (spec portfolios-workspace): load a holdings or ESG file, see what is loaded, start the monthly run. */
export function LoadHoldingsPage() {
  const holders = useQuery(holdersQuery);
  const portfolios = useQuery(portfoliosQuery);
  const summary = useQuery(summaryQuery);
  return (
    <div className="page wb-page pf-page">
      <header><div className="page-bar"><h1>Load holdings</h1></div></header>
      <p><a href="#/portfolios">Back to portfolios</a></p>
      <div className="pf-load">
        <HoldingsUpload />
        <div>
          <EsgUpload />
          <Templates />
        </div>
      </div>
      {/* Together: a list that fills itself row by row would push the monthly run down. */}
      {holders.isPending || portfolios.isPending || summary.isPending ? <p className="muted loading" role="status">Loading the portfolios…</p> : (
        <>
          <WhatIsLoaded holders={holders} portfolios={portfolios.data ?? []} summary={summary.data ?? []} />
          <MonthlyRun />
        </>
      )}
    </div>
  );
}

const TEMPLATES = [
  ...["portfolio", "index"].flatMap((kind) => ["csv", "xlsx"].map((format) => (
    { label: `${kind} template (.${format})`, url: api.holdingsTemplateUrl(kind, format), file: `holdings-template-${kind}.${format}` }))),
  ...["csv", "xlsx"].map((format) => ({ label: `ESG template (.${format})`, url: api.esgTemplateUrl(format), file: `esg-template.${format}` })),
];

function Templates() {
  return (
    <section>
      <h2>Templates</h2>
      <ul className="pf-templates">
        {TEMPLATES.map((t) => <li key={t.file}><FileLink url={t.url} name={t.file}>{t.label}</FileLink></li>)}
      </ul>
    </section>
  );
}

/** Every portfolio and index with its newest holdings. Without holdings access the number of holdings is a dash. */
function WhatIsLoaded({ holders, portfolios, summary }: {
  holders: UseQueryResult<HolderStatus[]>;
  portfolios: PortfolioRef[];
  summary: S["PortfolioSummary"][];
}) {
  return (
    <section>
      <h2>What is loaded</h2>
      {holders.isError && <p className="error-text" role="alert">{holders.error.message}</p>}
      <div className="table-wrap pf-scroll">
        <table className="data-table pf-table pf-figures phone-rows">
          <thead>
            <tr>
              <th>Portfolio</th><th>Kind</th><th>Legal entity</th><th>Style</th><th>Holdings as of</th><th>Age</th>
              <th className="r">Holdings</th><th>Source</th><th>Last pull</th><th>Status</th>
            </tr>
          </thead>
          <tbody>
            {holders.data?.length === 0 && <tr><td colSpan={10} className="muted">Nothing is loaded yet. Upload a file to create a portfolio.</td></tr>}
            {holders.data?.map((h) => {
              const portfolio = h.kind === "portfolio" ? portfolios.find((p) => p.portfolio_id === h.holder_id) : undefined;
              const figures = portfolio && summary.find((s) => s.portfolio_id === h.holder_id);
              return (
                <tr key={`${h.kind}/${h.holder_id}`}>
                  <td>{portfolio?.name || h.name || h.holder_id}</td>
                  <td data-wide>{h.kind}</td>
                  <td data-wide>{(portfolio && legalEntityOf(portfolio)) ?? "–"}</td>
                  <td data-wide>{(portfolio && styleLabel(styleOf(portfolio))) ?? "–"}</td>
                  <td data-label="Holdings as of">{h.as_of ?? "–"}</td>
                  <td data-wide>{ageLabel(h.age_days)}</td>
                  <td className="r" data-label="Holdings">{formatCount(figures?.holdings)}</td>
                  <td data-wide>{h.source ?? "–"}</td>
                  <td data-label="Last pull">{h.last_pull_at ? when(h.last_pull_at) : "–"}</td>
                  <td><span className={h.stale ? "badge badge-low" : "badge badge-neutral"} title={h.last_error ?? undefined}>{h.stale ? "Stale" : "Current"}</span></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
