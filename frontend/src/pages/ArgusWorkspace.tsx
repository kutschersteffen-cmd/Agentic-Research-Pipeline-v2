import { useQuery } from "@tanstack/react-query";
import { runListQuery, reviewItemsQuery } from "../lib/sharedQueries";
import { ARGUS_RUN_TYPES } from "../lib/argusStart";
import { isActive } from "../lib/runTrace";
import { listedRuns } from "../components/workbench/RunsList";
import "../styles/argusWorkspace.css";

export function ArgusNav({ screen, run }: { screen: string; run?: string }) {
  const list = useQuery(runListQuery);
  const items = useQuery(reviewItemsQuery);
  const runs = listedRuns(list.data ?? []).filter(r => ARGUS_RUN_TYPES.includes(r.run_type));
  const open = items.data?.filter(i => ARGUS_RUN_TYPES.includes(i.run_type));
  const id = runs.find(r => r.run_id === run)?.run_id ?? runs[0]?.run_id;
  const suffix = id ? "/" + encodeURIComponent(id) : "";
  const links = [
    ["", "Overview", ""], ["new", "New extraction", "/new"],
    ["monitor", "Monitor", "/monitor" + suffix], ["review", "Review", "/review"],
    ["inspector", "Inspector", "/inspector" + suffix], ["desk", "Research Desk", "/desk"],
    ["runs", "Run history", "/runs"], ["settings", "Settings", "/settings"],
  ];
  return <nav className="argus-links" aria-label="Argus View">
    <strong>Argus View</strong>
    {links.map(([key, name, path]) => <a key={key} href={"#/argus" + path} aria-current={screen === key ? "page" : undefined}>{name}
      {key === "monitor" && list.isSuccess && <small>{runs.filter(isActive).length}</small>}
      {key === "review" && items.isSuccess && <small>{open?.length}</small>}
    </a>)}
    <strong>Data</strong>
    <a href="#/companies">Company ledger</a><a href="#/argus/ratings">Ratings</a><a href="#/definitions/extraction">Definitions</a>
  </nav>;
}
