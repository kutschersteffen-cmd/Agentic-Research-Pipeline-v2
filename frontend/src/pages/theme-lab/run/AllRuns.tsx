import { Failure, Loading, Pill, Section, count } from "../../theme-builder/parts";
import type { ThemeRef } from "../../theme-builder/address";
import { SEARCH_NAME } from "./names";
import { useRuns, type RunSummary } from "../../theme-builder/themeApi";

const STATE: Record<RunSummary["state"], { text: string; tone?: "good" | "warn" | "bad" | "run" }> = {
  running: { text: "Running", tone: "run" }, stopping: { text: "Stopping", tone: "run" }, stopped: { text: "Stopped", tone: "warn" },
  failed: { text: "Failed", tone: "bad" }, finished: { text: "Finished", tone: "good" },
};

/** Every run of this list, the newest first. */
export function AllRuns({ theme, live }: { theme: ThemeRef; live: boolean }) {
  const runs = useRuns(theme, live);
  return (
    <Section title="All runs of this list">
      <Failure of={runs.error} />
      {runs.isPending ? <Loading /> : (
        <table className="tb-table phone-rows" aria-label="All runs of this list">
          <thead><tr><th>Run</th><th>Schema</th><th>Status</th><th>Started</th><th>Cost</th></tr></thead>
          <tbody>
            {(runs.data ?? []).map((r) => (
              <tr key={r.run_id}>
                <td>{r.search ? SEARCH_NAME[r.search] : "Run"}, {count(r.companies, "company", "companies")}</td>
                <td data-label="Schema">{r.schema_version == null ? "No schema" : `Version ${r.schema_version}`}</td>
                <td data-label="Status"><Pill tone={STATE[r.state].tone}>{STATE[r.state].text}</Pill></td>
                <td data-label="Started">{new Date(r.started_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}</td>
                <td data-label="Cost" className="mono">{r.cost_usd.toFixed(2)}{r.cost_limit_usd != null && ` of ${r.cost_limit_usd}`} USD</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Section>
  );
}
