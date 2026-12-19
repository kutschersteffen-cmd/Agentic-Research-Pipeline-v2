import { currentHref, sidebarGroupsFor } from "../../lib/sidebar";
import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { WORKSPACES, type WorkspaceId } from "../../lib/processes";
import { runListQuery } from "../../lib/sharedQueries";
import { runTitle } from "../../lib/runningNow";
import { percentDone, workspaceActivity } from "../../lib/workspacePage";
import { api } from "../../api/client";
import { companiesSummary } from "../../lib/argusStart";

/** The list pane of an area (spec research-workbench, slice 1): the area's name, then its screens in groups. The area's name is the way to its overview page (on a phone the list is the page until a link is followed). A group named like
 * the area has no title of its own. `onPick` runs when a link is followed (a phone then shows the page, not the list).
 * `children` sit on top, under the name (the app puts RunningNow there). */
export function ListPane({ workspace, hash, onPick, children }: { workspace: WorkspaceId; hash: string; onPick: () => void; children?: ReactNode }) {
  const w = WORKSPACES.find((x) => x.id === workspace)!;
  const groups = sidebarGroupsFor(w);
  const here = currentHref(hash, groups.flatMap((g) => g.links.map(([href]) => href)));
  return (
    <aside className="wb-list" aria-label={w.name} onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <h2><a href={`#/${w.id}`}>{w.name}</a></h2>
      {children}
      {groups.map((g) => (
        <div key={g.title}>
          {g.title !== w.name && g.title !== w.short && <h3>{g.title}</h3>}
          <ul>
            {g.links.map(([href, label]) => (
              <li key={href}>
                <a href={href} aria-current={here === href ? "page" : undefined}>{label}</a>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </aside>
  );
}

/** On top of the list pane, what the workspace runs now: each run with a progress bar, or "Running" while it has nothing to count
 * (Steffen 2026-12-15: the left panel holds the workspace's screens, and on top what is running). In Argus, extractions still being set up
 * follow, once they name a company (spec showcase-argus-fixes, decided item 7). */
export function RunningNow({ workspace }: { workspace: WorkspaceId }) {
  const w = WORKSPACES.find((x) => x.id === workspace)!;
  const running = workspaceActivity(w, useQuery(runListQuery).data ?? []).running;
  const flows = useQuery({ queryKey: ["argus", "flows"], queryFn: () => api.listArgusFlows(), enabled: workspace === "argus" }).data?.flows ?? [];
  const drafts = flows.filter((f) => !f.run_id && f.companies.length > 0);
  if (!running.length && !drafts.length) return null;
  return (
    <ul className="wb-running" aria-label="Running now">
      {running.map((r) => {
        const { text, href } = runTitle(r);
        const pct = percentDone(r);
        return (
          <li key={r.run_id}>
            <a href={href}>
              <span>{text.slice(text.indexOf(": ") + 2)}</span>
              {pct === null ? <small>Running</small> : <><progress max={100} value={pct} aria-label={`${pct}% done`} /><small>{pct}%</small></>}
            </a>
          </li>
        );
      })}
      {drafts.map((f) => (
        <li key={f.flow_id}>
          <a href={`#/argus/${encodeURIComponent(f.flow_id)}/1`}><span>{companiesSummary(f.companies.map((c) => c.name))}</span><small>In setup</small></a>
        </li>
      ))}
    </ul>
  );
}
