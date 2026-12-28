import { useState } from "react";
import { EmptyCard } from "../../../components/EmptyCard";
import { LoadError } from "../../../components/LoadError";
import { ScreenHead } from "../../../components/ScreenHead";
import { Select } from "../../../components/ui/Select";
import { Failure, Loading, Note, useRights } from "../../../pages/theme-builder/parts";
import { FOLDERS, researchCompanyRisk, useCompanyValue, useRiskAction, type Company, type CompanyValue } from "./api";
import { closest, missing, number, percent, SORTED_BY_WORDING, type Risks } from "./model";
import { HOME, Report, Tabs, companyHref, go, riskHref, tip } from "./parts";

type Tab = "named" | "research" | "value";
const TABS: [Tab, string][] = [["named", "Risks it names"], ["research", "Research"], ["value", "Effect on value"]];
const ABOVE = [{ label: "By company", href: `${HOME}/companies` }];

/** One company: what it names, who is like it, and what its researched risks do to its value. */
export function CompanyPage({ risks, companyId, tab }: { risks: Risks; companyId: string; tab?: string }) {
  const company = risks.companies.find((c) => c.company_id === companyId);
  if (!company) return <div className="tb-page"><ScreenHead title="Company" above={ABOVE} /><p>This company is not in the collection. <a href={`${HOME}/companies`}>Back to By company</a></p></div>;
  const shown = TABS.find(([id]) => id === tab)?.[0] ?? "named";
  return (
    <div className="tb-page">
      <ScreenHead title={company.name} above={ABOVE} lead={<>{company.sector}. Names {company.names.length} of {risks.categories.length} risks in its <Report url={company.url}>annual report</Report>.</>} />
      <Tabs label="This company" tabs={TABS} shown={shown} href={(to) => companyHref(companyId, to)} />
      {shown === "named" ? <NamedRisks risks={risks} company={company} /> : <Researched risks={risks} company={company} tab={shown} />}
    </div>
  );
}

function NamedRisks({ risks, company }: { risks: Risks; company: Company }) {
  const near = closest(risks, company).slice(0, 10), gaps = missing(risks, company, near.map((n) => n.company));
  const areas = risks.areas.map((area) => ({ area, names: company.names.filter((c) => risks.categories[c].area === area) })).filter((a) => a.names.length);
  return (
    <div className="cr-halves">
      <section>
        <h2>What {company.name} names</h2>
        <dl className="cr-facts">{areas.map(({ area, names }) => <div key={area}><dt>{area}</dt><dd>{names.map((c, i) => <span key={c}>{i > 0 && ", "}<a href={riskHref(risks.categories[c].key)}>{risks.categories[c].name}</a></span>)}</dd></div>)}</dl>
        <h2>They name it, {company.name} does not</h2>
        {gaps.length ? (
          <table className="tb-table" aria-label="Risks others name"><thead><tr><th>Risk</th><th className="tb-number">Of {near.length}</th></tr></thead>
            <tbody>{gaps.map((g) => <tr key={g.category}><td><a href={riskHref(risks.categories[g.category].key)}>{risks.categories[g.category].name}</a></td><td className="tb-number">{g.of}</td></tr>)}</tbody></table>
        ) : <p className="muted">Nothing that at least half of the closest companies name.</p>}
        <p className="muted">A gap is a question, not a finding. The risk may stand under another heading. {SORTED_BY_WORDING}</p>
      </section>
      <section>
        <h2>Closest in what they name</h2>
        <table className="tb-table" aria-label="Closest companies"><thead><tr><th>Company</th><th className="tb-number">Similarity</th></tr></thead>
          <tbody>{near.map(({ company: c, similarity, common }) => <tr key={c.company_id}><td><a href={companyHref(c.company_id)}>{c.name}</a><small className="rs-under">{c.sector}{c.sector !== company.sector && ", other sector"}</small></td><td className="tb-number">{percent(similarity)}<small className="rs-under">{common} in common</small></td></tr>)}</tbody></table>
        <p className="muted">Rare risks count more than those that everyone names.</p>
      </section>
    </div>
  );
}

function Researched({ risks, company, tab }: { risks: Risks; company: Company; tab: Tab }) {
  const { data, isError, error } = useCompanyValue(company.company_id);
  if (!data) return isError ? <LoadError what="The research" error={error} /> : <Loading />;
  return tab === "value" ? <Value risks={risks} company={company} value={data} /> : <Folders risks={risks} company={company} value={data} />;
}

const riskName = (risks: Risks, key: string) => risks.categories[risks.at.get(key) ?? -1]?.name ?? key;

