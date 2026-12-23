import { useQuery } from "@tanstack/react-query";
import { errorDetail } from "../../../../lib/barrier";
import { matrixQuery, projectHref } from "../../../../lib/argusProjects";
import { ArgusProjectResults } from "../../../../pages/ArgusProjectResults";
import type { Project, ProjectMatrix } from "../../../../types";
import { Missing } from "../Missing";
import { ResultsActions } from "../ResultsActions";
import { CompanyValues } from "./CompanyValues";
import type { ViewProps } from "./IndicatorSelect";
import { PriorYear } from "./PriorYear";
import { SectorView } from "./SectorView";
import type { Company, Field } from "../compare";

const VIEWS = [["prior", "Prior year"], ["sector", "Sector"], ["all", "All values"]] as const;
type View = (typeof VIEWS)[number][0];

/** The view in the address; an add-on or a sector filter belongs to All values, `prior` is the one without any. */
function viewOf(params: URLSearchParams): View {
  const asked = VIEWS.find(([v]) => v === params.get("view"))?.[0];
  return asked ?? (params.has("addon") || params.has("sector") ? "all" : "prior");
}

/** The first indicator with a number, since only numbers compare. */
const firstField = (matrix: ProjectMatrix): Field | undefined =>
  matrix.fields.find((f) => matrix.cells.some((c) => c.field_id === f.field_id && typeof c.value === "number")) ?? matrix.fields[0];

interface PageProps { project: Project; page: string | undefined; search: string }

/** The results of a project a person added: all values, and one company's (`page`). */
export const AddedResults = (props: PageProps) => <Results {...props} compares={false} />;

/** `#/argus/projects/esg/results[/<company id>][?view=prior|sector|all][&field=][&year=]`: also against the year before and within the sector. */
export const EsgResults = (props: PageProps) => <Results {...props} compares />;

function Results({ project, page: companyId, search, compares }: PageProps & { compares: boolean }) {
  const params = new URLSearchParams(search);
  const base = projectHref(project.project_id, "results");
  const query = search && `?${params}`;
  const go = (change: Record<string, string>) => { window.location.hash = `${base}?${new URLSearchParams({ ...Object.fromEntries(params), ...change })}`; };
  const companyHref = (company: Pick<Company, "company_id">) => `${base}/${company.company_id}${query}`;

  const view = compares ? viewOf(params) : "all";
  const showsTable = !project.schema_ref || (view === "all" && !companyId);
  // From an add-on's table a company opens with that add-on's indicators.
  const addon = companyId ? project.addons.find((a) => a.addon_id === params.get("addon"))?.addon_id : undefined;
  const matrix = useQuery({ ...matrixQuery(project.project_id, addon), enabled: !showsTable });
  const views = compares && (
    <div className="wb-chips" role="group" aria-label="View">
      {VIEWS.map(([v, label]) => <button key={v} type="button" className="wb-chip-button" aria-pressed={view === v} onClick={() => go({ view: v })}>{label}</button>)}
    </div>
  );

  if (showsTable) return <ArgusProjectResults project={project} search={search} views={views} companyHref={companyHref} />;
  if (matrix.isError) return <p className="error-text" role="alert">The results could not be loaded: {errorDetail(matrix.error)}</p>;
  if (!matrix.data) return <p className="muted loading" role="status">Loading…</p>;
  if (companyId) return <CompanyValues project={project} matrix={matrix.data} companyId={companyId} backHref={`${base}${query}`} />;

  const field = matrix.data.fields.find((f) => f.field_id === params.get("field")) ?? firstField(matrix.data);
  const hasValues = matrix.data.cells.length > 0;
  const shown: ViewProps | undefined = field && { project, matrix: matrix.data, field, year: Number(params.get("year")) || null, go, companyHref };
  return (
    <div className="aprj-body">
      <div className="aprj-results-head">{views}<ResultsActions project={project} hasRows={matrix.data.companies.length > 0} hasValues={hasValues} /></div>
      {matrix.data.companies.length === 0 && <Missing project={project} what="This project has no companies yet." />}
      {matrix.data.companies.length > 0 && !hasValues && <p className="scr-empty">No values yet. They appear once a run has read them and a person has decided the open ones.</p>}
      {hasValues && shown && (view === "sector" ? <SectorView {...shown} /> : <PriorYear {...shown} />)}
    </div>
  );
}
