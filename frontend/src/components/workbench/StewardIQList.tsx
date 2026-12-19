import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { analyticsApi, analyticsKeys } from "../../features/stewardiq/proxybeacon/analyticsApi";
import { WORKSPACES } from "../../lib/processes";
import { currentHref, sidebarGroupsFor } from "../../lib/sidebar";

const PROXYBEACON_SUBS = [
  { href: "#/proxybeacon", label: "Ballots & grounding" },
  { href: "#/proxybeacon/analytics", label: "Analytics & Studio" },
  { href: "#/proxybeacon/lab", label: "SEC lab" },
  { href: "#/proxybeacon/policy", label: "Policy & backtest" },
  { href: "#/proxybeacon/shadow", label: "Shadow & audit" },
] as const;

/** StewardIQ's left navigation panel (matching ThemeLabList & Argus ListPane):
 * workspace screens with a collapsible ProxyBeacon sub-tree, plus collapsible Dashboards and Fund Groups lists. */
export function StewardIQList({ hash, search, onPick }: { hash: string; search: string; onPick: () => void }) {
  const [pbOpen, setPbOpen] = useState(true);
  const [dashOpen, setDashOpen] = useState(true);
  const [groupsOpen, setGroupsOpen] = useState(true);

  const w = WORKSPACES.find((x) => x.id === "stewardiq")!;
  const groups = sidebarGroupsFor(w);
  const here = currentHref(hash, groups.flatMap((g) => g.links.map(([href]) => href)));
  const isProxyBeacon = hash.startsWith("#/proxybeacon");

  const params = new URLSearchParams(search);
  const activeDashId = params.get("dashboard");
  const activeGroupId = params.get("group");

  const dashboardsQ = useQuery({
    queryKey: analyticsKeys.dashboards,
    queryFn: analyticsApi.dashboards,
    retry: false,
  });
  const fundGroupsQ = useQuery({
    queryKey: analyticsKeys.fundGroups,
    queryFn: analyticsApi.fundGroups,
    retry: false,
  });

  const dashboards = dashboardsQ.data ?? [];
  const fundGroups = fundGroupsQ.data ?? [];

  return (
    <aside className="wb-list" aria-label="StewardIQ" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <h2><a href="#/stewardiq">StewardIQ</a></h2>

      {groups.map((g) => (
        <div key={g.title}>
          {g.title !== w.name && g.title !== w.short && <h3>{g.title}</h3>}
          <ul>
            {g.links.map(([href, label]) => {
              const isPbLink = href === "#/proxybeacon";
              return (
                <li key={href}>
                  <div className="wb-list-row">
                    <a href={href} aria-current={here === href && !isPbLink ? "page" : isPbLink && hash === "#/proxybeacon" ? "page" : undefined}>
                      {label}
                    </a>
                    {isPbLink && (
                      <button
                        type="button"
                        className="wb-tree-toggle"
                        aria-label={pbOpen ? "Collapse ProxyBeacon views" : "Expand ProxyBeacon views"}
                        aria-expanded={pbOpen}
                        onClick={() => setPbOpen((v) => !v)}
                      >
                        {pbOpen ? "▾" : "▸"}
                      </button>
                    )}
                  </div>
                  {isPbLink && pbOpen && (
                    <ol className="wb-step-tree" aria-label="ProxyBeacon views">
                      {PROXYBEACON_SUBS.map((sub) => {
                        const active = hash === sub.href || (sub.href === "#/proxybeacon" && isProxyBeacon && hash === "#/proxybeacon/");
                        return (
                          <li key={sub.href} data-state={active ? "now" : "wait"} aria-current={active ? "page" : undefined}>
                            <span className="wb-step-dot" aria-hidden="true" />
                            <a href={sub.href}>{sub.label}</a>
                          </li>
                        );
                      })}
                    </ol>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      ))}

      <div className="wb-list-row">
        <h3>Dashboards</h3>
        <button
          type="button"
          className="wb-tree-toggle"
          aria-label={dashOpen ? "Collapse dashboards" : "Expand dashboards"}
          aria-expanded={dashOpen}
          onClick={() => setDashOpen((v) => !v)}
        >
          {dashOpen ? "▾" : "▸"}
        </button>
      </div>
      {dashOpen && (
        <ul>
          {dashboards.map((d) => (
            <li key={d.dashboard_id}>
              <a
                href={`#/proxybeacon/analytics?dashboard=${encodeURIComponent(d.dashboard_id)}`}
                aria-current={activeDashId === d.dashboard_id ? "true" : undefined}
              >
                {d.name}
              </a>
            </li>
          ))}
          {dashboards.length === 0 && (
            <li className="wb-list-empty">{dashboardsQ.isPending ? "Loading…" : "No dashboards yet"}</li>
          )}
        </ul>
      )}

      <div className="wb-list-row">
        <h3>Fund Groups</h3>
        <button
          type="button"
          className="wb-tree-toggle"
          aria-label={groupsOpen ? "Collapse fund groups" : "Expand fund groups"}
          aria-expanded={groupsOpen}
          onClick={() => setGroupsOpen((v) => !v)}
        >
          {groupsOpen ? "▾" : "▸"}
        </button>
      </div>
      {groupsOpen && (
        <ul>
          {fundGroups.map((g) => (
            <li key={g.group_id} className="wb-row">
              <a
                href={`#/proxybeacon/analytics?group=${encodeURIComponent(g.group_id)}`}
                aria-current={activeGroupId === g.group_id ? "true" : undefined}
              >
                {g.name}
              </a>
              <span className="wb-count-text">{g.fund_ids?.length ?? 0}</span>
            </li>
          ))}
          {fundGroups.length === 0 && (
            <li className="wb-list-empty">{fundGroupsQ.isPending ? "Loading…" : "No saved fund groups"}</li>
          )}
        </ul>
      )}
    </aside>
  );
}
