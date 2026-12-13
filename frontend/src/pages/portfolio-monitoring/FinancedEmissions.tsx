import { PortfolioMonitor } from "../../features/stewardiq";
import { usePortfolioPane } from "../../context/usePortfolioPane";

/** The Financed emissions tab: the StewardIQ portfolio monitor for the pane's portfolio (one selected = that
 * portfolio, otherwise all). */
export function FinancedEmissions() {
  const { selectedPortfolioIds } = usePortfolioPane();
  return <PortfolioMonitor portfolioId={selectedPortfolioIds.length === 1 ? selectedPortfolioIds[0] : ""} />;
}
