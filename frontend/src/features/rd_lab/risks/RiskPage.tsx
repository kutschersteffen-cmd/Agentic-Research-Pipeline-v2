import { useState, type FormEvent } from "react";
import { useLocation } from "react-router-dom";
import { EmptyCard } from "../../../components/EmptyCard";
import { LoadError } from "../../../components/LoadError";
import { ScreenHead } from "../../../components/ScreenHead";
import { Failure, Loading, useRights } from "../../../pages/theme-builder/parts";
import { NAMES, rename, useRisk, useRiskAction, type RiskDetail } from "./api";
import { lineName, percent, share, SORTED_BY_WORDING, topSectors, type Risks } from "./model";
import { Bar, HOME, Pick, Report, Tabs, companyHref, riskHref } from "./parts";
import { RiskModel } from "./RiskModel";
import { RiskTheses } from "./RiskTheses";

const TABS = [["companies", "Who names it"], ["measures", "What they do"], ["theses", "Theses"], ["model", "Model"]] as [Tab, string][];
type Tab = "companies" | "measures" | "theses" | "model";
const ABOVE = [{ label: "All risks", href: `${HOME}/all` }];

/** One risk: who names it, what they do about it, theses with evidence, and what a change does to the figures. */
export function RiskPage({ risks, riskKey, tab }: { risks: Risks; riskKey: string; tab?: string }) {
  const at = risks.at.get(riskKey);
  const { data: detail, isError, error } = useRisk(riskKey);
  if (at === undefined) return <div className="tb-page"><ScreenHead title="Risk" above={ABOVE} /><p>This risk is not in the collection. <a href={`${HOME}/all`}>Back to All risks</a></p></div>;
  const shown = TABS.find(([id]) => id === tab)?.[0] ?? "companies";
  const body = { companies: Named, measures: Measures, theses: RiskTheses, model: RiskModel }[shown];
  const Body = body;
  return (
    <div className="tb-page">
      <ScreenHead title={risks.categories[at].name} above={ABOVE} lead={risks.categories[at].about} />
      <Tabs label="This risk" tabs={TABS} shown={shown} href={(to) => riskHref(riskKey, to)} />
      {detail ? <Body risks={risks} at={at} detail={detail} /> : isError ? <LoadError what="The risk" error={error} /> : <Loading />}
    </div>
  );
}

export type RiskProps = { risks: Risks; at: number; detail: RiskDetail };

