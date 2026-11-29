import { CompanyTransition } from "./CompanyTransition";
import { PlanAnalysis } from "./PlanAnalysis";
import { PolicyPathways } from "./PolicyPathways";

/** Screens of later slices: listed in the workspace row now, built by slices 5 and 6. */
const LATER: Record<string, [title: string, does: string]> = {
  indicators: ["Plan Indicators", "The 64 walk/talk indicators with their validation rules, extended by analysts and the Indicator Research Agent."],
  evidence: ["Evidence & Action-Barriers", "Each company's indicators against Argus extractions, and its decarbonisation levers against sector tech barriers."],
  scorecard: ["Scorecard", "The bottom-up scorecard: indicator rules, groups, normalisation and the rating scale."],
  assessments: ["Assessments & Rankings", "Live letter ratings, rankings, four-eyes overrides, CSV export and the StewardIQ handoffs."],
  schemas: ["Extraction Schemas", "Compose and publish Argus preset schemas from the ratified indicators and pathways."],
};

/** The Transition Intel workbench (`#/transition/<screen>/...`, spec transition-intel-workbench §1). */
export function TransitionWorkbench({ params }: { params: string[] }) {
  const [screen = "plans", ...rest] = params;
  if (screen === "plans") return <PlanAnalysis />;
  if (screen === "company" && rest[0]) return <CompanyTransition key={rest[0]} companyRef={rest[0]} />;
  if (screen === "pathways") return <PolicyPathways key={rest.join("/")} params={rest} />;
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
