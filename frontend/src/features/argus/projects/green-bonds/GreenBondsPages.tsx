import { useState } from "react";
import { Icon } from "../../../../components/Icon";
import { LoadError } from "../../../../components/LoadError";
import type { Project, ProjectSummary } from "../../../../types";
import { GetStarted, useProjectRuns } from "../ProjectOverview";
import { useCanEdit } from "../useCanEdit";
import { AddList } from "./impact/AddList";
import { usePortfolios } from "./impact/impactApi";
import { ImpactOverview } from "./impact/ImpactOverview";
import { ImpactResults } from "./impact/ImpactResults";
import { GreenBondsNotice, GreenBondsOverview } from "./Overview";
import { GreenBondsResults } from "./Results";

const FINISHED = ["completed", "partially_completed"];

/** Without a list of bonds the project works as before: hand-picked bonds and the values of its runs. */
function WithoutList({ project, summary }: { project: Project; summary: ProjectSummary }) {
  const [adding, setAdding] = useState(false);
  const canEdit = useCanEdit();
  const { runs, tested } = useProjectRuns(project.project_id);
  if (summary.covered > 0 || summary.open_review > 0) return <GreenBondsOverview project={project} />;
  return (
    <div className="aprj-body">
      <GreenBondsNotice project={project} />
      {adding ? <AddList project={project} portfolios={[]} onClose={() => setAdding(false)} /> : canEdit && (
        <p>Follow a whole portfolio or index: <button type="button" className="btn-ghost" onClick={() => setAdding(true)}><Icon name="Add" />Add a list of bonds</button></p>
      )}
      <GetStarted project={project} tested={tested} ran={runs.some((r) => FINISHED.includes(r.status))} />
    </div>
  );
}

/** `#/argus/projects/green-bonds`: the newest list of a portfolio, once there is one. */
export function GreenBondsHome({ project, summary, search }: { project: Project; summary: ProjectSummary; search: string }) {
  const { data, error, isPending } = usePortfolios();
  if (isPending) return <p className="muted loading" role="status">Loading…</p>;
  if (error) return <LoadError what="The lists of bonds" error={error} />;
  return data.length ? <ImpactOverview project={project} portfolios={data} search={search} /> : <WithoutList project={project} summary={summary} />;
}

/** `#/argus/projects/green-bonds/results`: the bonds of a list, once there is one. */
export function GreenBondsResultsPage({ project, search }: { project: Project; search: string }) {
  const { data, error, isPending } = usePortfolios();
  if (isPending) return <p className="muted loading" role="status">Loading…</p>;
  if (error) return <LoadError what="The lists of bonds" error={error} />;
  return data.length ? <ImpactResults project={project} portfolios={data} search={search} /> : <GreenBondsResults project={project} search={search} />;
}
