import { LineIcon } from "../LineIcon";
import { PageIcon } from "../Icon";
import { useQuery } from "@tanstack/react-query";
import { lastPortfolio } from "../../features/data_hub/portfolios/lastPortfolio";
import { portfoliosQuery, summaryQuery } from "../../features/data_hub/portfolios/queries";

const ALERTS = "#/portfolios/alerts";

/** The left pane of Portfolios (spec portfolios-workspace, decision 1): its three pages. `onPick` runs when a link is followed
 * (a phone then shows the page, not the pane). */
export function PortfolioListPane({ hash, onPick }: { hash: string; onPick: () => void }) {
  const portfolios = useQuery(portfoliosQuery).data;
  const known = (id: string | null) => portfolios?.find((p) => p.portfolio_id === id)?.portfolio_id;
  const last = known(lastPortfolio());
  const largest = useQuery({ ...summaryQuery, enabled: portfolios !== undefined && !last }).data?.[0]?.portfolio_id;
  const portfolio = last ?? largest ?? portfolios?.[0]?.portfolio_id;
  const inList = hash === "#/portfolios";
  const pages = [
    { label: "Portfolios", href: "#/portfolios", current: inList },
    { label: "Portfolio Analytics", href: portfolio ? `#/portfolios/${encodeURIComponent(portfolio)}/overview` : "#/portfolios", current: !inList && hash !== ALERTS },
    { label: "Alerts & Rules", href: ALERTS, current: hash === ALERTS },
  ];
  return (
    <aside className="wb-list" aria-label="Portfolios" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="wb-list-body">
        <h2><LineIcon name="Portfolios" size={16} />Portfolios</h2>
        <ul>
          {pages.map(({ label, href, current }) => (
            <li key={label}><a href={href} aria-current={current ? (href === hash ? "page" : "true") : undefined}><PageIcon page={label} />{label}</a></li>
          ))}
        </ul>
      </div>
    </aside>
  );
}
