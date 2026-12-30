import { CompanyCell } from "../../../../components/ui/CompanyLogo";
import { errorDetail } from "../../../../lib/barrier";
import { projectHref } from "../../../../lib/argusProjects";
import { dateText } from "../../../../lib/runs";
import type { Project, ProjectTheme } from "../../../../types";
import { SearchList } from "../SearchList";
import { useCanEdit } from "../useCanEdit";
import { counted, ratingCounts, takenVersion, themeHref, useThemeDecision, type ThemeCompany } from "./themeData";

/** `Take over`, or for a new version of a taken theme `Take version 2` and `Keep version 1`. */
function Decide({ project, theme, before }: { project: Project; theme: ProjectTheme; before: ProjectTheme | undefined }) {
  const decide = useThemeDecision(project, theme);
  if (!useCanEdit()) return null;
  return (
    <>
      <button type="button" className="primary-button" disabled={decide.isPending} aria-busy={decide.isPending && decide.variables === true} onClick={() => decide.mutate(true)}>{before ? `Take version ${theme.version}` : "Take over"}</button>
      {before && <button type="button" className="btn-ghost" disabled={decide.isPending} aria-busy={decide.isPending && decide.variables === false} onClick={() => decide.mutate(false)}>Keep version {before.version}</button>}
      {decide.isError && <span className="error-text" role="alert">{errorDetail(decide.error)}</span>}
    </>
  );
}

/** On the overview, above everything else: a theme Theme Lab sent and nobody decided on yet. */
export function NewTheme({ project, theme, themes }: { project: Project; theme: ProjectTheme; themes: ProjectTheme[] }) {
  return (
    <div className="ath-new" role="group" aria-label={`New from Theme Lab: ${theme.name}`}>
      <div>
        <h2>New from Theme Lab: {theme.name}</h2>
        <p className="muted">{theme.sent_at && `Sent ${dateText(theme.sent_at)}, `}version {theme.version}, {counted(theme.companies.length, "company", "companies")}</p>
      </div>
      <div className="ath-new-actions"><a href={themeHref(project, theme)}>Look at it</a><Decide project={project} theme={theme} before={takenVersion(themes, theme)} /></div>
    </div>
  );
}

const Report = ({ company }: { company: ThemeCompany }) => (company.has_report ? <span className="ath-ok">Yes</span> : <span data-need="">Report missing</span>);

function CompanyTable({ label, theme }: { label: string; theme: ProjectTheme }) {
  return (
    <section aria-labelledby="ath-companies">
      <h2 id="ath-companies" className="aprj-sub">{label}</h2>
      <SearchList label="Companies" items={theme.companies} text={(c) => `${c.name} ${c.rating}`}>
        {(shown) => (
          <table className="plain-table ath-table">
            <thead><tr><th scope="col">Company</th><th scope="col">Rating</th><th scope="col">Report in ARP</th></tr></thead>
            <tbody>{shown.map((c) => <tr key={c.company_id}><th scope="row"><CompanyCell company={c.company_id} name={c.name} /></th><td>{c.rating}</td><td><Report company={c} /></td></tr>)}</tbody>
          </table>
        )}
      </SearchList>
    </section>
  );
}

const names = (list: string[]) => (list.length ? list.join(", ") : "None");

/** What a new version changes against the one taken. */
function Changes({ before, theme }: { before: ProjectTheme; theme: ProjectTheme }) {
  const was = new Map(before.companies.map((c) => [c.company_id, c]));
  const now = new Map(theme.companies.map((c) => [c.company_id, c]));
  const missing = (list: string[], from: string[]) => list.filter((name) => !from.includes(name));
  const rerated = theme.companies.filter((c) => was.has(c.company_id) && was.get(c.company_id)!.rating !== c.rating);
  const changed: { company: ThemeCompany; from: string; to: string }[] = [
    ...theme.companies.filter((c) => !was.has(c.company_id)).map((c) => ({ company: c, from: "–", to: c.rating })),
    ...rerated.map((c) => ({ company: c, from: was.get(c.company_id)!.rating, to: c.rating })),
    ...before.companies.filter((c) => !now.has(c.company_id)).map((c) => ({ company: c, from: c.rating, to: "Leaves" })),
  ];
  const rows: [string, string, string][] = [
    ["Companies", String(before.companies.length), String(theme.companies.length)],
    ["High / Medium / Low", ratingCounts(before).join(" / "), ratingCounts(theme).join(" / ")],
    ["Schema", counted(before.schema_fields.length, "field", "fields"), counted(theme.schema_fields.length, "field", "fields")],
    ["Fields added", "–", names(missing(theme.schema_fields, before.schema_fields))],
    ["Fields removed", "–", names(missing(before.schema_fields, theme.schema_fields))],
  ];
  return (
    <>
      <table className="plain-table ath-table ath-changes">
        <thead><tr><th scope="col">Change</th><th scope="col">Version {before.version}</th><th scope="col">Version {theme.version}</th></tr></thead>
        <tbody>{rows.map(([label, from, to]) => <tr key={label}><th scope="row">{label}</th><td>{from}</td><td>{to}</td></tr>)}</tbody>
      </table>
      <section aria-labelledby="ath-changed">
        <h2 id="ath-changed" className="aprj-sub">Companies that change</h2>
        {changed.length === 0 ? <p className="scr-empty">The same companies with the same ratings.</p> : (
          <SearchList label="Companies" items={changed} text={(c) => c.company.name}>
            {(shown) => (
              <table className="plain-table ath-table">
                <thead><tr><th scope="col">Company</th><th scope="col">Version {before.version}</th><th scope="col">Version {theme.version}</th><th scope="col">Report in ARP</th></tr></thead>
                <tbody>{shown.map(({ company, from, to }) => <tr key={company.company_id}><th scope="row"><CompanyCell company={company.company_id} name={company.name} /></th><td>{from}</td><td>{to}</td><td><Report company={company} /></td></tr>)}</tbody>
              </table>
            )}
          </SearchList>
        )}
      </section>
    </>
  );
}

/** `#/argus/projects/themes?theme=<id>`: what a theme that waits would bring, before someone takes it. */
export function WaitingTheme({ project, theme, themes }: { project: Project; theme: ProjectTheme; themes: ProjectTheme[] }) {
  const before = takenVersion(themes, theme);
  const [high, medium, low] = ratingCounts(theme);
  const missing = theme.companies.filter((c) => !c.has_report).length;
  return (
    <div className="aprj-body">
      <p className="aprj-back"><a href={projectHref(project.project_id)}>← Overview</a> <strong>{theme.name}{before && `: version ${theme.version} is available`}</strong>{!before && <span className="muted">Version {theme.version}</span>}</p>
      {before ? <Changes before={before} theme={theme} /> : (
        <>
          <dl className="aprj-facts">
            {theme.sent_at && <><dt>Sent from Theme Lab</dt><dd>{dateText(theme.sent_at)}</dd></>}
            <dt>Schema</dt><dd>{counted(theme.schema_fields.length, "field", "fields")}</dd>
            <dt>Companies</dt><dd>{theme.companies.length}: {high} High, {medium} Medium, {low} Low</dd>
            <dt>Without a report</dt><dd data-need={missing > 0 || undefined}>{missing}</dd>
          </dl>
          <CompanyTable label="Companies from Theme Lab" theme={theme} />
        </>
      )}
      {before && <p className="muted">Values read for version {before.version} stay stored. The next run reads version {theme.version}.</p>}
      <div className="row-actions"><Decide project={project} theme={theme} before={before} /></div>
    </div>
  );
}