function Named({ risks, at, detail }: RiskProps) {
  const [sector, setSector] = useState(new URLSearchParams(useLocation().search).get("sector") ?? "");
  const [find, setFind] = useState("");
  const [wording, setWording] = useState<number | null>(null);
  const words = find.trim().toLowerCase(), category = risks.categories[at];
  const shown = detail.mentions.filter((m) => {
    const company = risks.companies[m.company];
    return (!sector || company.sector === sector) && (wording === null || m.wordings.includes(wording)) && (!words || company.name.toLowerCase().includes(words));
  });
  const most = Math.max(1, ...detail.wordings.map((w) => w.companies));
  return (
    <>
      <p>{detail.mentions.length} of {risks.companies.length} companies name it, {percent(share(risks, at))}. It acts on: {lineName(category.line).toLowerCase()}. <a href={`${HOME}/similar/${category.key}`}>Similar risks</a></p>
      <p className="cr-foot">{SORTED_BY_WORDING}</p>
      {detail.wordings.length > 1 && (
        <section className="tb-section">
          <h2>How they put it</h2>
          <div className="cr-wordings">{detail.wordings.map((w, i) => <button key={i} type="button" className="cr-pick" aria-pressed={wording === i} onClick={() => setWording(wording === i ? null : i)}><span>{w.heading}</span><Bar share={w.companies / most} /><span className="tb-number">{w.companies}</span></button>)}</div>
          <p className="muted">Statements with similar words, shown by the most typical one. Click to see only these companies.</p>
        </section>
      )}
      <section className="tb-section">
        <h2>Sectors</h2>
        <div className="cr-sectors">{topSectors(risks, at).map((s) => <button key={s.sector} type="button" className="cr-pick" aria-pressed={sector === s.sector} onClick={() => setSector(sector === s.sector ? "" : s.sector)}><span>{s.sector}</span><Bar share={s.share} /><span className="tb-number">{percent(s.share)}</span></button>)}</div>
      </section>
      <section className="tb-section">
        <h2>What they say</h2>
        <div className="cr-controls">
          <input type="search" className="cr-find" aria-label="Find a company" placeholder="Find a company" value={find} onChange={(e) => setFind(e.target.value)} />
          <Pick label="Sector" options={[["", "All"], ...risks.sectors.map((s): [string, string] => [s, s])]} value={sector} onChange={setSector} />
          <span className="muted" role="status">{shown.length} of {detail.mentions.length} companies</span>
        </div>
        <div className="tb-table-wrap" data-long={detail.mentions.length > 10}>
          <table className="tb-table" aria-label="Companies that name it">
            <thead><tr><th className="cr-w-company">Company</th><th>What it says</th></tr></thead>
            <tbody>{shown.map((m) => { const c = risks.companies[m.company]; return <tr key={m.company}><td><a href={companyHref(c.company_id)}>{c.name}</a><small className="rs-under">{c.sector}</small></td><td>{m.heading} <Report url={c.url} quote={m.heading} /></td></tr>; })}</tbody>
          </table>
          {!shown.length && <p className="muted">No company found.</p>}
        </div>
      </section>
      <Rename riskKey={category.key} name={category.name} />
    </>
  );
}

function Rename({ riskKey, name }: { riskKey: string; name: string }) {
  const { canEdit } = useRights();
  const [to, setTo] = useState(name);
  const save = useRiskAction((text: string) => rename(riskKey, text), NAMES);
  if (!canEdit) return null;
  return (
    <form className="tb-section" onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate(to.trim()); }}>
      <h2>Change the name</h2>
      <div className="tb-actions"><input className="cr-find" aria-label="Name of the risk" maxLength={60} value={to} onChange={(e) => setTo(e.target.value)} /><button type="submit" className="secondary" disabled={save.isPending || to.trim() === name}>Rename</button></div>
      <p className="muted">Leave it empty to get the original name back.</p>
      <Failure of={save.error} />
    </form>
  );
}

function Measures({ risks, detail }: RiskProps) {
  const kinds = Object.entries(detail.measures).filter(([, rows]) => rows.length).sort((a, b) => b[1].length - a[1].length);
  const [picked, setPicked] = useState(kinds[0]?.[0]);
  const rows = detail.measures[picked ?? ""] ?? [];
  if (!kinds.length) return <EmptyCard title="No measure found" text="A rule looks for sentences in which a company says what it does. For this risk it found none; that does not mean that nobody does anything." />;
  const companies = new Set(kinds.flatMap(([, all]) => all.map((m) => m.company))).size;
  return (
    <>
      <p>{companies} of {detail.mentions.length} companies say what they do about it. The others only name the risk, or the rule did not find their measure.</p>
      <div className="cr-measures">
        <div role="group" aria-label="Measures">{kinds.map(([kind, all]) => <button key={kind} type="button" className="cr-pick" aria-pressed={kind === picked} onClick={() => setPicked(kind)}><span>{kind}</span><span className="tb-number">{all.length}</span></button>)}</div>
        <div className="cr-window" tabIndex={0} role="region" aria-label={picked}><ul className="cr-quotes">{rows.map((m, i) => { const c = risks.companies[m.company]; return <li key={i}><a href={companyHref(c.company_id)}>{c.name}</a> <span className="muted">{c.sector}</span><blockquote>{m.quote}</blockquote><Report url={c.url} quote={m.quote}>Annual report</Report></li>; })}</ul></div>
      </div>
      <p className="cr-foot">Found by a rule in the risk section, not by a model. In a sample about three of four were real measures.</p>
    </>
  );
}
