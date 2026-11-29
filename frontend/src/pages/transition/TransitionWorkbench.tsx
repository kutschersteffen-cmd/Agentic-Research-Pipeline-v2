import { CompanyTransition } from "./CompanyTransition";
import { PlanAnalysis } from "./PlanAnalysis";
import { PolicyPathways } from "./PolicyPathways";
import { Assessments } from "./Assessments";
import { SchemaStudio } from "./SchemaStudio";
import { ScorecardBuilder } from "./ScorecardBuilder";

/** Screens of later slices: listed in the workspace row now, built by slice 5. */
const LATER: Record<string, [title: string, does: string]> = {
  indicators: ["Plan Indicators", "The 64 walk/talk indicators with their validation rules, extended by analysts and the Indicator Research Agent."],
  evidence: ["Evidence & Action-Barriers", "Each company's indicators against Argus extractions, and its decarbonisation levers against sector tech barriers."],
};

/** The Transition Intel workbench (`#/transition/<screen>/...`, spec transition-intel-workbench §1). */
export function TransitionWorkbench({ params }: { params: string[] }) {
  const [screen = "plans", ...rest] = params;
  if (screen === "plans") return <PlanAnalysis />;
  if (screen === "company" && rest[0]) return <CompanyTransition key={rest[0]} companyRef={rest[0]} />;
  if (screen === "pathways") return <PolicyPathways key={rest.join("/")} params={rest} />;
  if (screen === "scorecard") return <ScorecardBuilder />;
  if (screen === "assessments") return <Assessments />;
  if (screen === "schemas") return <SchemaStudio />;
  const later = LATER[screen];
  return (
    <div className="page ti-page">
      <header className="ti-head">
        <p className="ti-kicker">Climate Transition (ACT / IEA)</p>
        <h1>{later?.[0] ?? "Not found"}</h1>
      </header>
      <div className="card ti-empty">
        <p>{later?.[1] ?? "This Transition Intel screen does not exist."}</p>
        <p className="muted">{later ? "This screen is next in the build plan; Plan Analysis and Policies & Pathways are live now." : ""}</p>
        <a href="#/transition/plans">Open Plan Analysis →</a>
      </div>
    </div>
  );
}
