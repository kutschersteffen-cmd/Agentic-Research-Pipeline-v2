import "../../styles/stewardMeridian.css";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { WORKSPACES } from "../../lib/processes";
import { useMe } from "../../lib/reviewer";
import { currentHref, sidebarGroupsFor } from "../../lib/sidebar";
import { screenMeta, type ScreenDotState } from "../../lib/workbenchGuidance";

const PROXYBEACON_SUBS = [
  { href: "#/proxybeacon", label: "Verify research" },
  { href: "#/proxybeacon/corrections", label: "Corrections" },
  { href: "#/proxybeacon/policy", label: "Policies" },
  { href: "#/proxybeacon/analytics", label: "Voting Analytics" },
] as const;

/** StewardIQ's left navigation panel (Meridian × Argus Flow):
 * locked 44px head with steel square, workspace screens with live status dots & collapsible Proxy Desk sub-tree,
 * and pinned Done-when footer. */
export function StewardIQList({ hash, onPick, statusDots }: { hash: string; search?: string; onPick: () => void; statusDots?: Record<string, ScreenDotState> }) {
  const me = useMe();
  const navigate = useNavigate();
  const [pbOpen, setPbOpen] = useState(true);

  const w = WORKSPACES.find((x) => x.id === "stewardiq")!;
  const groups = sidebarGroupsFor(w);
  const here = currentHref(hash, groups.flatMap((g) => g.links.map(([href]) => href)));
  const isProxyBeacon = hash.startsWith("#/proxybeacon");

  return (
    <aside className="wb-list st-nav" aria-label="StewardIQ" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="st-nav-head">
        <span className="st-nav-sq" aria-hidden="true" />
        <h2><a href="#/stewardiq">StewardIQ</a></h2>
      </div>

      <div className="wb-list-body st-nav-body">
        {me && me.role !== "viewer" && <button type="button" className="btn-primary st-nav-log" onClick={() => { navigate("/stewardiq/log"); onPick(); }}>Log contact</button>}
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
                          aria-label={pbOpen ? "Collapse Proxy Desk views" : "Expand Proxy Desk views"}
                          aria-expanded={pbOpen}
                          onClick={() => setPbOpen((v) => !v)}
                        >
                          {pbOpen ? "▾" : "▸"}
                        </button>
                      )}
                    </div>
                    {isPbLink && pbOpen && (
                      <ol className="wb-step-tree" aria-label="Proxy Desk views">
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
      </div>
    </aside>
  );
}
