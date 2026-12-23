const TABS = [["figures", "#/stewardiq/reports/figures", "Figures"], ["case-studies", "#/stewardiq/reports/case-studies", "Case studies"], ["standard", "#/stewardship/reporting", "Standard reports"]] as const;

/** The tabs of `Reports`. */
export function ReportTabs({ current }: { current: (typeof TABS)[number][0] }) {
  return (
    <nav className="dk-tabs" aria-label="Reports">
      {TABS.map(([id, href, label]) => <a key={id} href={href} aria-current={id === current ? "page" : undefined}>{label}</a>)}
    </nav>
  );
}
