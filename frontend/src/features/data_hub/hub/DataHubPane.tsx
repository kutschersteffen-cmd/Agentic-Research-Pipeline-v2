import "./pane.css";
import { PaneRow } from "../../../components/workbench/PaneRows";
import { currentHref, DATA_HUB_GROUPS } from "../../../lib/sidebar";
import { useWorkspaceStates } from "../../../lib/useInbox";
import type { Overview } from "./api";
import { dayText } from "../release/format";
import { useChecks } from "../checks/useChecks";
import { useOverview } from "./useOverview";

/** What waits on a page of the Data Hub, for the number behind its name. */
function waitsOn(href: string, { points, waiting, steps }: Overview, errors: number): number {
  if (href === "#/dataHub") return points.length + (errors > 0 ? 1 : 0);
  if (href === "#/checks") return errors;
  if (href === "#/release") return waiting ? 1 : 0;
  return href === "#/securityMaster" ? parseInt(steps.match.text.replaceAll(",", ""), 10) || 0 : 0; // `3 to match`, `All matched`
}

/** The left pane of the Data Hub (spec data-hub, decision 37): its five pages, what waits on them, and the state in use. */
export function DataHubPane({ hash, onPick }: { hash: string; onPick: () => void }) {
  const overview = useOverview().query.data;
  const errors = useChecks().query.data?.errors ?? 0;
  const links = DATA_HUB_GROUPS.flatMap((g) => g.links);
  const stateOf = useWorkspaceStates();
  const here = currentHref(hash, links.map(([href]) => href));
  return (
    <aside className="wb-list" aria-label="Data Hub" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="wb-list-body">
        <h2 className="wb-name">Data Hub</h2>
        <ul>
          {links.map(([href, label]) => {
            const waits = overview ? waitsOn(href, overview, errors) : errors && href === "#/checks" ? errors : 0;
            return <PaneRow key={href} name={label} to={href} state={stateOf("dataHub", href)} count={waits || null} current={here === href && (href === hash ? "page" : "true")} />;
          })}
        </ul>
        {overview?.in_use && <p className="dh-in-use">In use now: <span>State of {dayText(overview.in_use.as_of)}</span></p>}
      </div>
    </aside>
  );
}
