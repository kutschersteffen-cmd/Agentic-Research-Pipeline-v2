import "../../../styles/argusCalculations.css";
import { EmptyCard } from "../../../components/EmptyCard";
import { lacking } from "../projects/Missing";
import type { Project } from "../../../types";
import { CalculationList } from "./CalculationList";
import { Editor } from "./Editor";

/** `#/argus/projects/<id>/calculations[/<calculation id>[/<company id>]][?year=<y>]` (spec calculation-workbench, "The tab"). */
export function Calculations({ project, calculationId, companyId, search }: { project: Project; calculationId: string | undefined; companyId: string | undefined; search: string }) {
  const what = lacking(project);
  if (what) return <EmptyCard title={what} text="Calculations read what the extraction found." />;
  return calculationId
    ? <Editor key={calculationId} project={project} calculationId={decodeURIComponent(calculationId)} companyId={companyId ? decodeURIComponent(companyId) : null} search={search} />
    : <CalculationList project={project} />;
}
