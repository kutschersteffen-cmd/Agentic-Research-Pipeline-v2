import { useQuery } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import {
  FALLBACK_PROJECTS, WORKFLOW_STAGES, activeProject, activeStageOf, listTransitionProjects, withProject,
} from "../../lib/transitionProject";
import { PROJECT } from "../../lib/transitionWorkbench";

/** Unified 4-stage workflow strip and Topic Pack / Project pill switcher (spec transition-intel-4stage-flow §1). */
export function TransitionStageBar({ screen }: { screen: string }) {
  const location = useLocation();
  const navigate = useNavigate();
  const projectId = activeProject(location.search);
  const stage = activeStageOf(screen);
  const projects = useQuery({
    queryKey: ["transition", "projects"],
    queryFn: listTransitionProjects,
  });
  const baseList = projects.data ?? FALLBACK_PROJECTS;
  const options = baseList.some((p) => p.project_id === projectId)
    ? baseList
    : [...baseList, { project_id: projectId, name: projectId, theme: "custom" }];

  const switchProject = (nextId: string) => {
    const params = new URLSearchParams(location.search);
    if (nextId && nextId !== PROJECT) params.set("project", nextId);
    else params.delete("project");
    const qs = params.toString();
    navigate(`${location.pathname}${qs ? `?${qs}` : ""}`);
  };

  return (
    <div className="ti-stage-bar">
      <nav className="ti-stage-group" aria-label="Transition workflow stages">
        {WORKFLOW_STAGES.map((s) => (
          <a
            key={s.id}
            href={`#${withProject(s.path, projectId)}`}
            className="ti-stage-link"
            aria-current={stage === s.id ? "step" : undefined}
          >
            {s.label}
          </a>
        ))}
      </nav>
      <div className="ti-stage-aside">
        {(screen === "plans" || screen === "assessments") && (
          <div className="ti-substage" role="group" aria-label="Portfolio views">
            <a
              href={`#${withProject("/transition/plans", projectId)}`}
              aria-current={screen === "plans" ? "page" : undefined}
            >
              Plan Analysis
            </a>
            <a
              href={`#${withProject("/transition/assessments", projectId)}`}
              aria-current={screen === "assessments" ? "page" : undefined}
            >
              Assessments &amp; Rankings
            </a>
          </div>
        )}
        <div className="ti-pack-pills" role="group" aria-label="Topic pack">
          {options.map((p) => (
            <button
              key={p.project_id}
              type="button"
              data-project-id={p.project_id}
              aria-pressed={p.project_id === projectId}
              onClick={() => switchProject(p.project_id)}
            >
              {p.name}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
