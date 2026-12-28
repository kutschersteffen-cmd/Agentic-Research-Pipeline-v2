import "./pane.css";
import { PaneIcon } from "../../../components/Icon";
import { currentHref, DATA_HUB_GROUPS } from "../../../lib/sidebar";
import { stateProps } from "../../../lib/runningNow";
import { useWorkspaceStates } from "../../../lib/useInbox";
import type { Overview } from "./api";
import { dayText } from "../release/format";
import { useOverview } from "./useOverview";

/** What waits on a page of the Data Hub, for the number behind its name. */
function waitsOn(href: string, { points, waiting, steps }: Overview): number {
  if (href === "#/dataHub") return points.length;
  if (href === "#/release") return waiting ? 1 : 0;
  return href === "#/securityMaster" ? parseInt(steps.match.text.replaceAll(",", ""), 10) || 0 : 0; // `3 to match`, `All matched`
}

/** The left pane of the Data Hub (spec data-hub, decision 37): its five pages, what waits on them, and the state in use. */
export function DataHubPane({ hash, onPick }: { hash: string; onPick: () => void }) {
  const overview = useOverview().query.data;
  const links = DATA_HUB_GROUPS.flatMap((g) => g.links);
  const stateOf = useWorkspaceStates();
  const here = currentHref(hash, links.map(([href]) => href));
  return (
    <aside className="wb-list" aria-label="Data Hub" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="wb-list-body">
        <h2 className="wb-name">Data Hub</h2>
        <ul>
          {links.map(([href, label]) => {
            const waits = overview ? waitsOn(href, overview) : 0;
            return <li key={href}><a href={href} {...stateProps(stateOf("dataHub", href))} {...(waits > 0 && { title: undefined })} aria-current={here === href ? (href === hash ? "page" : "true") : undefined}><PaneIcon page={label} />{label}{waits > 0 && <> <span className="dh-count">{waits}</span></>}</a></li>;
          })}
        </ul>
        {overview?.in_use && <p className="dh-in-use">In use now: <span>State of {dayText(overview.in_use.as_of)}</span></p>}
      </div>
    </aside>
  );
}
