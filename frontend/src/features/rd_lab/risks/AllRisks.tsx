import { useState } from "react";
import { ScreenHead } from "../../../components/ScreenHead";
import { Failure, ListWindow, Note, Section, useRights } from "../../../pages/theme-builder/parts";
import { decideLosses, useRiskAction, useWork, type Category, type Work } from "./api";
import { Flow } from "./Flow";
import { LINES, inSector, lineName, number, percent, SORTED_BY_WORDING, topSectors, type Risks } from "./model";
import { Bar, Pick, Seg, riskHref, tip } from "./parts";
import { Spread } from "./Spread";

type View = "flow" | "spread" | "bars" | "table";
type By = "area" | "line";
const VIEWS: [View, string][] = [["flow", "Flow"], ["spread", "Spread"], ["bars", "Bars"], ["table", "Table"]];

/** What the companies name, sorted into the categories. */
export function AllRisks({ risks }: { risks: Risks }) {
  const work = useWork().data;
  const [view, setView] = useState<View>("flow");
  const [by, setBy] = useState<By>("area");
  const [sector, setSector] = useState("");
  const [find, setFind] = useState("");
  const words = find.trim().toLowerCase();
  const hit = (c: Category) => !words || `${c.name} ${c.area}`.toLowerCase().includes(words);
  const waiting = work?.open_theses ?? {};
  return (
    <div className="tb-page">
      <ScreenHead title="All risks" lead={`What ${number(risks.companies.length)} companies name as a risk in their annual reports, in ${risks.categories.length} categories.`} />
      {work && <Candidate risks={risks} work={work} />}
      {Object.keys(waiting).length > 0 && <Note tone="warn"><strong>Theses wait for you:</strong> {Object.entries(waiting).map(([key, n], i) => <span key={key}>{i > 0 && ", "}<a href={riskHref(key, "theses")}>{risks.categories[risks.at.get(key)!]?.name ?? key} ({n})</a></span>)}</Note>}
      <div className="cr-controls">
        {view !== "flow" && <input type="search" className="cr-find" aria-label="Find a risk" placeholder="Find a risk" value={find} onChange={(e) => setFind(e.target.value)} />}
        <Pick label="Sector" options={[["", "All"], ...risks.sectors.map((s): [string, string] => [s, s])]} value={sector} onChange={setSector} />
        {(view === "bars" || view === "table") && <Seg label="Group by" options={[["area", "Area"], ["line", "Line of the model"]]} value={by} onChange={setBy} />}
        <Seg label="Show" options={VIEWS} value={view} onChange={setView} />
      </div>
      {view === "flow" ? <Flow risks={risks} sector={sector} /> : view === "spread" ? <Spread risks={risks} sector={sector} hit={hit} /> : <Listed risks={risks} sector={sector} by={by} hit={hit} table={view === "table"} />}
      <Sources risks={risks} />
      <Nowhere risks={risks} />
    </div>
  );
}

const LOSSES_TEXT = { left_out: "The statements stay under “Fits nowhere”.", added: "“Losses and swings in results” is filled with the next collection." };

/** Many reports warn of losses. ARP suggests to leave that out, because it is a result and no cause. */
function Candidate({ risks, work }: { risks: Risks; work: Work }) {
  const { canEdit } = useRights();
  const decide = useRiskAction(decideLosses);
  const choice = work.decisions.losses;
  if (choice !== "open") {
    return risks.at.has("losses") && choice === "added" ? null
      : <Note action={canEdit && <button type="button" className="secondary" disabled={decide.isPending} aria-busy={decide.isPending} onClick={() => decide.mutate("open")}>Undo</button>}><strong>{choice === "added" ? "Category added" : "Left out"}</strong> {LOSSES_TEXT[choice]}<Failure of={decide.error} /></Note>;
  }
  if (!risks.losses) return null;
  return (
    <Note tone="warn" action={canEdit && (
      <div className="tb-actions">
        <button type="button" disabled={decide.isPending} aria-busy={decide.isPending} onClick={() => decide.mutate("left_out")}>Leave it out</button>
        <button type="button" className="secondary" disabled={decide.isPending} aria-busy={decide.isPending} onClick={() => decide.mutate("added")}>Add it</button>
      </div>
    )}>
      <strong>One candidate for a new category</strong><br />{risks.losses_companies} companies warn that their results may swing or that losses may go on. That is a result and not a cause, so ARP suggests leaving it out.
      <Failure of={decide.error} />
    </Note>
  );
}

