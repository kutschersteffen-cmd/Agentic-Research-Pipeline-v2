import { useQuery } from "@tanstack/react-query";
import { lastPortfolio } from "../../features/data_hub/portfolios/lastPortfolio";
import { portfoliosQuery, summaryQuery } from "../../features/data_hub/portfolios/queries";

const ALERTS = "#/portfolio-monitoring/monitoring";
/** The pages of the list and of Load holdings; every other address of the area shows one portfolio's figures, or the alerts. */
const LIST_PAGES = ["#/portfolios", "#/portfolios/load"];

/** The left pane of Portfolios (spec portfolios-workspace, decision 1): its three pages. `onPick` runs when a link is followed
 * (a phone then shows the page, not the pane). */
export function PortfolioListPane({ hash, onPick }: { hash: string; onPick: () => void }) {
  const portfolios = useQuery(portfoliosQuery).data;
  const known = (id: string | null) => portfolios?.find((p) => p.portfolio_id === id)?.portfolio_id;
  const last = known(lastPortfolio());
  const largest = useQuery({ ...summaryQuery, enabled: portfolios !== undefined && !last }).data?.[0]?.portfolio_id;
  const portfolio = last ?? largest ?? portfolios?.[0]?.portfolio_id;
  const inList = LIST_PAGES.includes(hash);
  const pages = [
    { label: "Portfolios", href: "#/portfolios", note: portfolios ? `${portfolios.length} portfolios` : "\u00a0", current: inList },
    { label: "Portfolio Analytics", href: portfolio ? `#/portfolios/${encodeURIComponent(portfolio)}/overview` : "#/portfolios", note: "holdings · ESG · emissions", current: !inList && hash !== ALERTS },
    { label: "Alerts & Rules", href: ALERTS, note: "thresholds", current: hash === ALERTS },
  ];
  return (
    <aside className="wb-list" aria-label="Portfolios" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="wb-list-body">
        <h2>Portfolios</h2>
        <ul>
          {pages.map(({ label, href, note, current }) => (
            <li key={label}>
              <div className="wb-proc-step" data-active={current ? "true" : undefined}>
                <span className="wb-proc-dot" data-state={current ? "active" : "idle"} aria-hidden="true" />
                <div className="wb-proc-main">
                  <a className="wb-proc-link" href={href} aria-current={current ? (href === hash ? "page" : "true") : undefined}>{label}</a>
                  <span className="wb-proc-meta">{note}</span>
                </div>
              </div>
            </li>
          ))}
        </ul>
      </div>
    </aside>
  );
}
