import { useQuery } from "@tanstack/react-query";
import { groupsQuery, portfoliosQuery } from "../../pages/portfolios/portfolioQueries";
import { savedGroups } from "../../pages/portfolios/portfolioRows";

/** The list pane of Portfolios (spec research-workbench, slice 4): all portfolios, then the saved groups. `onPick` runs when a link is
 * followed (a phone then shows the page, not the list). */
export function PortfolioListPane({ hash, search, onPick }: { hash: string; search: string; onPick: () => void }) {
  const total = useQuery(portfoliosQuery).data?.length;
  const groups = savedGroups(useQuery(groupsQuery).data ?? []);
  const open = new URLSearchParams(search).get("group");
  const root = hash === "#/portfolios"; // else a portfolio's page: "All portfolios" is where it sits
  return (
    <aside className="wb-list" aria-label="Portfolios" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <h2>Portfolios</h2>
      <ul>
        <li><a href="#/portfolios" aria-current={!open ? (root ? "page" : "true") : undefined}>All portfolios{total === undefined ? "" : ` · ${total}`}</a></li>
        <li><a href="#/portfolio-monitoring/monitoring" aria-current={hash.startsWith("#/portfolio-monitoring") ? "page" : undefined}>Alerts &amp; Rules</a></li>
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
    </aside>
  );
}
