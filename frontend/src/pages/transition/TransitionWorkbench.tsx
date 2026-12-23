import { Navigate } from "react-router-dom";
import { ScreenHead } from "../../components/ScreenHead";
import { WorkbenchScreen } from "../../features/transition/workbench/WorkbenchScreen";
import { CompanyTransition } from "./CompanyTransition";
import { EvidenceAudit } from "./EvidenceAudit";
import { PlanAnalysis } from "./PlanAnalysis";
import { PlanIndicators } from "./PlanIndicators";
import { PolicyPathways } from "./PolicyPathways";
import { SchemaStudio } from "./SchemaStudio";
import { ReferenceLibrary } from "./ReferenceLibrary";

/** The Transition Intel workbench (`#/transition/<screen>/...`, spec transition-intel-workbench §1). */
export function TransitionWorkbench({ params }: { params: string[] }) {
  const [screen = "plans", ...rest] = params;
  if (screen === "plans") return <PlanAnalysis />;
  if (screen === "company" && rest[0]) return <CompanyTransition companyRef={rest[0]} />;
  if (screen === "pathways") return <PolicyPathways key={rest.join("/")} params={rest} />;
  if (screen === "indicators") return <PlanIndicators key={rest.join("/")} params={rest} />;
  if (screen === "evidence") return <EvidenceAudit key={rest.join("/")} params={rest} />;
  if (screen === "assessments") return <Navigate to="/transition/plans" replace />;
  if (screen === "schemas") return <SchemaStudio />;
  // Frameworks and Rules & Scoring are gone: old links open the first Design Studio screen, old rule links the alert rules.
  if (screen === "frameworks" || screen === "scorecard") return <Navigate to="/transition/reference" replace />;
  if (screen === "rules") return <Navigate to="/portfolio-monitoring/monitoring" replace />;
  if (screen === "workbench") return <WorkbenchScreen params={rest} />;
  if (screen === "reference") return <ReferenceLibrary />;
  return (
    <div className="page ti-page scr-page ds-page">
      <ScreenHead reportTitle title="Not found" />
      <div className="card ti-empty">
        <p>This Design Studio screen does not exist.</p>
        <a href="#/transition/plans">Open Plan Assessments →</a>
      </div>
    </div>
  );
}
