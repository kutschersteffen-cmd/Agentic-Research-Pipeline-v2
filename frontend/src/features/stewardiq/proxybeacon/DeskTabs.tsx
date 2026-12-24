import { useOpenTabInSight } from "../../../lib/useOpenTabInSight";

export const DESK_TABS = [
  { id: "overview", label: "Overview & Ingestion", path: "" },
  { id: "research", label: "Research & Ballot", path: "/research" },
  { id: "policy", label: "Voting Policy Engine", path: "/policy" },
  { id: "audit", label: "Audit Trail & Export", path: "/audit" },
  { id: "analytics", label: "Voting Analytics", path: "/analytics" },
] as const;
/** The tabs of the Proxy Desk; the What-If Simulator has its own address and shows them too. */
export function DeskTabs({ tab }: { tab: string }) {
  const row = useOpenTabInSight<HTMLElement>(tab);
  return (
    <nav className="tabs pd-tabs" aria-label="Proxy Desk" ref={row}>
      {DESK_TABS.map((t) => (
        <a key={t.id} href={`#/proxybeacon${t.path}`} aria-current={t.id === tab ? "page" : undefined}>{t.label}</a>
      ))}
      <a className="pd-whatif" href="#/whatif" aria-current={tab === "whatif" ? "page" : undefined}>What-If Simulator</a>
    </nav>
  );
}
