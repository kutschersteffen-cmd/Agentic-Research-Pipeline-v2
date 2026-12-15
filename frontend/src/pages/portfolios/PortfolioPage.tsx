import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { KeyFigures } from "../../components/workbench/KeyFigures";
import { ChartSpecView } from "../portfolio-monitoring/monitor/ChartSpecView";
import { formatEur, formatNum, formatPct, type Issuer } from "../portfolio-monitoring/monitor/format";
import { alertsQuery, monitorQuery, portfoliosQuery } from "./portfolioQueries";
import type { components } from "../../api/schema.gen";

type Breakdown = components["schemas"]["Breakdown"];
type Alert = components["schemas"]["Alert"];

const TABS = [["holdings", "Holdings"], ["climate", "Exposure and climate"], ["engagement", "Engagement and alerts"]] as const;
type TabId = (typeof TABS)[number][0];
const isTab = (t: string | undefined): t is TabId => TABS.some(([id]) => id === t);

/** One portfolio (spec research-workbench, slice 4): its name, key figures and three tabs, each a route. */
export function PortfolioPage({ portfolioId, tab }: { portfolioId: string; tab: string | undefined }) {
  const monitor = useQuery(monitorQuery(portfolioId));
  const list = useQuery(portfoliosQuery);
  const alerts = useQuery(alertsQuery);
  // `#/portfolios/<id>` opens the first tab, in the address too.
  useEffect(() => {
    if (!isTab(tab)) window.location.replace(`#/portfolios/${encodeURIComponent(portfolioId)}/holdings`);
  }, [tab, portfolioId]);
  const current: TabId = isTab(tab) ? tab : "holdings";
  const data = monitor.data;
  const name = list.data?.find((p) => p.portfolio_id === portfolioId)?.name ?? data?.portfolios.find((p) => p.portfolio_id === portfolioId)?.name ?? portfolioId;
  const k = data?.kpis;
  const own = (alerts.data ?? []).filter((a) => a.portfolio_id === portfolioId);

  return (
    <div className="page wb-page">
      <header className="wb-head">
        <h1>{name}</h1>
        {data?.as_of_date && <span className="muted">As of {data.as_of_date}</span>}
      </header>
      {k && (
        <KeyFigures figures={[
          { label: "Exposure", value: formatEur(k.exposure_eur) },
          { label: "Financed emissions", value: `${formatNum(k.financed_emissions_ktco2e)} ktCO2e` },
          { label: "WACI", value: k.waci_tco2e_per_eur_m === null ? "" : `${formatNum(k.waci_tco2e_per_eur_m)} tCO2e/EUR m` },
          { label: "Issuers", value: String(k.issuer_count) },
          { label: "Hotspots", value: String(k.hotspot_count) },
          { label: "Engaged exposure", value: formatPct(k.engaged_exposure_pct) },
        ]} />
      )}
      <nav aria-label="Portfolio analysis" className="sub-nav">
        <a href={`#/portfolio-monitoring/ask?portfolio=${encodeURIComponent(portfolioId)}`}>Ask about this portfolio</a>
        <a href={`#/portfolio-monitoring/emissions?portfolio=${encodeURIComponent(portfolioId)}`}>Financed emissions analysis</a>
        {k && <span>WACI coverage {k.waci_coverage_pct == null ? "unknown" : formatPct(k.waci_coverage_pct)}</span>}
      </nav>
      <nav className="wb-tabs" role="tablist" aria-label="Portfolio">
        {TABS.map(([id, label]) => (
          <a key={id} role="tab" aria-selected={id === current} href={`#/portfolios/${encodeURIComponent(portfolioId)}/${id}`}>{label}</a>
        ))}
      </nav>
      {monitor.isError && <p className="error-text" role="alert">{(monitor.error as Error).message}</p>}
      {monitor.isPending && <p className="muted" role="status">Loading…</p>}
      {data && current === "holdings" && <Holdings issuers={data.issuers} />}
      {data && current === "climate" && (
        <>
          <h2>By sector</h2>
          <Breakdowns rows={data.by_sector} />
          <h2>By region</h2>
          <Breakdowns rows={data.by_region} />
          <h2>Charts</h2>
          {data.charts.length === 0 ? <p className="muted">No charts for this portfolio.</p> : <div className="wb-charts">{data.charts.map((c) => <ChartSpecView key={c.chart_id} spec={c} />)}</div>}
        </>
      )}
      {data && current === "engagement" && (
        <>
          <h2>Programme gaps</h2>
          {data.programme_gaps.length === 0 ? <p className="muted">No programme gaps.</p> : (
            <Table head={["Programme", "Assessed", "Flagged", "Average gap"]} numeric={["Assessed", "Flagged", "Average gap"]}>
              {data.programme_gaps.map((g) => (
                <tr key={g.programme_id}><td>{g.label}</td><td className="r">{g.assessed_issuers}</td><td className="r">{g.flagged_issuers}</td><td className="r">{g.avg_gap_score === null ? "—" : formatNum(g.avg_gap_score)}</td></tr>
              ))}
            </Table>
          )}
          <h2>Alerts</h2>
          {alerts.isError && <p role="alert">Alerts unavailable. Previously loaded alerts may be stale. <button onClick={() => void alerts.refetch()}>Retry alerts</button></p>}
            {alerts.isPending && <p role="status">Loading alerts…</p>}
            {alerts.isSuccess && own.length === 0 ? <p className="muted">No alerts for this portfolio.</p> : own.length > 0 && <AlertRows alerts={own} />}
        </>
      )}
    </div>
  );
}

