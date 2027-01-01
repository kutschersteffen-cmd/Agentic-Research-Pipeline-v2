import { useQueries, useQuery } from "@tanstack/react-query";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { FACTS } from "./facts";
import type { Position } from "./figures";
import { formatSmallShare, formatTonnes, formatVolume } from "./format";
import { portfoliosQuery, positionsQuery } from "./queries";
import { joinedRows, type Side } from "./widgets";
import { Icon } from "../../../components/Icon";
import { GAP } from "../../../lib/gap";

/** A held company: its weight, its facts and the portfolios that hold it. */
export function CompanyPanel({ companyKey, sides, onExclude, onClose }: {
  companyKey: string;
  sides: Side[];
  onExclude: () => void;
  onClose: () => void;
}) {
  const row = joinedRows(sides, "company").find((r) => r.key === companyKey);
  if (!row) return null;
  const position = row.positions[0];
  const { market_value, financed_emissions } = row.sides[0];
  return (
    <SidePanel title={row.label} tab="Company" onClose={onClose}>
      <div className="wg-edit">
        <p className="muted">{`${position.sector}${GAP}${position.country}`}</p>
        <dl className="pf-facts">
          {sides.map((side, i) => <Fact key={i} label={`Weight in ${side.name}`} value={formatSmallShare(row.sides[i].weight)} />)}
          <Fact label="Market value" value={formatVolume(market_value)} />
          <Fact label="Financed emissions" value={formatTonnes(financed_emissions)} />
          {FACTS.map((fact) => <Fact key={fact.id} label={fact.label} value={fact.text(position)} />)}
        </dl>
        <HeldIn position={position} />
        {/* the rules apply to the first portfolio only */}
        {row.held[0] ? <button type="button" className="wg-button" onClick={onExclude}><Icon name="Exclude" />Exclude in simulation</button> : null}
        {position.company_id && <a className="button-link wg-button" href={`#/companies/${position.company_id}`}>Open company page</a>}
        {position.simulated && <p className="wg-note">ESG and climate values are simulated.</p>}
      </div>
    </SidePanel>
  );
}

const Fact = ({ label, value }: { label: string; value: string }) => <div><dt>{label}</dt><dd>{value}</dd></div>;

const FIVE_MINUTES = 5 * 60_000;

function HeldIn({ position }: { position: Position }) {
  const portfolios = useQuery(portfoliosQuery).data ?? [];
  const reads = useQueries({ queries: portfolios.map((p) => ({ ...positionsQuery(p.portfolio_id), staleTime: FIVE_MINUTES })) });
  const holders = reads.flatMap(({ data }) => {
    const own = data?.positions.find((p) => p.key === position.key);
    if (!data || !own) return [];
    return { id: data.portfolio_id, name: data.name, weight: own.market_value_eur / data.positions.reduce((total, p) => total + p.market_value_eur, 0) };
  });
  return (
    <section aria-label="Held in">
      <h3>Held in</h3>
      <dl className="pf-facts">{holders.map((h) => <Fact key={h.id} label={h.name} value={formatSmallShare(h.weight)} />)}</dl>
      {reads.some((r) => r.isPending) && <p className="muted loading" role="status">Looking through the portfolios…</p>}
      {reads.some((r) => r.isError) && <p className="error-text" role="alert">Not every portfolio could be read.</p>}
    </section>
  );
}
