import { useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { LoadError } from "../../../components/LoadError";
import { ScreenHead } from "../../../components/ScreenHead";
import { Select } from "../../../components/ui/Select";
import { dateText } from "../../../lib/runs";
import { Failure, Loading, Note, count, useRights } from "../../../pages/theme-builder/parts";
import { candidateOpen, collect, useOverview, useRiskAction, useWork, type Overview, type Scope, type Work } from "./api";
import { number } from "./model";
import { HOME, riskHref } from "./parts";

const STEPS = [["read", "Reading the reports"], ["sort", "Putting the statements into categories"], ["compare", "Finding measures and comparing"]] as const;

/** Where the work starts: whose reports are read, what ARP does with them, and what a person decides. */
export function Collection() {
  const { data: work, error, isError } = useWork();
  const overview = useOverview(Boolean(work?.collection)).data;
  const { canEdit } = useRights();
  const wanted = new URLSearchParams(useLocation().search).get("theme") ?? ""; // a theme page asks for the risks of its companies
  const [again, setAgain] = useState(wanted !== "");
  if (!work) return <div className="tb-page"><ScreenHead title="Collection" />{isError ? <LoadError what="The collection" error={error} /> : <Loading />}</div>;
  const running = work.run?.state === "running";
  const open = Object.entries(work.open_theses);
  return (
    <div className="tb-page">
      <ScreenHead title="Collection" lead={work.finished_at ? `${scopeName(work.scope, work)}, collected ${dateText(work.finished_at)}` : "ARP reads what companies call a risk in their annual reports, sorts it and compares the companies."} />
      {running && <Note><span className="rs-wheel" aria-hidden="true" /><strong>{STEPS.find(([id]) => id === work.run?.step)?.[1] ?? "Starting"}</strong><br />This takes a few minutes. You can leave this page.</Note>}
      {work.run?.state === "failed" && <Note tone="bad"><strong>The collection stopped</strong><br />{work.run.error}</Note>}
      {!running && work.collection && (candidateOpen(work) || open.length > 0) && (
        <Note tone="warn" action={<a className="button-link" href={open.length ? riskHref(open[0][0], "theses") : `${HOME}/all`}>{open.length ? "Decide on theses" : "Check the categories"}</a>}>
          <strong>Collected and sorted. Now it is your turn.</strong><br />Look at the risks first, then open the one that matters to you.
        </Note>
      )}
      {!running && canEdit && (!work.collection || again) && <Start work={work} wanted={wanted} onStarted={() => setAgain(false)} />}
      <section className="tb-section">
        <div className="tb-section-head">
          <h2>{work.collection || running ? "Steps" : "What happens then"}</h2>
          {!running && canEdit && work.collection && !again && <button type="button" className="secondary" onClick={() => setAgain(true)}>Collect again</button>}
        </div>
        <Steps work={work} overview={overview} open={open} />
      </section>
      <p className="cr-foot">Reading and sorting cost nothing: ARP does both on its own server without a language model. It learns the wording of the categories from all {number(work.companies)} stored reports, also when you collect fewer.</p>
    </div>
  );
}

const scopeName = (scope: Scope, work: Work) =>
  scope.kind === "all" ? "All companies" : scope.kind === "sector" ? scope.value : `Theme: ${work.themes.find((t) => t.value === scope.value)?.name ?? scope.value}`;

function Start({ work, wanted, onStarted }: { work: Work; wanted: string; onStarted: () => void }) {
  const themes = work.themes.filter((t) => t.companies > 0);
  const [kind, setKind] = useState<Scope["kind"]>(themes.some((t) => t.value === wanted) ? "theme" : "all");
  const [sector, setSector] = useState(work.sectors[0]?.value ?? "");
  const [theme, setTheme] = useState((themes.find((t) => t.value === wanted) ?? themes[0])?.value ?? "");
  const start = useRiskAction(collect, [], onStarted);
  const kinds: [Scope["kind"], string, string, boolean][] = [
    ["all", "All companies", `${number(work.companies)} with a US annual report in the Data Hub`, true],
    ["sector", "One sector", "For example utilities", work.sectors.length > 0],
    ["theme", "Companies of a theme", themes.length ? count(themes.length, "theme", "themes") : "No theme has a company with a stored report", themes.length > 0],
  ];
  const value = kind === "sector" ? sector : kind === "theme" ? theme : "";
  if (!work.companies) return <Note>No annual report is stored yet. Load the filings in the Data Hub first.</Note>;
  return (
    <section className="tb-section">
      <h2>Whose risks should ARP collect?</h2>
      <div className="cr-scopes" role="group" aria-label="Companies">
        {kinds.map(([id, name, about, possible]) => (
          <button key={id} type="button" className="tg-card" aria-pressed={kind === id} disabled={!possible} onClick={() => setKind(id)}><b>{name}</b><span className="muted">{about}</span></button>
        ))}
      </div>
      <div className="tb-actions">
        {kind === "sector" && <Select name="Sector" value={sector} onChange={setSector} options={work.sectors.map((s) => ({ value: s.value, label: `${s.name} (${s.companies})` }))} />}
        {kind === "theme" && <Select name="Theme" value={theme} onChange={setTheme} options={themes.map((t) => ({ value: t.value, label: `${t.name} (${t.companies})` }))} />}
        <button type="button" disabled={start.isPending} aria-busy={start.isPending} onClick={() => start.mutate({ kind, value })}>Start collection</button>
      </div>
      {work.collection && <p className="muted">The new collection replaces the one you see now: {scopeName(work.scope, work)}.</p>}
      <Failure of={start.error} />
    </section>
  );
}

type Row = { name: string; about: string; who: "You" | "ARP"; href?: string; result: ReactNode; at?: string };

function Steps({ work, overview, open }: { work: Work; overview?: Overview; open: [string, number][] }) {
  const waits = open.reduce((n, [, theses]) => n + theses, 0);
  const rows: Row[] = [
    { name: "Choose companies", about: "You say whose annual reports are read.", who: "You", result: overview && scopeName(work.scope, work) },
    { name: "Read the reports", about: "The section on risks, one statement per heading.", who: "ARP", at: "read", href: `${HOME}/companies`,
      result: overview && `${number(overview.statements)} statements from ${count(overview.companies.length, "company", "companies")}.${overview.unread ? ` ${count(overview.unread, "report has", "reports have")} no section ARP could cut into statements.` : ""}` },
    { name: "Put into categories", about: "Every statement goes into one of the fixed categories, a few into two.", who: "ARP", at: "sort", href: `${HOME}/all`,
      result: overview && `${overview.categories.length} categories. ${number(overview.nowhere)} statements fit nowhere.` },
    { name: "Find measures", about: "What the companies say they do about each risk.", who: "ARP", at: "compare", result: overview && "Shown inside each risk." },
    { name: "Check the categories", about: "Decide on the one ARP proposes, rename what is unclear.", who: "You", href: `${HOME}/all`,
      result: overview && (candidateOpen(work) ? <span className="tb-warn">1 for you</span> : "Checked.") },
    { name: "Decide on theses", about: "For a risk you choose, ARP proposes theses with evidence for and against.", who: "You", href: open.length ? riskHref(open[0][0], "theses") : undefined,
      result: overview && (waits ? <span className="tb-warn">{waits} for you</span> : "Open a risk and ask for them.") },
    { name: "Calculate", about: "What a change does to sales, costs and capital, company by company.", who: "ARP", result: overview && "Open for every risk." },
    { name: "Research", about: "A thesis or a company's risk gets a research folder with studies and a valuation.", who: "ARP", href: "#/research", result: overview && "Starts when you say so." },
  ];
  const now = work.run?.state === "running" ? work.run.step : null;
  return (
    <div className="tb-table-wrap">
      <table className="tb-table" aria-label="Steps">
        <thead><tr><th>Step</th><th className="cr-w-who">Who</th><th>Result</th></tr></thead>
        <tbody>{rows.map((row) => (
          <tr key={row.name}>
            <td>{overview && row.href ? <a href={row.href}>{row.name}</a> : row.name}<small className="rs-under">{row.about}</small></td>
            <td>{row.who}</td>
            <td>{now && row.at === now ? "Working" : row.result}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}
