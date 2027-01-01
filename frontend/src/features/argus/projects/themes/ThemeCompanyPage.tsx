import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CompanyCell } from "../../../../components/ui/CompanyLogo";
import { errorDetail } from "../../../../lib/barrier";
import { matrixQuery } from "../../../../lib/argusProjects";
import { useContextSelection, useShowPanel, type PanelSelection } from "../../../../lib/contextPanel";
import { dateText } from "../../../../lib/runs";
import type { Project, ProjectMatrix, ProjectTheme } from "../../../../types";
import { CellSource } from "../CellSource";
import { SearchList } from "../SearchList";
import { CompanyStatus } from "./CompanyStatus";
import { revenueShares, themeHref, valueText, width, type Cell, type ThemeCompany } from "./themeData";
import { GAP } from "../../../../lib/gap";

const STATUS: Record<Cell["status"], string> = { approved: "Approved", needs_you: "Needs you", calculated: "Calculated", not_disclosed: "Not disclosed", unreviewed: "Not reviewed" };

function ShareYears({ theme, matrix, companyId }: { theme: ProjectTheme; matrix: ProjectMatrix | undefined; companyId: string }) {
  const { years, of, whole } = revenueShares(theme, matrix);
  const stated = years.map((y) => of(companyId, y)).filter((c) => c !== undefined);
  return (
    <section aria-labelledby="ath-years">
      <h2 id="ath-years" className="aprj-sub">Revenue share in the theme</h2>
      {stated.length === 0 && <p className="scr-empty">{theme.revenue_share ? "Not stated" : "No field chosen"}</p>}
      <ul className="ath-bars" data-kind="years">
        {stated.map((c) => (
          <li key={c.year}>
            <span className="mono">{c.year}</span>
            <span className="ath-bar" aria-hidden="true"><i style={{ width: `${width(c, whole)}%` }} /></span>
            <span className="mono" data-need={c.status === "needs_you" || undefined}>{valueText(c)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** The passage Theme Lab rated the company on. */
function Rating({ company }: { company: ThemeCompany }) {
  const text = (key: string) => { const v = company.source?.[key]; return typeof v === "string" || typeof v === "number" ? String(v) : ""; };
  const where = [text("title"), text("page") && `p. ${text("page")}`].filter(Boolean).join(", ");
  return (
    <section aria-labelledby="ath-rating">
      <h2 id="ath-rating" className="aprj-sub">Why {company.rating}</h2>
      {text("quote") ? <blockquote className="ath-quote">{text("quote")}</blockquote> : <p className="scr-empty">Theme Lab sent no passage.</p>}
      <p className="muted">{where && `${where}${GAP}`}Rated {dateText(company.rated_at)}</p>
    </section>
  );
}

type Row = { field: ProjectMatrix["fields"][number]; cells: (Cell | undefined)[] };

/** `results/company?theme=<id>&company=<id>`: one company of a theme, each value with its source in the panel. */
export function ThemeCompanyPage({ project, theme, companyId }: { project: Project; theme: ProjectTheme; companyId: string }) {
  const company = theme.companies.find((c) => c.company_id === companyId);
  const values = useQuery(matrixQuery(project.project_id, theme.addon_id ?? undefined));
  // The chosen field can stand in another schema than the theme's own.
  const shares = useQuery({ ...matrixQuery(project.project_id, theme.revenue_share?.addon_id ?? undefined), enabled: !!theme.revenue_share });
  const [picked, setPicked] = useState<{ name: string; cell: Cell } | null>(null);
  const showPanel = useShowPanel();
  const selection = useMemo<PanelSelection | null>(() => picked && {
    title: `${picked.name} ${picked.cell.year}`,
    detail: company?.name,
    tabs: { source: <CellSource key={`${picked.cell.run_id}/${picked.cell.item_key}`} cell={picked.cell} /> },
    panes: [{
      id: "value", label: "Value",
      content: (
        <dl className="aprj-facts">
          <dt>Value</dt><dd className="mono">{valueOf(picked.cell)}</dd>
          <dt>Status</dt><dd>{STATUS[picked.cell.status]}</dd>
          <dt>Schema version</dt><dd className="mono">{picked.cell.schema_version ?? "–"}</dd>
        </dl>
      ),
    }],
    clearOnEscape: () => setPicked(null),
  }, [picked, company?.name]);
  useContextSelection(selection);
  if (!company) return <p className="scr-empty">This company is not in the theme. <a href={themeHref(project, theme)}>Back to {theme.name}</a>.</p>;

  const mine = (values.data?.cells ?? []).filter((c) => c.company_id === companyId);
  const years = [...new Set(mine.map((c) => c.year))].sort((a, b) => b - a).slice(0, 2);
  const rows: Row[] = (values.data?.fields ?? []).map((field) => ({ field, cells: years.map((y) => mine.find((c) => c.field_id === field.field_id && c.year === y)) }));
  const error = values.error ?? shares.error;
  return (
    <div className="aprj-body">
      <p className="aprj-back"><a href={themeHref(project, theme)}>← {theme.name}</a> <CompanyCell company={companyId} name={company.name}><strong>{company.name}</strong></CompanyCell> <span className="muted">{company.rating}</span> <CompanyStatus project={project} theme={theme} company={company} /> <a href={`#/companies/${encodeURIComponent(companyId)}`}>Open company page</a></p>
      {error && <p className="error-text" role="alert">{errorDetail(error)}</p>}
      {values.isPending && <p className="muted loading" role="status">Loading…</p>}
      {(shares.data || !theme.revenue_share) && <ShareYears theme={theme} matrix={shares.data} companyId={companyId} />}
      {values.data && years.length === 0 && <p className="scr-empty">No values yet. They appear after the first run.</p>}
      {years.length > 0 && (
        <SearchList label="Fields" items={rows} text={(r) => r.field.name}>
          {(shown) => (
            <table className="plain-table ath-table">
              <thead><tr><th scope="col">Field</th>{years.map((y) => <th key={y} scope="col" className="ath-num">{y}</th>)}<th scope="col" className="aprj-wide-only">Status</th></tr></thead>
              <tbody>
                {shown.map(({ field, cells }) => (
                  <tr key={field.field_id}>
                    <th scope="row">{field.name}</th>
                    {cells.map((cell, i) => (
                      <td key={years[i]} className="aprj-cell ath-num" data-needs-review={cell?.status === "needs_you" || undefined}>
                        {cell ? <button type="button" className="aprj-cell-button mono" aria-pressed={picked?.cell === cell} onClick={() => { setPicked({ name: field.name, cell }); showPanel(); }}>{valueOf(cell)}</button> : <span className="aprj-none">–</span>}
                      </td>
                    ))}
                    <td className="aprj-wide-only" data-need={cells[0]?.status === "needs_you" || undefined}>{cells[0] ? STATUS[cells[0].status] : "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </SearchList>
      )}
      <Rating company={company} />
    </div>
  );
}

const valueOf = (cell: Cell) => (cell.value === null ? (cell.status === "not_disclosed" ? "Not disclosed" : "Open") : valueText(cell));
