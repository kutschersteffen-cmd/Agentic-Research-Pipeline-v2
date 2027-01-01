import { useEffect, useState } from "react";
import { EvidencePane } from "../../../components/EvidencePane";
import { StepTabs } from "../../../components/StepTabs";
import { useLeaveQuestion } from "../../../lib/useLeaveQuestion";
import { Failure, usePick } from "../../../pages/theme-builder/parts";
import { enterFigures, saveStep, useFolderAction } from "./api";
import { contentOf, type CompanyCase, type Effect, type GivenFigures } from "./contents";
import { edited, typedOf, type TypedCase, type TypedEffect } from "./assumptionDraft";
import { FindingDetail } from "./FindingsStep";
import { DetailPanel } from "./DetailPanel";
import { FiguresWindow } from "./FiguresWindow";
import type { StepProps } from "./FolderPage";
import { folderHref, lineName, num } from "./words";

const period = (e: Effect) => (e.end_year ? `years ${e.start_year} to ${e.end_year}` : e.start_year > 1 ? `from year ${e.start_year}` : "permanent");
const COSTS = ["material_cost", "energy_cost", "other_cost"];

/** Figures, growth, cost of capital and effects per company. A person changes the proposals here; what was typed is saved in one go. */
export function AssumptionsStep({ folder, canEdit, onUnsaved }: StepProps & { onUnsaved: (unsaved: boolean) => void }) {
  const { cases } = contentOf(folder, "assumptions")!;
  const [typed, setTyped] = useState(() => cases.map(typedOf));
  const [open, setOpen] = useState(0);
  const { picked, pick, close } = usePick<number>();
  const unsaved = JSON.stringify(typed) !== JSON.stringify(cases.map(typedOf));
  useEffect(() => { onUnsaved(unsaved); return () => onUnsaved(false); }, [unsaved, onUnsaved]);
  const [entering, setEntering] = useState(false);
  const enter = useFolderAction(folder.folder_id, (given: GivenFigures) => enterFigures(folder.folder_id, given), () => { setEntering(false); window.location.hash = folderHref(folder.folder_id); });
  const discard = () => setTyped(cases.map(typedOf));
  const { question: leaving } = useLeaveQuestion(unsaved, discard);
  const save = useFolderAction(folder.folder_id, (all: CompanyCase[]) => saveStep(folder, "assumptions", { cases: all }));
  const now = cases.map((c, i) => edited(c, typed[i]));
  const fault = now.find((c) => typeof c === "string") as string | undefined;
  const one = cases[open], text = typed[open], unit = one.valuation.figures.unit;
  const change = (part: Partial<TypedCase>) => setTyped((all) => all.map((t, i) => (i === open ? { ...t, ...part } : t)));
  const changeEffect = (at: number, part: Partial<TypedEffect>) => change({ effects: text.effects.map((e, i) => (i === at ? { ...e, ...part } : e)) });
  const input = (label: string, value: string, onChange: (value: string) => void, wide = false) => (canEdit
    ? <input className={wide ? "rs-input rs-input-wide" : "rs-input"} aria-label={label} inputMode={wide ? "text" : "decimal"} value={value} onChange={(e) => onChange(e.target.value)} />
    : value || "–");
  const effects = one.valuation.effects ?? [];
  const effect = picked === null ? undefined : effects[picked];
  const finding = effect?.basis === "evidence" ? contentOf(folder, "findings")?.findings.find((f) => f.id === effect.source) : undefined;
  return (
    <>
      {leaving}
      <p className="tb-intro">Figures come from the filing or from a person, never from the model. Growth, cost of capital and effects are proposals: change them here.</p>
      {(unsaved || save.isError) && (
        <div className="rs-save" role="status">
          <span className={fault ? "tb-failure" : undefined}>{fault ?? "You have unsaved changes."}</span>
          <div className="tb-actions">
            <button type="button" className="secondary" onClick={() => { discard(); save.reset(); }}>Discard</button>
            <button type="button" disabled={!!fault || !unsaved || save.isPending} aria-busy={save.isPending} onClick={() => save.mutate(now as CompanyCase[])}>Save changes</button>
          </div>
        </div>
      )}
      <Failure of={save.error} />
      {cases.length > 1 && <StepTabs label="Companies" tabs={cases.map((c, i) => ({ id: String(i), label: c.company }))} active={String(open)} onSelect={(id) => { close(); setOpen(Number(id)); }} />}
      <section className="tb-section">
        <h3>Effects{cases.length === 1 && ` on ${one.company}`}</h3>
        <div className="tb-table-wrap">
          <table className="tb-table" aria-label={`Effects on ${one.company}`}>
            <thead><tr><th className="rs-w-effect">Effect</th><th className="tb-w-number">Low</th><th className="tb-w-number">Expected</th><th className="tb-w-number">High</th><th className="tb-w-number rs-w-passed">Passed on per year, %</th><th className="tb-w-type">Basis</th></tr></thead>
            <tbody>
              {effects.map((e, i) => {
                const of = text.effects[i], says = e.unit === "pct" ? "%" : e.unit === "points" ? "points" : unit;
                return (
                  <tr key={i} aria-selected={i === picked}>
                    <td><button type="button" className="tb-link" onClick={() => pick(i)}>{e.cause}</button><small className="rs-under">{lineName(e.line)}, {period(e)}, in {says}</small></td>
                    <td className="tb-number">{input(`Low end of ${e.cause}`, of.low, (low) => changeEffect(i, { low }))}</td>
                    <td className="tb-number">{input(`Expected change of ${e.cause}`, of.change, (v) => changeEffect(i, { change: v }))}</td>
                    <td className="tb-number">{input(`High end of ${e.cause}`, of.high, (high) => changeEffect(i, { high }))}</td>
                    <td className="tb-number">{COSTS.includes(e.line) ? input(`Share of ${e.cause} passed on, one value per year`, of.passed, (passed) => changeEffect(i, { passed }), true) : "–"}</td>
                    <td className="tb-nowrap">{e.basis === "evidence" ? `Measured, ${e.source}` : "Assumed"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
      <div className="tb-halves rs-halves">
        <section className="tb-section">
          <h3>Growth and cost of capital</h3>
          <table className="tb-table" aria-label={`Growth and cost of capital of ${one.company}`}>
            <tbody>
              <tr><td>Growth of revenue, % per year<small className="rs-under">One value per year, the last one stays. {one.valuation.years} years.</small></td><td className="tb-number">{input("Growth of revenue, % per year", text.growth, (growth) => change({ growth }), true)}</td></tr>
              <tr><td>Growth after year {one.valuation.years}, %</td><td className="tb-number">{input("Growth after the forecast, %", text.terminal, (terminal) => change({ terminal }))}</td></tr>
              <tr>
                <td>Cost of capital, %{one.valuation.capital_cost && <small className="rs-under">Built from beta {one.valuation.capital_cost.beta}, risk-free rate {one.valuation.capital_cost.risk_free_rate_pct} % and risk premium {one.valuation.capital_cost.equity_risk_premium_pct} %</small>}</td>
                <td className="tb-number">{one.valuation.capital_cost ? "Calculated" : input("Cost of capital, %", text.wacc, (wacc) => change({ wacc }))}</td>
              </tr>
            </tbody>
          </table>
        </section>
        <section className="tb-section">
          <div className="tb-section-head"><h3>Figures, {unit}</h3>{canEdit && <button type="button" className="secondary" disabled={unsaved} onClick={() => setEntering(true)}>Enter new figures</button>}</div>
          <table className="tb-table" aria-label={`Figures of ${one.company}`}>
            <tbody>
              {FIGURES.map(([key, name]) => { const value = one.valuation.figures[key]; return value == null ? null : <tr key={key}><td>{name}</td><td className="tb-number">{num(value)}</td></tr>; })}
            </tbody>
          </table>
        </section>
      </div>
      {one.notes.length > 0 && <section className="tb-section"><h3>Where the figures come from and why these rates</h3><ul className="rs-list">{one.notes.map((n, i) => <li key={i}>{n}</li>)}</ul></section>}
      {one.filing && (
        <section className="tb-section">
          <h3>From the annual report</h3>
          {one.filing.quotes.length > 0 ? <EvidencePane key={one.company} sources={one.filing.quotes.map((quote) => ({ title: one.filing!.title, src: one.filing!.url, quote }))} /> : <><p>The agent read it and found nothing to rest an effect on.</p><p><a href={one.filing.url} target="_blank" rel="noreferrer">Open {one.filing.title}</a></p></>}
        </section>
      )}
      {entering && (
        <FiguresWindow company={one.company} given={{ company: one.company, figures: one.valuation.figures, source: "" }} busy={enter.isPending} error={enter.error} onSave={enter.mutate} onClose={() => setEntering(false)} />
      )}
      {effect && (
        <DetailPanel title={effect.cause} onClose={close}>
          {finding ? <FindingDetail finding={finding} folder={folder} /> : <p>No study in this folder measured this effect. It is an assumption.</p>}
        </DetailPanel>
      )}
    </>
  );
}

const FIGURES = [
  ["revenue", "Revenue"], ["material_cost", "Material cost"], ["energy_cost", "Energy cost"], ["other_cost", "Other operating cost"], ["depreciation", "Depreciation"],
  ["capex", "Capital expenditure"], ["working_capital", "Working capital"], ["tax_rate_pct", "Tax rate, %"], ["net_debt", "Net debt"],
] as const;
