import { useQuery } from "@tanstack/react-query";
import type { S } from "../../../types";
import { SideMark } from "./FigureTable";
import { styleLabel } from "./labels";
import { useHoldingsText } from "../release/useHoldingsText";
import { portfoliosQuery } from "./queries";
import { SIDE_COLORS } from "./widgets";
import { Icon } from "../../../components/Icon";

export const ALL = "all";
type Portfolio = S["PortfolioPositions"];
/** What the address says: which portfolio is open, in which view, and beside which other one. */
export type Shown = { portfolioId: string; view: string; compare: string | null };
export const addressOf = ({ portfolioId, view, compare }: Shown) =>
  `#/portfolios/${encodeURIComponent(portfolioId)}/${view}${compare && compare !== portfolioId ? `?compare=${encodeURIComponent(compare)}` : ""}`;

/** Which portfolio, what it is compared with, and the buttons for the whole page. It stands while the figures load. */
export function AnalyticsHead({ shown, portfolio, compared, comparing, onPanel }: {
  shown: Shown;
  portfolio: Portfolio | undefined;
  /** The second portfolio, once it is loaded. */
  compared: Portfolio | undefined;
  /** Another second portfolio is on its way, the former one still stands. */
  comparing: boolean;
  onPanel: (kind: "ask" | "style" | "export" | "details") => void;
}) {
  const names = useQuery(portfoliosQuery).data ?? [];
  const { portfolioId, compare } = shown;
  /** The portfolios whose holdings are shown: a release is named only when it brought all of them. */
  const idsOf = (shownPortfolio: Portfolio | undefined) => names.map((p) => p.portfolio_id).filter((id) => shownPortfolio?.portfolio_id === ALL || id === shownPortfolio?.portfolio_id);
  const holdings = useHoldingsText(portfolio?.as_of, idsOf(portfolio));
  const comparedHoldings = useHoldingsText(compared?.as_of, idsOf(compared));
  const go = (change: Partial<Shown>) => { window.location.hash = addressOf({ ...shown, ...change }); };
  const options = [{ portfolio_id: ALL, name: "All portfolios" }, ...names].map((p) => ({ id: p.portfolio_id, option: <option key={p.portfolio_id} value={p.portfolio_id}>{p.name}</option> }));
  return (
    <>
      <div className="pf-filters">
        <label className="pf-field pf-wide">Portfolio
          <select value={portfolioId} onChange={(e) => go({ portfolioId: e.target.value })}>{options.map((o) => o.option)}</select>
        </label>
        <label className="pf-field pf-wide">Compare with
          <select aria-busy={comparing} value={compare ?? ""} onChange={(e) => go({ compare: e.target.value || null })}>
            <option value="">No comparison</option>
            {options.filter((o) => o.id !== portfolioId).map((o) => o.option)}
          </select>
        </label>
        {compare && <button type="button" onClick={() => go({ portfolioId: compare, compare: portfolioId })}>Swap</button>}
        <span className="pf-end wg-actions">
          <button type="button" className="wg-button" disabled={!portfolio?.positions.length} onClick={() => onPanel("ask")}>Ask ARP</button>
          <button type="button" className="wg-button" onClick={() => onPanel("style")}><Icon name="Style" />Style</button>
          <button type="button" className="wg-button" disabled={!portfolio?.positions.length} onClick={() => onPanel("export")}><Icon name="Download" />Export</button>
        </span>
      </div>
      <p className="pf-details">
        <span>{compared && <SideMark color={SIDE_COLORS[0]} />}{portfolio ? details(portfolio, names.length, !!compared, holdings) : "\u00a0"}</span>
        {portfolio && portfolioId !== ALL && <button type="button" className="link-button" onClick={() => onPanel("details")}>Edit details</button>}
      </p>
      {compared && <p className="pf-details"><span><SideMark color={SIDE_COLORS[1]} />{details(compared, names.length, true, comparedHoldings)}</span></p>}
    </>
  );
}

function details({ portfolio_id, name, legal_entity, style }: Portfolio, portfolios: number, named: boolean, holdings: string | null): string {
  const what = portfolio_id === ALL ? [`${portfolios} portfolios`] : [legal_entity, styleLabel(style)].filter(Boolean);
  return [...(named ? [name] : []), ...what, holdings ?? "no holdings"].join(" · ");
}
