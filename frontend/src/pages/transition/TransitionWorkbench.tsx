import { Navigate } from "react-router-dom";
import { ScreenHead } from "../../components/ScreenHead";
import { WorkbenchScreen } from "../../features/transition/workbench/WorkbenchScreen";
import { CompanyTransition } from "./CompanyTransition";
import { EvidenceAudit } from "./EvidenceAudit";
import { Frameworks } from "./frameworks/Frameworks";
import { PlanAnalysis } from "./PlanAnalysis";
import { PlanIndicators } from "./PlanIndicators";
import { PolicyPathways } from "./PolicyPathways";
import { SchemaStudio } from "./SchemaStudio";
import { Rules } from "./rules/Rules";
import { ReferenceLibrary } from "./ReferenceLibrary";
import { ScoringScreen } from "./Scoring";

/** The Transition Intel workbench (`#/transition/<screen>/...`, spec transition-intel-workbench §1). */
export function TransitionWorkbench({ params }: { params: string[] }) {
  const [screen = "plans", ...rest] = params;
  if (screen === "plans") return <PlanAnalysis />;
  if (screen === "company" && rest[0]) return <CompanyTransition key={rest[0]} companyRef={rest[0]} />;
  if (screen === "pathways") return <PolicyPathways key={rest.join("/")} params={rest} />;
  if (screen === "indicators") return <PlanIndicators key={rest.join("/")} params={rest} />;
  if (screen === "evidence") return <EvidenceAudit key={rest.join("/")} params={rest} />;
  if (screen === "scorecard") return <ScoringScreen />;
  if (screen === "assessments") return <Navigate to="/transition/plans" replace />;
  if (screen === "schemas") return <SchemaStudio />;
  if (screen === "workbench") return <WorkbenchScreen params={rest} />;
  if (screen === "frameworks") return <Frameworks params={rest} />;
  if (screen === "rules") return <Rules />;
  if (screen === "reference") return <ReferenceLibrary />;
  return (
    <div className="page ti-page scr-page ds-page">
      <ScreenHead reportTitle title="Not found" />
      <div className="card ti-empty">
        <p>This Design Studio screen does not exist.</p>
        <a href="#/transition/plans">Open Plan assessment →</a>
      </div>
    </div>
  );
}
