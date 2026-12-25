import { LineIcon } from "../LineIcon";
import { PageIcon } from "../Icon";
import { currentHref, sidebarGroupsFor } from "../../lib/sidebar";
import { WORKSPACES, type WorkspaceId } from "../../lib/processes";
import { WORKSPACE_ICON, workspaceHref } from "../../lib/workbench";

/** The list pane of an area (spec research-workbench, slice 1): the area's name, then its screens in groups. */
export function ListPane({ workspace, hash, onPick }: { workspace: WorkspaceId; hash: string; onPick: () => void }) {
  const w = WORKSPACES.find((x) => x.id === workspace)!;
  const groups = sidebarGroupsFor(w);
  const here = currentHref(hash, groups.flatMap((g) => g.links.map(([href]) => href)));

  return (
    <aside className="wb-list" aria-label={w.name} onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="wb-list-body">
        <h2><LineIcon name={WORKSPACE_ICON[workspace]} size={16} /><a href={workspaceHref(w.id)}>{w.name}</a></h2>
        {groups.map((g) => (
          <div key={g.title}>
            {g.title !== w.name && g.title !== w.short && <h3>{g.title}</h3>}
            <ul>
              {g.links.map(([href, label]) => <li key={href}><a href={href} aria-current={here === href ? "page" : undefined}><PageIcon page={label} />{label}</a></li>)}
            </ul>
          </div>
        ))}
      </div>
    </aside>
  );
}
