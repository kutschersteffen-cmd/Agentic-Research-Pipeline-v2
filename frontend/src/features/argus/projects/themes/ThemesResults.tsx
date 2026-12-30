import "../../../../styles/argusThemes.css";
import { useMutation, useQuery } from "@tanstack/react-query";
import { CompanyCell } from "../../../../components/ui/CompanyLogo";
import { errorDetail } from "../../../../lib/barrier";
import { matrixQuery, projectApi, projectHref, themesQuery } from "../../../../lib/argusProjects";
import { dateText } from "../../../../lib/runs";
import { ArgusProjectResults } from "../../../../pages/ArgusProjectResults";
import type { Project, ProjectTheme } from "../../../../types";
import { SearchList } from "../SearchList";
import { useCanEdit } from "../useCanEdit";
import { CompanyStatus } from "./CompanyStatus";
import { ThemeCompanyPage } from "./ThemeCompanyPage";
import { companyHref, revenueShares, themeHref, valueText, width, type Cell } from "./themeData";
import { Icon } from "../../../../components/Icon";
import { apiMessage } from "../../../../lib/apiError";

const ALL = "all"; // the shared table: every company of the project by every field

/** The years of a company as small bars, against the largest of them. */
function Trend({ cells }: { cells: (Cell | undefined)[] }) {
  const stated = cells.filter((c) => c !== undefined);
  if (stated.length === 0) return <>–</>;
  const most = Math.max(...stated.map((c) => Number(c.value)));
  return (
    <span className="ath-trend" role="img" aria-label={stated.map((c) => `${c.year}: ${valueText(c)}`).join(", ")}>
      {cells.map((c, i) => <i key={i} style={{ height: `${width(c, most)}%` }} data-none={!c || undefined} />)}
    </span>
  );
}

function ThemeResults({ project, theme }: { project: Project; theme: ProjectTheme }) {
  const matrix = useQuery({ ...matrixQuery(project.project_id, theme.revenue_share?.addon_id ?? undefined), enabled: !!theme.revenue_share });
  if (matrix.isError) return <p className="error-text" role="alert">{errorDetail(matrix.error)}</p>;
  if (theme.revenue_share && !matrix.data) return <p className="muted loading" role="status">Loading…</p>;
  const { years, of } = revenueShares(theme, matrix.data);
  const none = theme.revenue_share ? "Not stated" : "No field chosen";
  return (
    <SearchList label="Companies" items={theme.companies} text={(c) => `${c.name} ${c.rating}`}>
      {(shown) => (
        <table className="plain-table ath-table">
          <thead>
            <tr>
              <th scope="col">Company</th><th scope="col">Rating</th>
              {years.length === 0 && <th scope="col">Revenue share</th>}
              {years.map((y, i) => <th key={y} scope="col" className={i < years.length - 1 ? "ath-num aprj-wide-only" : "ath-num"}><span className="visually-hidden">Revenue share </span>{y}</th>)}
              {years.length > 0 && <th scope="col" className="aprj-wide-only ath-trend-col">Trend</th>}
              <th scope="col" className="aprj-wide-only">Evidence from</th><th scope="col">Status</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((c) => {
              const cells = years.map((y) => of(c.company_id, y));
              return (
                <tr key={c.company_id}>
                  <th scope="row"><CompanyCell company={c.company_id} name={c.name}><a href={companyHref(project, theme, c.company_id)}>{c.name}</a></CompanyCell></th>
                  <td>{c.rating}</td>
                  {years.length === 0 && <td className="muted">{none}</td>}
                  {cells.map((cell, i) => (
                    <td key={years[i]} className={i < years.length - 1 ? "ath-num mono aprj-wide-only" : "ath-num mono"} data-need={cell?.status === "needs_you" || undefined}>
                      {cell ? valueText(cell) : i < years.length - 1 ? "–" : <span className="muted">{none}</span>}
                    </td>
                  ))}
                  {years.length > 0 && <td className="aprj-wide-only ath-trend-col"><Trend cells={cells} /></td>}
                  <td className="aprj-wide-only">{dateText(c.rated_at)}</td>
                  <td><CompanyStatus project={project} theme={theme} company={c} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </SearchList>
  );
}

/** `#/argus/projects/themes/results[?theme=<id>]`: per theme its companies with rating, revenue share and age of the evidence.
 * `?view=all` is the table every project has, `results/company` one company of a theme. */
export function ThemesResults({ project, page, search }: { project: Project; page: string | undefined; search: string }) {
  const params = new URLSearchParams(search);
  const canEdit = useCanEdit();
  const query = useQuery(themesQuery(project.project_id));
  const all = params.get("view") === ALL;
  const themes = (query.data ?? []).filter((t) => t.taken);
  const theme = themes.find((t) => t.id === params.get("theme")) ?? themes[0];
  const exportCsv = useMutation({ mutationFn: () => projectApi.downloadCsv(project.project_id, theme?.addon_id ?? undefined) });
  if (query.isError) return <p className="error-text" role="alert">{errorDetail(query.error)}</p>;
  if (!query.data) return <p className="muted loading" role="status">Loading…</p>;
  if (!theme) return <ArgusProjectResults project={project} search={search} />;
  if (page === "company") return <ThemeCompanyPage key={params.get("company")} project={project} theme={theme} companyId={params.get("company") ?? ""} />;
  const choose = (value: string) => { window.location.hash = value === ALL ? `${projectHref(project.project_id, "results")}?view=${ALL}` : themeHref(project, themes.find((t) => t.id === value)!); };
  const select = (
    <label className="aprj-sector">
      <span className="muted">Theme</span>
      <select value={all ? ALL : theme.id} onChange={(e) => choose(e.target.value)}>
        {themes.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
        <option value={ALL}>All companies and fields</option>
      </select>
    </label>
  );
  if (all) return <div className="aprj-body"><div className="aprj-results-head">{select}</div><ArgusProjectResults project={project} search={search} /></div>;
  const report = `#/reports?report=project-results&${new URLSearchParams({ project: project.project_id, ...(theme.addon_id ? { addon: theme.addon_id } : {}) })}`;
  return (
    <div className="aprj-body">
      <div className="aprj-results-head">
        {select}
        <span className="muted">Version {theme.version}</span>
        <div className="scr-actions">
          {canEdit && <a className="button-link" href={projectHref(project.project_id, "results/handover")}>Hand over dataset</a>}
          <a className="btn-ghost" href={report}><Icon name="Download" />Export report</a>
          <button type="button" className="btn-ghost" disabled={exportCsv.isPending} aria-busy={exportCsv.isPending} onClick={() => exportCsv.mutate()}><Icon name="Download" />Export CSV</button>
        </div>
      </div>
      {exportCsv.isError && <p className="error-text" role="alert">The file could not be downloaded: {apiMessage(exportCsv.error)}.</p>}
      {!theme.revenue_share && canEdit && <p className="muted">Results has no revenue share for this theme yet. <a href={projectHref(project.project_id, "setup")}>Choose its field in Setup</a>.</p>}
      <ThemeResults project={project} theme={theme} />
    </div>
  );
}