function Listed({ risks, sector, by, hit, table }: { risks: Risks; sector: string; by: By; hit: (c: Category) => boolean; table: boolean }) {
  const of = sector ? risks.size.get(sector)! : risks.companies.length;
  const rows = risks.categories.map((c, i) => ({ c, n: inSector(risks, i, sector), i })).filter(({ c }) => hit(c)).sort((a, b) => b.n - a.n);
  const groups = (by === "area" ? risks.areas.map((a) => ({ name: a, rows: rows.filter(({ c }) => c.area === a) })) : LINES.map(([line, name]) => ({ name, rows: rows.filter(({ c }) => c.line === line) }))).filter((g) => g.rows.length);
  if (!groups.length) return <p className="muted">No risk found.</p>;
  if (!table) return (
    <>
      <p className="muted">Bars show how many of the {number(of)} companies{sector && ` in ${sector}`} name the risk.</p>
      <div className="cr-areas">{groups.map((g) => (
        <section key={g.name}><h3>{g.name}</h3>{g.rows.map(({ c, n }) => (
          <a key={c.key} className="cr-row" href={riskHref(c.key)} {...tip(`${n} companies, ${percent(n / of)}`, c.name, c.about)}><span>{c.name}</span><Bar share={n / of} /><span className="tb-number">{n}</span></a>
        ))}</section>
      ))}</div>
    </>
  );
  return (
    <div className="tb-table-wrap" data-long="true">
      <table className="tb-table" aria-label="Risks">
        <thead><tr><th>Risk</th><th>Companies</th><th className="rs-wide">Most often in</th><th className="rs-wide">{by === "area" ? "Acts on" : "Area"}</th></tr></thead>
        {groups.map((g) => (
          <tbody key={g.name}>
            <tr className="cr-group"><th colSpan={4} scope="rowgroup">{g.name}</th></tr>
            {g.rows.map(({ c, n, i }) => {
              const [top] = topSectors(risks, i);
              return (
                <tr key={c.key}>
                  <td><a href={riskHref(c.key)}>{c.name}</a><small className="rs-under">{c.about}</small></td>
                  <td><span className="cr-count"><Bar share={n / of} /><span className="tb-number">{n}</span></span></td>
                  <td className="rs-wide">{top.sector}, {percent(top.share)}</td>
                  <td className="rs-wide">{by === "area" ? lineName(c.line) : c.area}</td>
                </tr>
              );
            })}
          </tbody>
        ))}
      </table>
    </div>
  );
}

const Sources = ({ risks }: { risks: Risks }) => (
  <Section title="Where the categories come from">
    <p className="tb-intro">The {risks.areas.length} areas come from published work, the categories below them were written for ARP. Each one is tied to a line of the model.</p>
    <div className="tb-table-wrap">
      <table className="tb-table" aria-label="Sources of the categories">
        <thead><tr><th>Source</th><th className="rs-wide">What it is</th><th>How it is used</th></tr></thead>
        <tbody>
          <tr><td><a href="https://arxiv.org/abs/2601.15247" target="_blank" rel="noreferrer">Dolphin and others, 2026</a></td><td className="rs-wide">Areas, groups and types for the risks in US annual reports</td><td>The 7 areas, reworded (CC BY 4.0)</td></tr>
          <tr><td><a href="https://www.jbs.cam.ac.uk/centres/risk/publications/managing-multi-threat/cambridge-taxonomy-of-business-risks/" target="_blank" rel="noreferrer">Cambridge Taxonomy of Business Risks, 2019</a></td><td className="rs-wide">6 classes, 37 families and 175 types, sorted by cause</td><td>Only to check for gaps; its text is protected and not copied</td></tr>
          <tr><td>The annual reports</td><td className="rs-wide">What fitted nowhere</td><td>Added: insurance claims, rents and property values, regulated prices, reserves in the ground, large contracts</td></tr>
        </tbody>
      </table>
    </div>
  </Section>
);

const Nowhere = ({ risks }: { risks: Risks }) => (
  <Section title={`Fits nowhere: ${number(risks.nowhere)} statements`}>
    <p className="tb-intro">{percent(risks.nowhere / Math.max(1, risks.statements))} of all statements, among them those that name no cause. {number(risks.uncertain)} statements are uncertain. {SORTED_BY_WORDING}</p>
    <ListWindow rows={risks.nowhere_examples} name={(h) => h} find="Find a statement">{(shown) => (
      <table className="tb-table" aria-label="Fits nowhere"><tbody>{shown.map((h, i) => <tr key={i}><td>{h}</td></tr>)}</tbody></table>
    )}</ListWindow>
  </Section>
);