function Folders({ risks, company, value: { folders } }: { risks: Risks; company: Company; value: CompanyValue }) {
  const { canEdit } = useRights();
  const open = company.names.map((c) => risks.categories[c]).filter((c) => !folders.some((f) => f.risk === c.key));
  const [wanted, setWanted] = useState("");
  const key = open.find((c) => c.key === wanted)?.key ?? open[0]?.key ?? "";
  const start = useRiskAction(() => researchCompanyRisk(key, company.company_id), FOLDERS, ({ folder_id }) => go(`#/research/${folder_id}`));
  return (
    <>
      {folders.length > 0 && (
        <div className="tb-table-wrap">
          <table className="tb-table" aria-label="Research folders"><thead><tr><th>Question</th><th>Risk</th><th>In the company value</th></tr></thead>
            <tbody>{folders.map((f) => <tr key={f.folder_id}><td><a href={`#/research/${f.folder_id}`}>{f.title}</a></td><td>{riskName(risks, f.risk)}</td><td>{f.counted ? "Counted" : `Not counted: ${f.why_not}`}</td></tr>)}</tbody></table>
        </div>
      )}
      {canEdit && open.length > 0 && (
        <section className="tb-section">
          <h2>{folders.length ? "Research another risk" : "Research a risk of this company"}</h2>
          <p>Opens a research folder: what the company writes, what studies found, assumptions you approve, and what it does to its cash flows and value.</p>
          <div className="tb-actions">
            <Select name="Risk" value={key} onChange={setWanted} options={open.map((c) => ({ value: c.key, label: c.name }))} />
            <button type="button" disabled={start.isPending} aria-busy={start.isPending} onClick={() => start.mutate(undefined)}>Open a research folder</button>
          </div>
          <p className="muted">Opening it costs nothing. The agent starts when you start it in the folder.</p>
          <Failure of={start.error} />
        </section>
      )}
    </>
  );
}

function Value({ risks, company, value }: { risks: Risks; company: Company; value: CompanyValue }) {
  if (value.before == null || value.after == null) return (
    <EmptyCard title="Nothing calculated yet" text="A risk changes the value here once its research folder is calculated."><a className="button-link" href={companyHref(company.company_id, "research")}>Open Research</a></EmptyCard>
  );
  const out = value.folders.filter((f) => !f.counted);
  return (
    <>
      <p className="cr-say">With {value.steps.length === 1 ? "this risk" : `these ${value.steps.length} effects`} the value of {company.name} goes from {number(value.before)} to {number(value.after)} {value.unit}, {number((value.after / value.before - 1) * 100, 1)}%.</p>
      <Waterfall before={value.before} after={value.after} steps={value.steps} />
      {out.length > 0 && <Note><strong>Not in the value</strong>{out.map((f) => <span key={f.folder_id} className="rs-under"><a href={`#/research/${f.folder_id}`}>{f.title}</a>, {riskName(risks, f.risk)}: {f.why_not}</span>)}</Note>}
      <p className="cr-foot">A cause counts once when two folders name it in the same words. “Copper price” and “price of copper” would count twice, so compare the steps above. Figures, growth and cost of capital come from the newest folder.</p>
    </>
  );
}

/** From the value today to the value with the risks, one step after the other. */
function Waterfall({ before, after, steps }: { before: number; after: number; steps: CompanyValue["steps"] }) {
  const moves = steps.map((s, i) => { const from = steps.slice(0, i).reduce((sum, x) => sum + x.change, before); return { name: s.cause, from, to: from + s.change }; });
  const ends = [before, after, ...moves.map((m) => m.to)], lowest = Math.min(...ends), low = lowest > 0 ? lowest * 0.96 : lowest * 1.04, high = Math.max(...ends);
  const x = (v: number) => ((v - low) / (high - low || 1)) * 100;
  const bar = (name: string, from: number, to: number, total: boolean, text: string, key: number) => (
    <div key={key} {...tip(text, name)}><span>{name}</span><span className="cr-track"><i className={total ? "total" : undefined} style={{ left: `${total ? 0 : Math.min(x(from), x(to))}%`, width: `${total ? x(to) : Math.max(0.4, Math.abs(x(to) - x(from)))}%` }} /></span><span className="tb-number">{text}</span></div>
  );
  return (
    <>
      <div className="cr-fall">
        {bar("Value today", 0, before, true, number(before), -1)}
        {moves.map((m, i) => bar(m.name, m.from, m.to, false, number(m.to - m.from), i))}
        {bar("With these risks", 0, after, true, number(after), -2)}
      </div>
      <p className="muted">The bars do not start at zero, but at {number(low)}, so that the steps can be seen. The size of a step depends a little on the order.</p>
    </>
  );
}
