import "../../styles/transitionRedesign.css";
import { useLocation } from "react-router-dom";
import { ScreenHead } from "../../components/ScreenHead";
import { activeProject } from "../../lib/transitionProject";
import { CompanyTransition } from "./CompanyTransition";
import { EvidenceAudit } from "./EvidenceAudit";
import { PlanAnalysis } from "./PlanAnalysis";
import { PlanIndicators } from "./PlanIndicators";
import { PolicyPathways } from "./PolicyPathways";
import { Assessments } from "./Assessments";
import { SchemaStudio } from "./SchemaStudio";
import { ScorecardBuilder } from "./ScorecardBuilder";
import { TransitionStageBar } from "./TransitionStageBar";

/** The Transition Intel workbench (`#/transition/<screen>/...`, spec transition-intel-workbench §1 &
 * transition-intel-4stage-flow §1). */
export function TransitionWorkbench({ params }: { params: string[] }) {
  const location = useLocation();
  const projectId = activeProject(location.search);
  const [screen = "plans", ...rest] = params;
  const content = (() => {
    if (screen === "plans") return <PlanAnalysis />;
    if (screen === "company" && rest[0]) return <CompanyTransition key={`${projectId}:${rest[0]}`} companyRef={rest[0]} />;
    if (screen === "pathways") return <PolicyPathways key={`${projectId}:${rest.join("/")}`} params={rest} />;
    if (screen === "indicators") return <PlanIndicators key={`${projectId}:${rest.join("/")}`} params={rest} />;
    if (screen === "evidence") return <EvidenceAudit key={`${projectId}:${rest.join("/")}`} params={rest} />;
    if (screen === "scorecard") return <ScorecardBuilder key={projectId} />;
    if (screen === "assessments") return <Assessments key={projectId} />;
    if (screen === "schemas") return <SchemaStudio key={projectId} />;
    return (
      <div className="page ti-page scr-page">
        <ScreenHead crumbs={[["Not found"]]} title="Not found" />
        <div className="card ti-empty">
          <p>This Transition Intel screen does not exist.</p>
          <a href="#/transition/plans">Open Plan Analysis →</a>
        </div>
      </div>
    );
  })();
  return (
    <div className="ti-workbench-shell">
      <TransitionStageBar screen={screen} />
      {content}
    </div>
  );
}
