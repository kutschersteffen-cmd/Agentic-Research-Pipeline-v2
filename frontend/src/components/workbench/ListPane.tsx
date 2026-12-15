import { currentHref, sidebarGroupsFor } from "../../lib/sidebar";
import { WORKSPACES, type WorkspaceId } from "../../lib/processes";

/** The list pane of an area (spec research-workbench, slice 1): the area's name, then its screens in groups. A group named like
 * the area has no title of its own. `onPick` runs when a link is followed (a phone then shows the page, not the list). */
export function ListPane({ workspace, hash, onPick }: { workspace: WorkspaceId; hash: string; onPick: () => void }) {
  const w = WORKSPACES.find((x) => x.id === workspace)!;
  const groups = sidebarGroupsFor(w);
  const here = currentHref(hash, groups.flatMap((g) => g.links.map(([href]) => href)));
  return (
    <aside className="wb-list" aria-label={w.name} onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <h2>{w.name}</h2>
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
