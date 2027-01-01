import "../research/research.css";
import "./risks.css";
import { LoadError } from "../../../components/LoadError";
import { isNotFound } from "../../../lib/apiError";
import { ListWindow, Loading, Section, count, useRights } from "../../../pages/theme-builder/parts";
import { useNamers, useThemeRisks, useWork } from "./api";
import { HOME, Report, companyHref, riskHref } from "./parts";
import { GAP } from "../../../lib/gap";

const COLLECTION = <a href={HOME}>Open Collection</a>;

/** On the results of a theme: the risks that set its companies apart from all others, and what they do about them. */
export function ThemeRisks({ taxonomyId }: { taxonomyId: string }) {
  const { data, error, isPending } = useThemeRisks(taxonomyId);
  const work = useWork().data;
  const { canEdit } = useRights();
  const stored = work?.themes.find((t) => t.value === taxonomyId)?.companies ?? 0;
  const missing = !data?.companies.length && stored > 0;
  return (
    <Section title="Risks of these companies" actions={missing && canEdit && <a className="button-link secondary" href={`${HOME}?theme=${encodeURIComponent(taxonomyId)}`}>Collect their risks</a>}>
      {isPending ? <Loading />
        : error && !isNotFound(error) ? <LoadError what="The risks" error={error} />
        : data?.companies.length ? <>
          <p>What each company names as a risk in its annual report and few others do.</p>
          <ListWindow rows={data.companies} name={(c) => c.name} find="Find a company with risks">{(shown) => (
            <table className="tb-table" aria-label="Risks of these companies">
              <thead><tr><th className="cr-w-company">Company</th><th>Named by few others</th></tr></thead>
              <tbody>{shown.map((c) => (
                <tr key={c.company_id} className="cr-top">
                  <td><a href={companyHref(c.company_id)}>{c.name}</a><small className="rs-under">{c.sector}{GAP}<Report url={c.url} /></small></td>
                  <td><ul className="cr-plain">{c.risks.map((r) => <li key={r.key}><a href={riskHref(r.key)}>{r.name}</a> <span className="muted">{r.named_by} of {data.collected}</span><small className="rs-under">{r.heading}</small>{r.measure && <small className="rs-under">What it does: {r.measure}</small>}</li>)}</ul></td>
                </tr>
              ))}</tbody>
            </table>
          )}</ListWindow>
          {data.without_report > 0 && <p className="muted">{count(data.without_report, "company", "companies")} of the theme {data.without_report === 1 ? "is" : "are"} missing here: no US annual report is stored.</p>}
        </>
        : <p className="muted">{missing ? `${count(stored, "company has", "companies have")} a stored annual report, but its risks are not collected yet.` : "None of the companies has a US annual report in the Data Hub, so ARP does not know their risks."}</p>}
    </Section>
  );
}

/** Which companies name one of the `words` where they write about risks. For a box of a theme graph or a driver. */
export function NamedAsRisk({ words, level = "h3" }: { words: string[]; level?: "h2" | "h3" }) {
  const { data, error, isPending } = useNamers(words);
  const Heading = level;
  return (
    <>
      <Heading>Named as a risk</Heading>
      {isPending ? <Loading />
        : isNotFound(error) ? <p className="muted">No risks are collected yet. {COLLECTION}</p>
        : !data ? <LoadError what="The annual reports" error={error} />
        : !data.companies.length ? <p className="muted">None of the {data.collected} annual reports names it in the section on risks. That does not mean that there is no risk.</p>
        : <>
          <p>{data.companies.length} of {data.collected} annual reports {data.companies.length === 1 ? "names" : "name"} it in the section on risks.</p>
          <div className="cr-window cr-low" tabIndex={0} role="region" aria-label="Companies that name it as a risk"><ul className="cr-quotes">{data.companies.map((c) => <li key={c.company_id}><a href={companyHref(c.company_id)}>{c.name}</a> <span className="muted">{c.sector}</span><small className="rs-under">“{c.quote}” <Report url={c.url} quote={c.quote} /></small></li>)}</ul></div>
          <p className="muted">Found by the words {words.join(", ")}. A word can also mean something else; the sentence shows it.</p>
        </>}
    </>
  );
}
