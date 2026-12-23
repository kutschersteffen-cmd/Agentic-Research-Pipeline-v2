import { useListSearch } from "../../../lib/useListSearch";
import type { S } from "../../../types";
import { formatCount } from "../portfolios/format";
import { dayText } from "./format";
import { Section } from "./parts";

/** What a state brings: its files and the datasets handed over from Argus. */
export function LoadedData({ loads }: { loads: S["HubLoad"][] }) {
  const { shown, search } = useListSearch(loads, (load) => `${load.name} ${load.file_name ?? ""}`, "Search loaded data");
  if (loads.length === 0) return null;
  return (
    <Section title="Loaded data">
      {search}
      <div className="table-wrap">
        <table className="data-table pf-table pf-figures">
          <thead><tr><th>Data</th><th>As of</th><th>From</th><th className="r">Rows</th><th>Loaded by</th></tr></thead>
          <tbody>
            {shown.map((load) => (
              <tr key={load.load_id}>
                <td><a href={`#/feeds/loads/${encodeURIComponent(load.load_id)}`}>{load.name}</a></td>
                <td>{load.as_of ? dayText(load.as_of) : "–"}</td>
                <td>{load.file_name ?? (load.feed === "dataset" ? `Argus, ${load.detail.toLowerCase()}` : "–")}</td>
                <td className="r">{formatCount(load.rows)}</td>
                <td>{load.loaded_by ?? "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
}
