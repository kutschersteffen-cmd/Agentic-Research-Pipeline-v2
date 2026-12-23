import { projectHref } from "../../../../lib/argusProjects";
import type { Project } from "../../../../types";
import { counted, tooOld, type ThemeCompany } from "./themeData";

/** What a person has to do about a company of a theme, else `Current`. */
export function CompanyStatus({ project, company }: { project: Project; company: ThemeCompany }) {
  const old = tooOld(company, project);
  if (!old && company.open === 0) return <span className="ath-ok">Current</span>;
  return (
    <span className="ath-state">
      {old && <span data-need="">Evidence too old</span>}
      {company.open > 0 && <a data-need="" href={projectHref(project.project_id, "review")}>{counted(company.open, "value", "values")}</a>}
    </span>
  );
}
