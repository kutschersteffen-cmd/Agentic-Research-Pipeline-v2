import { useQuery } from "@tanstack/react-query";
import { screenMeta, WORKSPACE_DONE_WHEN } from "../../lib/workbenchGuidance";
import { groupsQuery, portfoliosQuery } from "../../pages/portfolios/portfolioQueries";
import { savedGroups } from "../../pages/portfolios/portfolioRows";

/** The list pane of Portfolios (spec research-workbench, slice 4): all portfolios, then the saved groups. `onPick` runs when a link is
 * followed (a phone then shows the page, not the list). */
export function PortfolioListPane({ hash, search, onPick }: { hash: string; search: string; onPick: () => void }) {
  const total = useQuery(portfoliosQuery).data?.length;
  const groups = savedGroups(useQuery(groupsQuery).data ?? []);
  const open = new URLSearchParams(search).get("group");
  const root = hash === "#/portfolios"; // else a portfolio's page: "All portfolios" is where it sits
  const alertsActive = hash.startsWith("#/portfolio-monitoring");
  const allCurrent = !open && !alertsActive;
  const allMeta = screenMeta("#/portfolios");
  const alertsMeta = screenMeta("#/portfolio-monitoring/monitoring");
  return (
    <aside className="wb-list" aria-label="Portfolios" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="wb-list-body">
        <h2>Portfolios</h2>
        <ul>
          <li>
            <div className="wb-proc-step" data-active={allCurrent ? "true" : undefined}>
              <span className="wb-proc-dot" data-state={allCurrent ? "active" : "idle"} aria-hidden="true" />
              <div className="wb-proc-main">
                <a className="wb-proc-link" href="#/portfolios" aria-current={allCurrent ? (root ? "page" : "true") : undefined}>All portfolios{total === undefined ? "" : ` · ${total}`}</a>
                {allMeta && <span className="wb-proc-meta">{allMeta}</span>}
              </div>
            </div>
          </li>
          <li>
            <div className="wb-proc-step" data-active={alertsActive ? "true" : undefined}>
              <span className="wb-proc-dot" data-state={alertsActive ? "active" : "idle"} aria-hidden="true" />
              <div className="wb-proc-main">
                <a className="wb-proc-link" href="#/portfolio-monitoring/monitoring" aria-current={alertsActive ? "page" : undefined}>Alerts &amp; Rules</a>
                {alertsMeta && <span className="wb-proc-meta">{alertsMeta}</span>}
              </div>
            </div>
          </li>
        </ul>
        {groups.length > 0 && (
          <>
            <h3>Saved groups</h3>
            <ul>
              {groups.map((g) => (
                <li key={g.group_id}>
                  <a href={`#/portfolios?group=${encodeURIComponent(g.group_id!)}`} aria-current={root && open === g.group_id ? "page" : undefined}>{g.name}</a>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
      <div className="wb-done-when">
        <strong>Done when</strong>
        {WORKSPACE_DONE_WHEN.portfolios}
      </div>
    </aside>
  );
}
