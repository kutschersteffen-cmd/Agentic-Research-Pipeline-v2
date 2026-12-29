import "../../styles/stewardMeridian.css";
import { useQuery } from "@tanstack/react-query";
import { Icon, PaneIcon } from "../Icon";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { reviewKeys, reviewsApi } from "../../features/stewardiq/proxybeacon/reviews";
import { WORKSPACES } from "../../lib/processes";
import { useMe } from "../../lib/reviewer";
import { stateProps } from "../../lib/runningNow";
import { currentHref, sidebarGroupsFor } from "../../lib/sidebar";
import { useWorkspaceStates } from "../../lib/useInbox";
import { FilingsList } from "../../features/stewardiq/proxybeacon/desk/FilingsList";

const PROXY_DESK = "#/proxybeacon";
const AUDIT = "#/proxybeacon/audit";
const PROXY_DESK_VIEWS = [
  [PROXY_DESK, "Overview & Ingestion"],
  ["#/proxybeacon/research", "Research & Ballot"],
  ["#/proxybeacon/policy", "Voting Policy Engine"],
  [AUDIT, "Audit Trail & Export"],
  ["#/whatif", "What-If Simulator"],
  ["#/proxybeacon/analytics", "Voting Analytics"],
] as const;

/** How many corrections there are, as on the tab the phone shows; only asked for inside Proxy Desk. */
function OpenCorrections() {
  const count = useQuery({ queryKey: reviewKeys.corrections, queryFn: reviewsApi.corrections, staleTime: 60_000 }).data?.length;
  return count ? <>{` (${count})`}</> : null;
}

/** StewardIQ's left pane: logging a contact, its screens, and the views of Proxy Desk under their own row, which folds. */
export function StewardIQList({ hash, search, onPick }: { hash: string; search?: string; onPick: () => void }) {
  const me = useMe();
  const navigate = useNavigate();
  const [open, setOpen] = useState(true);
  const w = WORKSPACES.find((x) => x.id === "stewardiq")!;
  const groups = sidebarGroupsFor(w);
  const stateOf = useWorkspaceStates();
  const here = currentHref(hash, groups.flatMap((g) => g.links.map(([href]) => href)));
  const view = currentHref(hash, PROXY_DESK_VIEWS.map(([href]) => href));

  return (
    <aside className="wb-list" aria-label="StewardIQ" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="wb-list-body">
        <h2 className="wb-name"><a href="#/stewardiq">StewardIQ</a></h2>
        {me && me.role !== "viewer" && <button type="button" className="secondary st-nav-log" aria-current={hash.startsWith("#/stewardiq/log") ? "page" : undefined} onClick={() => { navigate("/stewardiq/log"); onPick(); }}><Icon name="Note" />Log contact</button>}
        {groups.map((g) => (
          <div key={g.title}>
            {g.title !== w.name && g.title !== w.short && <h3>{g.title}</h3>}
            <ul>
              {g.links.map(([href, label]) => href === PROXY_DESK ? (
                <li key={href}>
                  <div className="wb-list-row">
                    <a href={href} {...stateProps(stateOf("stewardiq", href))} aria-current={here === href && !open ? "page" : undefined}><PaneIcon page={label} />{label}</a>
                    <button type="button" className="wb-tree-toggle" aria-label={`${open ? "Collapse" : "Expand"} Proxy Desk views`} aria-expanded={open} onClick={() => setOpen((v) => !v)}>
                      <Icon name="Deeper" />
                    </button>
                  </div>
                  {open && (
                    <ul className="wb-sub" aria-label="Proxy Desk views">
                      {PROXY_DESK_VIEWS.map(([to, name]) => <li key={to}><a href={to} aria-current={view === to ? "page" : undefined}>{name}{to === AUDIT && view && <OpenCorrections />}</a></li>)}
                    </ul>
                  )}
                  {open && view && <FilingsList open={new URLSearchParams(search).get("meeting")} />}
                </li>
              ) : <li key={href}><a href={href} {...stateProps(stateOf("stewardiq", href))} aria-current={here === href ? "page" : undefined}><PaneIcon page={label} />{label}</a></li>)}
            </ul>
          </div>
        ))}
      </div>
    </aside>
  );
}
