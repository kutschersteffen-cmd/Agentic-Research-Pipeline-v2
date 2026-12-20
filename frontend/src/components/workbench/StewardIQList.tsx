import "../../styles/stewardMeridian.css";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { analyticsApi, analyticsKeys } from "../../features/stewardiq/proxybeacon/analyticsApi";
import { WORKSPACES } from "../../lib/processes";
import { currentHref, sidebarGroupsFor } from "../../lib/sidebar";
import { screenMeta, WORKSPACE_DONE_WHEN, type ScreenDotState } from "../../lib/workbenchGuidance";

const PROXYBEACON_SUBS = [
  { href: "#/proxybeacon", label: "Ballots & grounding" },
  { href: "#/proxybeacon/analytics", label: "ProxyDesk · Analytics" },
  { href: "#/proxybeacon/lab", label: "SEC lab" },
  { href: "#/proxybeacon/policy", label: "Policy & backtest" },
  { href: "#/proxybeacon/shadow", label: "Shadow & audit" },
] as const;

/** StewardIQ's left navigation panel (Meridian × Argus Flow):
 * locked 44px head with steel square, workspace screens with live status dots & collapsible ProxyBeacon/ProxyDesk sub-tree,
 * collapsible Dashboards list, and pinned Done-when footer. */
export function StewardIQList({ hash, search, onPick, statusDots }: { hash: string; search: string; onPick: () => void; statusDots?: Record<string, ScreenDotState> }) {
  const [pbOpen, setPbOpen] = useState(true);
  const [dashOpen, setDashOpen] = useState(true);

  const w = WORKSPACES.find((x) => x.id === "stewardiq")!;
  const groups = sidebarGroupsFor(w);
  const here = currentHref(hash, groups.flatMap((g) => g.links.map(([href]) => href)));
  const isProxyBeacon = hash.startsWith("#/proxybeacon");

  const params = new URLSearchParams(search);
  const activeDashId = params.get("dashboard");

  const dashboardsQ = useQuery({
    queryKey: analyticsKeys.dashboards,
    queryFn: analyticsApi.dashboards,
    retry: false,
  });

  const dashboards = dashboardsQ.data ?? [];

  return (
    <aside className="wb-list st-nav" aria-label="StewardIQ" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="st-nav-head">
        <span className="st-nav-sq" aria-hidden="true" />
        <h2><a href="#/stewardiq">StewardIQ</a></h2>
      </div>

      <div className="wb-list-body st-nav-body">
        {groups.map((g) => (
          <div key={g.title}>
            {g.title !== w.name && g.title !== w.short && <h3>{g.title}</h3>}
            <ul>
              {g.links.map(([href, label]) => {
                const isPbLink = href === "#/proxybeacon";
                const active = here === href && !isPbLink ? true : isPbLink && hash === "#/proxybeacon";
                const meta = screenMeta(href);
                const dotState = statusDots?.[href] ?? (active ? "active" : "idle");
                return (
                  <li key={href}>
                    <div className="wb-list-row">
                      <div className="wb-proc-step" data-active={active ? "true" : undefined}>
                        <span className="wb-proc-dot" data-state={dotState} aria-hidden="true" />
                        <div className="wb-proc-main">
                          <a className="wb-proc-link" href={href} aria-current={active ? "page" : undefined}>
                            {label}
                          </a>
                          {meta && <span className="wb-proc-meta">{meta}</span>}
                        </div>
                      </div>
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
                          const subActive = hash === sub.href || (sub.href === "#/proxybeacon" && isProxyBeacon && hash === "#/proxybeacon/");
                          return (
                            <li key={sub.href} data-state={subActive ? "now" : "wait"} aria-current={subActive ? "page" : undefined}>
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
      </div>
      <div className="wb-done-when">
        <strong>Done when</strong>
        {WORKSPACE_DONE_WHEN.stewardiq}
      </div>
    </aside>
  );
}
