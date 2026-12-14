import { Suspense, lazy } from "react";
import { usePortfolioPane } from "../../context/usePortfolioPane";

const PortfolioMonitor = lazy(() => import("./monitor/PortfolioMonitor").then((x) => ({ default: x.PortfolioMonitor })));

/** The Financed emissions tab: the StewardIQ portfolio monitor for the pane's portfolio (one selected = that
 * portfolio, otherwise all). The page is lazy, so it waits behind its own fallback and the header, pane and tabs stay. */
export function FinancedEmissions() {
  const { selectedPortfolioIds } = usePortfolioPane();
  return (
    <Suspense fallback={<p className="muted" role="status">Loading…</p>}>
      <PortfolioMonitor portfolioId={selectedPortfolioIds.length === 1 ? selectedPortfolioIds[0] : ""} />
    </Suspense>
  );
}