/** A table of the page; the columns named in `numeric` are right-aligned (their cells carry class `r`). */
function Table({ head, numeric, children }: { head: string[]; numeric: string[]; children: React.ReactNode }) {
  return (
    <div className="table-wrap">
      <table className="data-table pf-table">
        <thead><tr>{head.map((h) => <th key={h} className={numeric.includes(h) ? "r" : undefined}>{h}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

function Holdings({ issuers }: { issuers: Issuer[] }) {
  return (
    <>
      <h2>Holdings</h2>
      {issuers.length === 0 ? <p className="muted" role="status">No registry-linked holdings yet.</p> : (
        <Table head={["Issuer", "Sector", "Region", "Exposure", "Financed emissions", "WACI", "Composite"]} numeric={["Exposure", "Financed emissions", "WACI", "Composite"]}>
          {issuers.map((i) => (
            <tr key={i.company_id} onClick={() => { window.location.hash = `#/companies/${encodeURIComponent(i.company_id)}/overview`; }}>
              <td><a href={`#/companies/${encodeURIComponent(i.company_id)}/overview`}>{i.issuer_name}</a></td>
              <td>{i.sector}</td>
              <td>{i.region}</td>
              <td className="r">{formatEur(i.exposure_eur)}</td>
              <td className="r">{formatNum(i.financed_emissions_ktco2e)} kt</td>
              <td className="r">{formatNum(i.waci_tco2e_per_eur_m)}</td>
              <td className="r">{formatNum(i.composite_risk_score)}</td>
            </tr>
          ))}
        </Table>
      )}
    </>
  );
}

function Breakdowns({ rows }: { rows: Breakdown[] }) {
  if (rows.length === 0) return <p className="muted">Nothing to break down.</p>;
  return (
    <Table head={["Name", "Weight", "Exposure", "Financed emissions", "Issuers"]} numeric={["Weight", "Exposure", "Financed emissions", "Issuers"]}>
      {rows.map((r) => (
        <tr key={r.label}><td>{r.label}</td><td className="r">{formatPct(r.weight_pct)}</td><td className="r">{formatEur(r.exposure_eur)}</td><td className="r">{formatNum(r.financed_emissions_ktco2e)} kt</td><td className="r">{r.issuer_count}</td></tr>
      ))}
    </Table>
  );
}

function AlertRows({ alerts }: { alerts: Alert[] }) {
  return (
    <Table head={["Company", "Category", "Status", "Observed", "Threshold", "Triggered"]} numeric={["Observed", "Threshold"]}>
      {alerts.map((a) => (
        <tr key={`${a.scope_id}/${a.alert_id}`}>
          <td>{a.company_name ?? a.company_id ?? "—"}</td>
          <td>{a.category}</td>
          <td>{a.status}</td>
          <td className="r">{formatNum(a.observed_value)}</td>
          <td className="r">{formatNum(a.threshold_value)}</td>
          <td>{a.triggered_at?.slice(0, 10) ?? "—"}</td>
        </tr>
      ))}
    </Table>
  );
}
