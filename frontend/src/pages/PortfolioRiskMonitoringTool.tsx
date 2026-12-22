import { ScreenHead } from "../components/ScreenHead";
import { useState } from "react";
import { PortfolioPaneProvider } from "../context/PortfolioPaneContext";
import { PersistentSelectionPane } from "../components/PersistentSelectionPane";
import { PortfolioAnalytics } from "./portfolio-monitoring/PortfolioAnalytics";
import { MonitoringAlerts } from "./portfolio-monitoring/MonitoringAlerts";
import { FinancedEmissions } from "./portfolio-monitoring/FinancedEmissions";
import { CompanyProfiles } from "./portfolio-monitoring/CompanyProfiles";
import { AskThePortfolio } from "./portfolio-monitoring/AskThePortfolio";
import { HoldingsIntake } from "./portfolio-monitoring/HoldingsIntake";
import { useReportScreenTitle } from "../lib/screenTitle";
import { PortfolioTabs } from "./portfolios/PortfolioTabs";
import { openingSubTab, SHOWN_SUB_TABS, SUB_TABS } from "../lib/subTabs";

/** One top-level tool (spec §9): a persistent portfolio/date selection
 * pane that isn't itself a sub-tab, plus one MECE sub-tab per capability
 * area. */
type SendUniverse = (to: "argus" | "transitionPlan", path: string, count: number) => Promise<void> | void;

export function PortfolioRiskMonitoringTool({ initialSub, onSendUniverse }: { initialSub?: string; onSendUniverse?: SendUniverse }) {
  return (
    <PortfolioPaneProvider>
      <Inner initialSub={initialSub} onSendUniverse={onSendUniverse} />
    </PortfolioPaneProvider>
  );
}

type SubId = (typeof SUB_TABS)[number]["id"];

function Inner({ initialSub, onSendUniverse }: { initialSub?: string; onSendUniverse?: SendUniverse }) {
  const [sub, setSub] = useState<SubId>(() => openingSubTab(initialSub));

  if (sub === "holdings") return <HoldingsPage onSendUniverse={onSendUniverse} />;
  return (
    <div className="page scr-page ds-page pf-page">
      <ScreenHead reportTitle workspace={["Portfolios", "#/portfolios"]} crumbs={[["Portfolio analytics"]]} title="Portfolio analytics" lead="Pick portfolios and a date above; every tab uses them." />
      <PersistentSelectionPane onSendUniverse={onSendUniverse} />

      <nav className="sub-nav">
        {SHOWN_SUB_TABS.map((id) => SUB_TABS.find((t) => t.id === id)!).map((t) => (
          <button key={t.id} className={t.id === sub ? "nav-tab active" : "nav-tab"} aria-pressed={t.id === sub} onClick={() => setSub(t.id)}>
            {t.label}
          </button>
        ))}
      </nav>

      {sub === "analytics" && <PortfolioAnalytics onSendUniverse={onSendUniverse} />}
      {sub === "emissions" && <FinancedEmissions />}
      {sub === "monitoring" && <MonitoringAlerts />}
      {sub === "profiles" && <CompanyProfiles />}
      {sub === "ask" && <AskThePortfolio />}
    </div>
  );
}

/** Holdings Intake keeps the head and tab row of the Portfolios list, so opening it from there does not look like another workspace. */
function HoldingsPage({ onSendUniverse }: { onSendUniverse?: SendUniverse }) {
  useReportScreenTitle("Holdings Intake");
  return (
    <div className="page wb-page pf-page">
      <header className="page-bar"><h1>Portfolios</h1></header>
      <PortfolioTabs current="#/portfolio-monitoring/holdings" />
      <HoldingsIntake />
      <PersistentSelectionPane onSendUniverse={onSendUniverse} />
    </div>
  );
}
