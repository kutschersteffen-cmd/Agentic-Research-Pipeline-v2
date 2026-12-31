import { useState } from "react";
import { WaterfallWidget } from "../../../components/charts/widget/Waterfall";
import { StepTabs } from "../../../components/StepTabs";
import { contentOf, type FolderView, type Valued } from "./contents";
import { num, pct } from "./words";

/** The change in value of one company in percent of its value without the effect: expected, lowest, highest. */
function changeOf({ before, value_change_pct: expected, value_change_range: range }: Valued) {
  if (expected === null) return null;
  const share = (x: number) => (100 * x) / before.enterprise_value;
  return { expected, low: range ? share(range[0]) : expected, high: range ? share(range[1]) : expected };
}

export function CalculationStep({ folder }: { folder: FolderView }) {
  const { results } = contentOf(folder, "calculation")!;
  const [open, setOpen] = useState(0);
  const changes = results.map((r) => changeOf(r.answer));
  const ends = changes.flatMap((c) => (c ? [c.low, c.high] : []));
  const low = Math.min(0, ...ends), span = Math.max(0, ...ends) - low || 1;
  const at = (x: number) => `${2 + (96 * (x - low)) / span}%`;
  const { company, answer } = results[open];
  const money = (x: number | null, signed = false) => (x === null ? "–" : num(x, { signed }));
  const change = changes[open];
  return (
    <>
      <p className="tb-intro">Calculated by ARP&apos;s own program from the approved assumptions. Not compared with a share price.</p>
      <section className="tb-section">
        <h3>Change in company value</h3>
        <ul className="rs-ranges">
          {results.map((r, i) => {
            const c = changes[i];
            return (
              <li key={r.company}>
                <span>{r.company}</span>
                {c && <span className="rs-track" aria-hidden="true"><i style={{ left: at(c.low), width: `${(96 * (c.high - c.low)) / span}%` }} /><b style={{ left: at(c.expected) }} /><u style={{ left: at(0) }} /></span>}
                <span className="rs-amount">{c ? pct(c.expected) : `${money(r.answer.value_change, true)} ${r.answer.unit}`}{c && c.low !== c.high && <small>{pct(c.low)} to {pct(c.high)}</small>}</span>
              </li>
            );
          })}
        </ul>
        <p className="muted">The mark is the expected change, the band its range. The thin line is no change.</p>
      </section>
      {results.length > 1 && <StepTabs label="Companies" tabs={results.map((r, i) => ({ id: String(i), label: r.company }))} active={String(open)} onSelect={(id) => setOpen(Number(id))} />}
      <div className="rs-facts">
        <div data-box="card"><span>Value without the effect</span><strong>{money(answer.before.enterprise_value)}</strong><small>{answer.unit}</small></div>
        <div data-box="card"><span>Value with the effect</span><strong>{money(answer.after?.enterprise_value ?? null)}</strong><small>{answer.unit}</small></div>
        <div data-box="card"><span>Change</span><strong>{money(answer.value_change, true)}</strong><small>{answer.unit}{change && `, ${pct(change.expected)}`}</small></div>
      </div>
      <section className="tb-section">
        <h3>Cash flows, {answer.unit}</h3>
        <div className="tb-table-wrap"><CashFlows company={company} answer={answer} /></div>
      </section>
      {answer.after && <Waterfall company={company} answer={answer} after={answer.after.enterprise_value} />}
      <section className="tb-section">
        <h3>What each effect does alone</h3>
        <div className="tb-table-wrap">
          <table className="tb-table" aria-label={`Effects on the value of ${company}`}>
            <tbody>{answer.effects.map((e, i) => <tr key={i}><td>{e.cause}</td><td>{e.basis === "evidence" ? "Measured" : "Assumed"}</td><td className="tb-number">{money(e.value_change, true)} {answer.unit}</td></tr>)}</tbody>
          </table>
        </div>
      </section>
      {answer.warnings.length > 0 && <section className="tb-section"><h3>What to keep in mind</h3><ul className="rs-list">{answer.warnings.map((w) => <li key={w}>{w.charAt(0).toUpperCase() + w.slice(1)}</li>)}</ul></section>}
    </>
  );
}

/** From the value without the effect to the value with it; "Together" is what only all effects explain. */
function Waterfall({ company, answer, after }: { company: string; answer: Valued; after: number }) {
  const joint = answer.joint_change !== null && num(answer.joint_change) !== "0" ? answer.joint_change : null;
  const steps: [string, number][] = answer.effects.map((e) => [e.cause, e.value_change]);
  if (joint !== null) steps.push(["Together", joint]);
  return (
    <section className="tb-section">
      <WaterfallWidget title="From the value without to the value with the effect" subtitle={`${company}, ${answer.unit}`} say={(v) => num(v)}
        note={joint === null ? undefined : "Each step is what the effect does alone. “Together” is what only all of them explain."}
        fall={{ start: ["Without the effect", answer.before.enterprise_value], steps, end: ["With the effect", after] }} />
    </section>
  );
}

const ROWS = [["revenue", "Revenue"], ["operating_income", "Operating income"], ["free_cash_flow", "Free cash flow"]] as const;

function CashFlows({ company, answer: { before, after } }: { company: string; answer: Valued }) {
  const { years } = before;
  return (
    <table className="tb-table" aria-label={`Cash flows of ${company}`}>
      <thead><tr><th>With the effect, below without</th>{years.map((y) => <th key={y.year} className="tb-w-number">Year {y.year}</th>)}</tr></thead>
      <tbody>
        {ROWS.map(([key, name]) => (
          <tr key={key}><td>{name}</td>{years.map((y, i) => <td key={y.year} className="tb-number">{num((after ?? before).years[i][key])}<small className="rs-under">{num(y[key])}</small></td>)}</tr>
        ))}
      </tbody>
    </table>
  );
}
