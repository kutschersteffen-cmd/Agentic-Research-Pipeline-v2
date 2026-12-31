import { useMemo, useState, type FormEvent, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { SideMark } from "./FigureTable";
import { CRITERIA, READY_MADE_SETS, activeRules, fromSet, ruleName, ruleSetsQuery, valuesFor, withRule, type RulesInUse } from "./exclusions";
import { activeShare, checkedBy, excludes, groupRows, isCompany, notChecked, totals, type Position, type Redistribute, type Rule } from "./figures";
import { formatCount, formatIntensity, formatRelative, formatScore, formatShare, formatSmallShare, formatVolume } from "./format";
import type { Simulation } from "./viewWidgets";
import { SIDE_COLORS, type Side } from "./widgets";
import { Icon } from "../../../components/Icon";

/** What the first portfolio would look like without the companies that the rules take out. `children` are its widgets. */
export function ExclusionsView({ sides, simulation, inUse, onChange, onSave, children }: {
  sides: Side[];
  simulation: Simulation;
  inUse: RulesInUse;
  onChange: (inUse: RulesInUse) => void;
  onSave: () => void;
  children: ReactNode;
}) {
  return (
    <div className="pf-simulation">
      <Rules positions={sides[0].positions} inUse={inUse} onChange={onChange} onSave={onSave} />
      <div>
        <Effect sides={sides} simulation={simulation} />
        {children}
      </div>
    </div>
  );
}

const volumeOf = (positions: Position[]) => positions.reduce((total, p) => total + p.market_value_eur, 0);
const companies = (some: Position[]) => {
  const count = some.filter(isCompany).length; // cash is not a holding
  return `${formatCount(count)} ${count === 1 ? "company" : "companies"}`;
};
const howMuch = (some: Position[], all: Position[]) => `${companies(some)}, ${formatSmallShare(volumeOf(some) / volumeOf(all))}`;

function Rules({ positions, inUse, onChange, onSave }: { positions: Position[]; inUse: RulesInUse; onChange: (inUse: RulesInUse) => void; onSave: () => void }) {
  const saved = useQuery(ruleSetsQuery).data ?? [];
  const sets = [...READY_MADE_SETS, ...saved];
  const known = sets.some((set) => set.name === inUse.set);
  const change = (rules: RulesInUse["rules"]) => onChange({ ...inUse, set: "", rules });
  return (
    <section className="pf-rules" aria-labelledby="pf-rules">
      <h2 id="pf-rules">Exclusion rules</h2>
      <label className="pf-field">Rule set
        <select value={known ? inUse.set : ""} onChange={(e) => onChange(fromSet(sets.find((set) => set.name === e.target.value)!))}>
          {!known && <option value="">Own rules</option>}
          {sets.map(({ name }) => <option key={name}>{name}</option>)}
        </select>
      </label>
      {inUse.rules.length === 0 ? <p className="muted">No rules yet.</p> : (
        <ul>
          {inUse.rules.map((rule) => {
            const name = ruleName(rule, positions);
            return (
              <li key={`${rule.criterion} ${rule.value}`}>
                <label className="pf-check">
                  <input type="checkbox" checked={rule.on} onChange={(e) => change(inUse.rules.map((r) => (r === rule ? { ...r, on: e.target.checked } : r)))} />
                  <span>{name}<small>{howMuch(positions.filter((p) => excludes(rule, p)), positions)}</small><CheckedCompanies rule={rule} positions={positions} /></span>
                </label>
                <button type="button" aria-label={`Remove ${name}`} title="Remove" onClick={() => change(inUse.rules.filter((r) => r !== rule))}>×</button>
              </li>
            );
          })}
        </ul>
      )}
      <AddRule positions={positions} onAdd={(rule) => onChange(withRule(inUse, rule))} />
      <label className="pf-field">Freed weight goes
        <select value={inUse.redistribute} onChange={(e) => onChange({ ...inUse, set: "", redistribute: e.target.value as Redistribute })}>
          <option value="all">to all remaining holdings, pro rata</option>
          <option value="sector">to the same sector first</option>
        </select>
      </label>
      <p className="muted">A company drops out as soon as one rule applies.</p>
      <button type="button" disabled={activeRules(inUse).length === 0} onClick={onSave}><Icon name="Save" />Save rule set</button>
    </section>
  );
}

/** "0 of 1 checked companies": the rule only knows the companies that have the fact it reads. */
function CheckedCompanies({ rule, positions }: { rule: Rule; positions: Position[] }) {
  const checked = checkedBy(rule, positions);
  return checked?.gap ? <small>{`${formatCount(checked.hit)} of ${formatCount(checked.known)} checked companies`}</small> : null;
}

function AddRule({ positions, onAdd }: { positions: Position[]; onAdd: (rule: Rule) => void }) {
  const [criterion, setCriterion] = useState<Rule["criterion"]>("sector");
  const [chosen, setChosen] = useState("");
  const { list, flag, usual } = CRITERIA[criterion];
  const values = useMemo(() => valuesFor(criterion, positions), [criterion, positions]);
  const value = list && !values.some((v) => v.value === chosen) ? values[0]?.value ?? "" : chosen;
  const pick = (next: Rule["criterion"]) => {
    setCriterion(next);
    setChosen(`${CRITERIA[next].usual ?? ""}`);
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onAdd({ criterion, value: flag ? true : usual === undefined ? value : Number(value) });
  };
  return (
    <form onSubmit={submit}>
      <label className="pf-field">Exclude by
        <select value={criterion} onChange={(e) => pick(e.target.value as Rule["criterion"])}>
          {Object.entries(CRITERIA).map(([id, { label }]) => <option key={id} value={id}>{label}</option>)}
        </select>
      </label>
      {list && (
        <label className="pf-field">Value
          <select value={value} onChange={(e) => setChosen(e.target.value)}>{values.map((v) => <option key={v.value} value={v.value}>{v.label}</option>)}</select>
        </label>
      )}
      {usual !== undefined && (
        <label className="pf-field">Value
          <input type="number" step="any" min={0} required value={value} onChange={(e) => setChosen(e.target.value)} />
        </label>
      )}
      <button type="submit" className="btn-primary" disabled={!flag && value === ""}><Icon name="Add" />Add rule</button>
    </form>
  );
}

const largest = (positions: Position[]) => {
  const whole = volumeOf(positions);
  return positions.length ? positions.reduce((most, p) => Math.max(most, p.market_value_eur / whole), 0) : null;
};
const oilAndGas = (positions: Position[]) => groupRows(positions, "esg_criterion").find((row) => row.key.startsWith("Oil and gas"))!.figures.weight;

type Metric = { label: string; format: (value: number | null) => string; value: number | null };
function metrics(positions: Position[]): Metric[] {
  const t = totals(positions);
  return [
    { label: "Holdings", format: formatCount, value: t.holdings },
    { label: "ESG score", format: formatScore, value: t.esg },
    { label: "WACI (tCO2e/EUR m)", format: formatIntensity, value: t.waci },
    { label: "Financed emissions (tCO2e)", format: formatCount, value: t.financed_emissions_tco2e },
    { label: "tCO2e per EUR m invested", format: formatIntensity, value: t.financed_per_eur_m },
    { label: "Oil and gas exposure", format: formatShare, value: oilAndGas(positions) },
    { label: "Largest position", format: formatShare, value: largest(positions) },
  ];
}

function Effect({ sides, simulation: { rules, out, after } }: { sides: Side[]; simulation: Simulation }) {
  const [{ name, positions }, other] = sides;
  const [now, then, beside] = [positions, after, other?.positions ?? []].map(metrics);
  const volume = volumeOf(positions);
  const unchecked = notChecked(positions, rules).length;
  return (
    <section aria-labelledby="pf-effect">
      <h2 id="pf-effect">{unchecked > 0 ? `${companies(out)} out, ${formatCount(unchecked)} not checked` : `${companies(out)} out, ${formatSmallShare(volumeOf(out) / volume)} of the portfolio`}</h2>
      {unchecked > 0 && <p className="muted">A company without data stays in the portfolio.</p>}
      <div className="table-wrap">
        <table className="data-table pf-table pf-figures">
          <thead>
            <tr>
              <th>Metric</th><th className="r">Before</th><th className="r">After</th><th className="r">Change</th>
              {other && <th className="r"><span className="pf-name" title={other.name}><SideMark color={SIDE_COLORS[1]} />{other.name}</span></th>}
            </tr>
          </thead>
          <tbody>
            {now.map(({ label, format, value }, i) => (
              <tr key={label}>
                <td>{label}</td>
                <td className="r">{format(value)}</td>
                <td className="r"><strong>{format(then[i].value)}</strong></td>
                <td className="r">{formatRelative(then[i].value, value)}</td>
                {other && <td className="r">{format(beside[i].value)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted">
        {after.length === 0
          ? "Nothing is left. Turn off a rule to see the effect."
          : `Distance from the original portfolio (active share): ${formatSmallShare(activeShare(positions, after))}. Volume stays at ${formatVolume(volume)}.`}
        {other && ` The rules apply to ${name} only, ${other.name} stays as it is.`}
      </p>
    </section>
  );
}
