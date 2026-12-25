import { EmptyCard } from "../../../components/EmptyCard";
import { useQuery } from "@tanstack/react-query";
import { dateText } from "../../../lib/runs";
import { useListSearch } from "../../../lib/useListSearch";
import { formatCount } from "../portfolios/format";
import { statesQuery, type HubState } from "./api";
import { NotRead } from "./parts";

const plural = (count: number, one: string, many: string) => `${formatCount(count)} ${count === 1 ? one : many}`;
const holds = ({ counts }: HubState) => `${plural(counts.portfolios, "portfolio", "portfolios")}, ${plural(counts.positions, "position", "positions")}`;

/** The tab `Earlier states`: every released state, the one in use first. */
export function EarlierStates() {
  const query = useQuery(statesQuery);
  const { shown, search } = useListSearch(query.data ?? [], (s) => `${s.name} ${s.released_by ?? ""}`, "Search states");
  if (!query.data) return <NotRead read={query} failed="The earlier states could not be loaded. The data in use has not changed." />;
  if (query.data.length === 0) return <EmptyCard title="No earlier state" text="The first release creates it." />;
  return (
    <>
      {search}
      <div className="table-wrap scroll-page">
        <table className="data-table pf-table pf-figures">
          <thead><tr><th>State</th><th>Released</th><th>By</th><th>What it holds</th><th>Status</th></tr></thead>
          <tbody>
            {shown.map((state) => (
              <tr key={state.state_id}>
                <td><a href={`#/release/states/${encodeURIComponent(state.state_id)}`}>{state.name}</a></td>
                <td>{state.released_at ? dateText(state.released_at) : "–"}</td>
                <td>{state.released_by ?? "–"}</td>
                <td>{holds(state)}</td>
                <td><span className="dr-state" data-status={state.status}>{state.status === "in_use" ? "In use" : "Earlier"}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
