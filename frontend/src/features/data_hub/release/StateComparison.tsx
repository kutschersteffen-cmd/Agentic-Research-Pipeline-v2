import type { CSSProperties } from "react";
import { useQuery } from "@tanstack/react-query";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { useListSearch } from "../../../lib/useListSearch";
import type { S } from "../../../types";
import { formatCount, formatVolume } from "../portfolios/format";
import { compareQuery, type HubState } from "./api";
import { change, dayText, difference } from "./format";
import { NotRead, Section } from "./parts";

type Comparison = S["StateComparison"];

/** A state against the one before it: figures, checks, value per portfolio, what was accepted and what is still undecided.
 * `preview`: the state is not in use yet, so a portfolio can be opened as it will look. */
export function StateComparison({ state, preview = false }: { state: HubState; preview?: boolean }) {
  const query = useQuery(compareQuery(state.state_id));
  if (!query.data) return <NotRead read={query} failed="The comparison could not be loaded. Nothing has changed." />;
  const { positions, companies, esg_companies, accepted, undecided, checks } = query.data;
  return (
    <>
      <KeyFigures
        figures={[
          { label: "Data as of", value: dayText(state.as_of), note: dateBefore(query.data) },
          { label: "Positions", value: formatCount(positions.now), note: difference(positions) },
          { label: "Companies held", value: formatCount(companies.now), note: difference(companies) },
          { label: "With ESG data", value: formatCount(esg_companies.now), note: difference(esg_companies) },
          { label: "Accepted points", value: formatCount(accepted.length) },
        ]}
      />
      {/* What a failed check found stands in the lists of points, so it is not repeated here. */}
      {checks.length > 0 && (
        <Section title="Checks">
          <div className="table-wrap">
            <table className="data-table pf-table dr-wrap">
              <tbody>{checks.map((check) => <tr key={check.text}><td>{check.text}</td><td className="r">{check.ok ? "Yes" : "No"}</td></tr>)}</tbody>
            </table>
          </div>
        </Section>
      )}
      <Portfolios stateId={state.state_id} comparison={query.data} preview={preview} />
      {accepted.length > 0 && (
        <Section title="Accepted with a reason">
          <div className="table-wrap">
            <table className="data-table pf-table dr-wrap">
              <thead><tr><th>Point</th><th>Reason</th><th>By</th></tr></thead>
              <tbody>{accepted.map((point) => <tr key={point.point_id}><td>{point.title}</td><td>{point.reason}</td><td>{point.by}</td></tr>)}</tbody>
            </table>
          </div>
        </Section>
      )}
      {undecided.length > 0 && (
        <Section title="Still undecided">
          <ul className="dr-list">{undecided.map((point) => <li key={point.point_id}><span>{point.title}{point.detail && <small>{point.detail}</small>}</span></li>)}</ul>
        </Section>
      )}
    </>
  );
}

/** The newest date the portfolios had before; nothing when there were none. */
export function newestBefore({ portfolios }: Pick<Comparison, "portfolios">): string | null {
  return portfolios.reduce<string | null>((newest, { as_of_before: day }) => (day && (!newest || day > newest) ? day : newest), null);
}
function dateBefore(comparison: Comparison): string | undefined {
  const day = newestBefore(comparison);
  return day ? `was ${dayText(day)}` : undefined;
}

function Portfolios({ stateId, comparison, preview }: { stateId: string; comparison: Comparison; preview: boolean }) {
  const { portfolios, position_counts: counts } = comparison;
  const { shown, search } = useListSearch(portfolios, (p) => p.name, "Search portfolios");
  const largest = Math.max(...portfolios.map((p) => Math.abs(p.change_pct ?? 0)), 0.1);
  const changed = counts.new + counts.sold + counts.changed;
  const at = `?state=${encodeURIComponent(stateId)}`;
  if (portfolios.length === 0) return null;
  return (
    <Section
      title="Value per portfolio"
      aside={changed > 0 && <a href={`#/release/positions${at}`}>{`Positions: ${formatCount(counts.new)} new, ${formatCount(counts.sold)} sold, ${formatCount(counts.changed)} changed`}</a>}
    >
      {search}
      <div className="table-wrap">
        <table className="data-table pf-table pf-figures">
          <thead><tr><th>Portfolio</th><th>Data as of</th><th className="r">Before</th><th className="r">Now</th><th className="r">Change</th><th aria-hidden="true" className="dr-bar-cell" /></tr></thead>
          <tbody>
            {shown.map((p) => (
              <tr key={p.id}>
                <td>{preview ? <a href={`#/release/preview/${encodeURIComponent(p.id)}${at}`} title={`Preview of ${p.name}`}>{p.name}</a> : p.name}</td>
                <td>{dayText(p.as_of)}</td>
                <td className="r">{formatVolume(p.value_before)}</td>
                <td className="r">{formatVolume(p.value)}</td>
                <td className="r">{change(p.change_pct)}</td>
                <td aria-hidden="true" className="dr-bar-cell">
                  {!!p.change_pct && <i className="dr-bar" data-down={p.change_pct < 0 || undefined} style={{ "--share": Math.abs(p.change_pct) / largest } as CSSProperties} />}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
}
