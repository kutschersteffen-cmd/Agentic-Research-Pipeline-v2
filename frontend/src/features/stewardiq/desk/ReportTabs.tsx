const TABS = [["reports", "#/stewardiq/reports/reports", "Reports"], ["figures", "#/stewardiq/reports/figures", "Figures"], ["case-studies", "#/stewardiq/reports/case-studies", "Case studies"], ["ledger", "#/stewardiq/reports/ledger", "Engagement ledger"], ["outcomes", "#/stewardiq/reports/outcomes", "Outcome texts"]] as const;

/** The tabs of `Reports`. */
export function ReportTabs({ current }: { current: (typeof TABS)[number][0] }) {
  return (
    <nav className="tabs" aria-label="Reports">
      {TABS.map(([id, href, label]) => <a key={id} href={href} aria-current={id === current ? "page" : undefined}>{label}</a>)}
    </nav>
  );
}
