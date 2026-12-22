const TABS: [href: string, label: string][] = [
  ["#/portfolios", "All portfolios"],
  ["#/portfolio-monitoring/holdings", "Holdings Intake"],
  ["#/portfolio-monitoring/analytics", "Analytics"],
  ["#/portfolio-monitoring/emissions", "Financed Emissions"],
  ["#/portfolio-monitoring/profiles", "Company Profiles"],
  ["#/portfolio-monitoring/monitoring", "Alerts & Rules"],
  ["#/portfolio-monitoring/ask", "Ask Portfolio"],
];

/** The tab row under the Portfolios head; `current` is the address of the tab that is open. */
export function PortfolioTabs({ current }: { current: string }) {
  return (
    <nav className="co-tabs" aria-label="Portfolio tools">
      {TABS.map(([href, label]) => <a key={href} href={href} aria-current={href === current ? "page" : undefined}>{label}</a>)}
    </nav>
  );
}
