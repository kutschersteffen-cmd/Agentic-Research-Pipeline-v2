import "../../styles/stewardMeridian.css";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { WORKSPACES } from "../../lib/processes";
import { useMe } from "../../lib/reviewer";
import { currentHref, sidebarGroupsFor } from "../../lib/sidebar";
import { FilingsList } from "../../features/stewardiq/proxybeacon/desk/FilingsList";

const PROXY_DESK = "#/proxybeacon";
const PROXY_DESK_VIEWS = [
  [PROXY_DESK, "Overview & Ingestion"],
  ["#/proxybeacon/research", "Research & Ballot"],
  ["#/proxybeacon/policy", "Voting Policy Engine"],
  ["#/proxybeacon/audit", "Audit Trail & Export"],
  ["#/proxybeacon/analytics", "Voting Analytics"],
] as const;

/** StewardIQ's left pane: logging a contact, its screens, and the views of Proxy Desk under their own row, which folds. */
export function StewardIQList({ hash, search, onPick }: { hash: string; search?: string; onPick: () => void }) {
  const me = useMe();
  const navigate = useNavigate();
  const [open, setOpen] = useState(true);
  const w = WORKSPACES.find((x) => x.id === "stewardiq")!;
  const groups = sidebarGroupsFor(w);
  const here = currentHref(hash, groups.flatMap((g) => g.links.map(([href]) => href)));
  const view = currentHref(hash, PROXY_DESK_VIEWS.map(([href]) => href));

  return (
    <aside className="wb-list" aria-label="StewardIQ" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="wb-list-body">
        <h2><a href="#/stewardiq">StewardIQ</a></h2>
        {me && me.role !== "viewer" && <button type="button" className="btn-primary st-nav-log" onClick={() => { navigate("/stewardiq/log"); onPick(); }}>Log contact</button>}
        {groups.map((g) => (
          <div key={g.title}>
            {g.title !== w.name && g.title !== w.short && <h3>{g.title}</h3>}
            <ul>
              {g.links.map(([href, label]) => href === PROXY_DESK ? (
                <li key={href}>
                  <div className="wb-list-row">
                    <a href={href} aria-current={here === href && !open ? "page" : undefined}>{label}</a>
                    <button type="button" className="wb-tree-toggle" aria-label={`${open ? "Collapse" : "Expand"} Proxy Desk views`} aria-expanded={open} onClick={() => setOpen((v) => !v)}>
                      {open ? "▾" : "▸"}
                    </button>
                  </div>
                  {open && (
                    <ul className="wb-list-views" aria-label="Proxy Desk views">
                      {PROXY_DESK_VIEWS.map(([to, name]) => <li key={to}><a href={to} aria-current={view === to ? "page" : undefined}>{name}</a></li>)}
                    </ul>
                  )}
                  {open && <FilingsList open={new URLSearchParams(search).get("meeting")} />}
                </li>
              ) : <li key={href}><a href={href} aria-current={here === href ? "page" : undefined}>{label}</a></li>)}
            </ul>
          </div>
        ))}
      </div>
    </aside>
  );
}
