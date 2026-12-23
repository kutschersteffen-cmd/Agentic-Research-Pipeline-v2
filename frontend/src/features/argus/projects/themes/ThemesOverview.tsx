import "../../../../styles/argusThemes.css";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { errorDetail } from "../../../../lib/barrier";
import { matrixQuery, projectHref, themesQuery } from "../../../../lib/argusProjects";
import { dateText } from "../../../../lib/runs";
import type { Project, ProjectSummary, ProjectTheme } from "../../../../types";
import { Figure, GetStarted, useProjectRuns } from "../ProjectOverview";
import { SearchList } from "../SearchList";
import { StartRun } from "../StartRun";
import { CompanyStatus } from "./CompanyStatus";
import { companyHref, openValues, ratingCounts, revenueShares, themeHref, tooOld, valueText, width } from "./themeData";
import { NewTheme, WaitingTheme } from "./WaitingTheme";

/** One bar per company of a theme: its newest stored revenue share. */
function ShareBars({ project, themes }: { project: Project; themes: ProjectTheme[] }) {
  const [picked, setPicked] = useState("");
  const theme = themes.find((t) => t.id === picked) ?? themes[0];
  const matrix = useQuery(matrixQuery(project.project_id, theme.revenue_share?.addon_id ?? undefined));
  const { years, of, whole } = revenueShares(theme, matrix.data);
  const year = years.at(-1);
  return (
    <section aria-labelledby="ath-share">
      <div className="ath-head">
        <h2 id="ath-share" className="aprj-sub">{theme.name}: revenue share{year && ` ${year}`}</h2>
        {themes.length > 1 && <select aria-label="Theme" value={theme.id} onChange={(e) => setPicked(e.target.value)}>{themes.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select>}
      </div>
      {matrix.isError && <p className="error-text" role="alert">{errorDetail(matrix.error)}</p>}
      {matrix.isPending && <p className="muted loading" role="status">Loading…</p>}
      {matrix.data && (
        <SearchList label="Companies" items={theme.companies} text={(c) => c.name}>
          {(shown) => (
            <ul className="ath-bars">
              {shown.map((c) => {
                const cell = of(c.company_id, year);
                return (
                  <li key={c.company_id}>
                    <a href={companyHref(project, theme, c.company_id)}>{c.name}</a>
                    <span className="ath-bar" aria-hidden="true"><i style={{ width: `${width(cell, whole)}%` }} /></span>
                    <span className="mono" data-need={cell?.status === "needs_you" || undefined}>{cell ? valueText(cell) : "Not stated"}</span>
                    <CompanyStatus project={project} theme={theme} company={c} />
                  </li>
                );
              })}
            </ul>
          )}
        </SearchList>
      )}
    </section>
  );
}

function ThemeStatus({ project, theme }: { project: Project; theme: ProjectTheme }) {
  if (!theme.taken) return <span data-need="">New</span>;
  const open = openValues(theme);
  if (open > 0) return <a data-need="" href={projectHref(project.project_id, "review")}>{open} {open === 1 ? "value" : "values"}</a>;
  return <span className="ath-ok">{theme.last_run_at ? "Current" : "Not read yet"}</span>;
}

function ThemeTable({ project, themes }: { project: Project; themes: ProjectTheme[] }) {
  return (
    <section aria-labelledby="ath-themes">
      <h2 id="ath-themes" className="aprj-sub">Themes</h2>
      <SearchList label="Themes" items={themes} text={(t) => t.name}>
        {(shown) => (
          <table className="plain-table ath-table">
            <thead><tr><th scope="col">Theme</th><th scope="col">Version</th><th scope="col" className="aprj-wide-only">Companies</th><th scope="col" className="aprj-wide-only">High / Medium / Low</th><th scope="col" className="aprj-wide-only">Last run</th><th scope="col">Status</th></tr></thead>
            <tbody>
              {shown.map((t) => (
                <tr key={t.id}>
                  <th scope="row"><a href={themeHref(project, t)}>{t.name}</a></th>
                  <td>v{t.version}</td>
                  <td className="mono aprj-wide-only">{t.companies.length}</td>
                  <td className="mono aprj-wide-only">{ratingCounts(t).join(" / ")}</td>
                  <td className="aprj-wide-only">{t.last_run_at ? dateText(t.last_run_at) : "–"}</td>
                  <td><ThemeStatus project={project} theme={t} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </SearchList>
    </section>
  );
}

function Figures({ project, taken, summary }: { project: Project; taken: ProjectTheme[]; summary: ProjectSummary }) {
  const companies = new Set(taken.flatMap((t) => t.companies.map((c) => c.company_id)));
  const old = new Set(taken.flatMap((t) => t.companies.filter((c) => tooOld(c, project)).map((c) => c.company_id)));
  return (
    <dl className="aprj-figures" aria-label="Key figures">
      <Figure label="Themes" value={String(taken.length)} />
      <Figure label="Companies" value={String(companies.size)} href={projectHref(project.project_id, "results")} />
      <Figure label="Evidence current" value={`${companies.size - old.size} of ${companies.size}`} href={projectHref(project.project_id, "results")} />
      <Figure label="Values needing you" value={summary.open_review.toLocaleString("en-US")} href={projectHref(project.project_id, "review")} need={summary.open_review > 0} />
    </dl>
  );
}

/** `#/argus/projects/themes`: what is new from Theme Lab, then the state of each theme. */
export function ThemesOverview({ project, summary, search }: { project: Project; summary: ProjectSummary; search: string }) {
  const query = useQuery(themesQuery(project.project_id));
  const { runs, tested } = useProjectRuns(project.project_id);
  if (query.isError) return <p className="error-text" role="alert">{errorDetail(query.error)}</p>;
  if (!query.data) return <p className="muted loading" role="status">Loading…</p>;
  const themes = query.data;
  const waiting = themes.filter((t) => !t.taken);
  const taken = themes.filter((t) => t.taken);
  const asked = waiting.find((t) => t.id === new URLSearchParams(search).get("theme"));
  if (asked) return <WaitingTheme project={project} theme={asked} themes={themes} />;
  const read = summary.covered > 0 || summary.open_review > 0 || taken.some((t) => t.last_run_at);
  const withShare = taken.filter((t) => t.revenue_share && t.last_run_at);
  return (
    <div className="aprj-body">
      {waiting.length > 0 && <div>{waiting.map((t) => <NewTheme key={t.id} project={project} theme={t} themes={themes} />)}</div>}
      {taken.length > 0 && <Figures project={project} taken={taken} summary={summary} />}
      {withShare.length > 0 && <ShareBars project={project} themes={withShare} />}
      {themes.length > 0 ? <ThemeTable project={project} themes={themes} /> : <p className="scr-empty">No theme yet. <a href="#/rdLab">Send one from Theme Lab</a>.</p>}
      {read ? <StartRun project={project} /> : <GetStarted project={project} tested={tested} ran={runs.some((r) => ["completed", "partially_completed"].includes(r.status))}
        first={taken.length === 0 && waiting.length > 0 ? { what: "Take over a theme from Theme Lab", action: <a href={themeHref(project, waiting[0])}>Look at {waiting[0].name}</a> } : undefined} />}
    </div>
  );
}
