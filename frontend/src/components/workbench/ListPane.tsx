import { PageIcon } from "../Icon";
import { currentHref, sidebarGroupsFor } from "../../lib/sidebar";
import { WORKSPACES, type WorkspaceId } from "../../lib/processes";
import { stateProps, type WorkspaceState } from "../../lib/runningNow";
import { workspaceHref } from "../../lib/workbench";

/** The list pane of an area (spec research-workbench, slice 1): the area's name, then its screens in groups. */
export function ListPane({ workspace, hash, stateOf, onPick }: { workspace: WorkspaceId; hash: string; stateOf?: (id: WorkspaceId, page: string) => WorkspaceState; onPick: () => void }) {
  const w = WORKSPACES.find((x) => x.id === workspace)!;
  const groups = sidebarGroupsFor(w);
  const here = currentHref(hash, groups.flatMap((g) => g.links.map(([href]) => href)));

  return (
    <aside className="wb-list" aria-label={w.name} onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="wb-list-body">
        <h2 className="wb-name"><a href={workspaceHref(w.id)}>{w.name}</a></h2>
        {groups.map((g) => (
          <div key={g.title}>
            {g.title !== w.name && g.title !== w.short && <h3>{g.title}</h3>}
            <ul>
              {g.links.map(([href, label]) => <li key={href}><a href={href} {...(stateOf && stateProps(stateOf(workspace, href)))} aria-current={here === href ? "page" : undefined}><PageIcon page={label} />{label}</a></li>)}
            </ul>
          </div>
        ))}
      </div>
    </aside>
  );
}
