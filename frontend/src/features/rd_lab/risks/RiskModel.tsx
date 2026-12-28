import { useState } from "react";
import { LoadError } from "../../../components/LoadError";
import { ListWindow, Loading } from "../../../pages/theme-builder/parts";
import { useEffectOf, type Effect, type Shock } from "./api";
import { median, number, type Risks } from "./model";
import { Seg, companyHref, tip } from "./parts";
import { ReportedTariffs, TARIFFS } from "./ReportedTariffs";
import type { RiskProps } from "./RiskPage";

type On = "operating_income_share" | "value_share";
type Line = Effect["effects"][number];
const FIELDS: [keyof Shock, string, string][] = [["volume", "Sales volume", "%"], ["price", "Prices", "%"], ["costs", "Costs", "%"], ["capex", "Capital spending", "%"], ["interest", "Interest on debt", "points"], ["wacc", "Cost of capital", "points"]];
const RESTS_ON = [["Figures of the last fiscal year", "SEC"], ["Costs that move with volume", "70%, assumed"], ["Tax on the change", "25%, assumed"], ["Cost of capital and growth", "8.5% and 2%, assumed"], ["Free cash flow", "stays at the level of that year, assumed"]];

/** A share as text; more than everything is not a useful number. */
const change = (share: number | null) => (share === null ? "–" : share < -1 ? "over −100%" : `${number(share * 100, 1)}%`);
const NONE: Shock = { volume: 0, price: 0, costs: 0, capex: 0, interest: 0, wacc: 0 };

/** What the risk does to the figures. For tariffs also what the companies state themselves. */
export function RiskModel(props: RiskProps) {
  const [show, setShow] = useState<"same" | "reported">("same");
  if (props.risks.categories[props.at].key !== TARIFFS) return <SameChange {...props} />;
  return (
    <>
      <div className="cr-controls"><Seg label="Show" options={[["same", "Same change for all"], ["reported", "What companies report"]]} value={show} onChange={setShow} /></div>
      {show === "same" ? <SameChange {...props} /> : <ReportedTariffs risks={props.risks} />}
    </>
  );
}

/** The same change for every company that names the risk. */
function SameChange({ risks, at }: RiskProps) {
  const { key, line } = risks.categories[at];
  const [shock, setShock] = useState<Shock | null>(null);
  const { data, isError, error } = useEffectOf(key, shock);
  if (!data) return isError ? <LoadError what="The calculation" error={error} /> : <Loading />;
  const now: Shock = shock ?? { ...NONE, ...data.shock };
  return (
    <>
      <p>Every company gets the same change. That shows whose business is sensitive to it. It does not say how likely it is.</p>
      <div className="cr-shock">{FIELDS.map(([field, name, unit]) => <ShockField key={field} name={`${name}, ${unit}`} value={now[field]} onChange={(value) => setShock({ ...now, [field]: value })} />)}</div>
      {line === "none" && <p className="muted">This risk moves no cash by itself. Enter a change if you want to test one.</p>}
      {isError && <LoadError what="The calculation" error={error} />}
      <Results risks={risks} data={data} />
      <section className="tb-section">
        <h2>What it rests on</h2>
        <dl className="cr-facts">{RESTS_ON.map(([what, value]) => <div key={what}><dt>{what}</dt><dd>{value}</dd></div>)}</dl>
      </section>
    </>
  );
}

/** Keeps what is typed; only a whole number between −50 and 50 goes into the calculation. */
function ShockField({ name, value, onChange }: { name: string; value: number; onChange: (value: number) => void }) {
  const [text, setText] = useState(String(value));
  const type = (to: string) => { setText(to); const n = Number(to); if (to.trim() && Math.abs(n) <= 50) onChange(n); };
  return <label className="tb-field"><span>{name}</span><input type="number" step="any" min={-50} max={50} value={text} onChange={(e) => type(e.target.value)} /></label>;
}

function Results({ risks, data }: { risks: Risks; data: Effect }) {
  const [on, setOn] = useState<On>("operating_income_share");
  const sectorOf = (e: Line) => risks.companies[e.company].sector;
  const sectors = risks.sectors.map((sector) => ({ sector, rows: data.effects.filter((e) => sectorOf(e) === sector) })).filter((s) => s.rows.length >= 3);
  const income = data.effects.some((e) => Math.abs(e.operating_income) > 1e-9);
  const worst = (e: Line) => (income ? e.operating_income_share : e.value_share) ?? Infinity;
  const left = [data.other_model && `${data.other_model} financial and real estate companies need another model`, data.without_figures && `${data.without_figures} do not report the figures`].filter(Boolean).join(", ");
  return (
    <>
      <section className="tb-section">
        <div className="tb-section-head"><h2>Effect on each company, by sector</h2></div>
        <Seg label="Effect on" options={[["operating_income_share", "Operating income"], ["value_share", "Company value"]]} value={on} onChange={setOn} />
        <Strips risks={risks} sectors={sectors} on={on} />
      </section>
      <section className="tb-section">
        <h2>By sector, the company in the middle</h2>
        <div className="tb-table-wrap">
          <table className="tb-table" aria-label="Effect by sector">
            <thead><tr><th>Sector</th><th className="tb-number">Companies</th><th className="tb-number">Operating income</th><th className="tb-number">Company value</th></tr></thead>
            <tbody>{sectors.map(({ sector, rows }) => <tr key={sector}><td>{sector}</td><td className="tb-number">{rows.length}</td><td className="tb-number">{change(middle(rows, "operating_income_share"))}</td><td className="tb-number">{change(middle(rows, "value_share"))}</td></tr>)}</tbody>
          </table>
        </div>
      </section>
      <section className="tb-section">
        <h2>By company</h2>
        <ListWindow rows={[...data.effects].sort((a, b) => worst(a) - worst(b))} name={(e) => risks.companies[e.company].name} find="Find a company">{(shown) => (
          <table className="tb-table" aria-label="Effect by company">
            <thead><tr><th>Company</th><th className="tb-number rs-wide">Revenue</th><th className="tb-number">Operating income</th><th className="tb-number rs-wide">Free cash flow</th><th className="tb-number">Company value</th></tr></thead>
            <tbody>{shown.map((e) => { const c = risks.companies[e.company]; return (
              <tr key={e.company}>
                <td><a href={companyHref(c.company_id)}>{c.name}</a><small className="rs-under">{c.sector}</small></td>
                <td className="tb-number rs-wide">{number(e.revenue)}</td><td className="tb-number">{number(e.operating_income)}<small className="rs-under">{change(e.operating_income_share)}</small></td>
                <td className="tb-number rs-wide">{e.free_cash_flow === null ? "–" : number(e.free_cash_flow)}</td><td className="tb-number">{change(e.value_share)}</td>
              </tr>
            ); })}</tbody>
          </table>
        )}</ListWindow>
        <p className="muted">USD m a year. {data.effects.length} companies are calculated{left && `; ${left}`}.</p>
      </section>
    </>
  );
}

const middle = (rows: Line[], on: On) => median(rows.flatMap((e) => (e[on] === null ? [] : [e[on]])));

const ENDS = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1];

/** One line per sector, every company a dot, the company in the middle a bar. */
function Strips({ risks, sectors, on }: { risks: Risks; sectors: { sector: string; rows: Line[] }[]; on: On }) {
  const strips = sectors.map(({ sector, rows }) => ({ sector, dots: rows.flatMap((e) => (e[on] === null ? [] : [{ company: risks.companies[e.company], share: e[on] }])) })).filter((s) => s.dots.length >= 3)
    .map((s) => ({ ...s, middle: median(s.dots.map((d) => d.share))! })).sort((a, b) => a.middle - b.middle);
  const shares = strips.flatMap((s) => s.dots.map((d) => d.share)), sizes = shares.map(Math.abs).sort((a, b) => a - b);
  if (!sizes.length || sizes.at(-1)! < 1e-9) return <p className="muted">Enter a change above to see an effect here.</p>;
  const end = ENDS.find((v) => v >= sizes[Math.floor(sizes.length * 0.9)]) ?? 1;
  const low = shares.some((s) => s < 0) ? -end : 0, high = shares.some((s) => s > 0) ? end : 0;
  const x = (share: number) => `${((Math.max(low, Math.min(high, share)) - low) / (high - low)) * 100}%`;
  return (
    <div className="cr-strips">
      <div className="cr-axis" aria-hidden="true"><span /><span>{[0, 0.25, 0.5, 0.75, 1].map((t) => <i key={t} style={{ left: `${t * 100}%` }}>{number((low + (high - low) * t) * 100, high - low < 0.1 && t % 1 ? 1 : 0)}%</i>)}</span><span /></div>
      {strips.map((s) => (
        <div key={s.sector} className="cr-strip">
          <span>{s.sector}<small className="rs-under">{s.dots.length} companies</small></span>
          <span className="cr-track"><b style={{ left: x(0) }} />{s.dots.map((d) => <a key={d.company.company_id} href={companyHref(d.company.company_id)} tabIndex={-1} aria-hidden="true" style={{ left: x(d.share) }} {...tip(change(d.share), d.company.name)} />)}<u style={{ left: x(s.middle) }} /></span>
          <span className="tb-number">{change(s.middle)}</span>
        </div>
      ))}
      <p className="muted">A dot is a company, the bar is the company in the middle. Dots beyond the axis stand at its end. The table below has every number.</p>
    </div>
  );
}
