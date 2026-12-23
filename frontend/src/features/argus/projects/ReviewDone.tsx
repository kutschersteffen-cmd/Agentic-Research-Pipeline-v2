import { useQuery } from "@tanstack/react-query";
import { errorDetail } from "../../../lib/barrier";
import { projectApi, projectHref, projectKeys } from "../../../lib/argusProjects";
import type { Project } from "../../../types";

/** Review with no open value: what people decided so far, and the way on. */
export function ReviewDone({ project }: { project: Project }) {
  const counts = useQuery({ queryKey: projectKeys.decisions(project.project_id), queryFn: () => projectApi.decisions(project.project_id), staleTime: 0 });
  const data = counts.data;
  if (data && data.approved + data.overridden + data.rejected === 0) {
    return <p className="scr-empty">No values yet. They come with the first run. <a href={projectHref(project.project_id, "runs")}>Open Runs</a></p>;
  }
  return (
    <div className="aprj-body">
      <div className="page-sub"><p className="page-what">Nothing left to review</p><div className="scr-actions"><a className="button-link" href={projectHref(project.project_id, "results")}>Open Results</a></div></div>
      {counts.isError && <p className="error-text" role="alert">{errorDetail(counts.error)}</p>}
      {data && (
        <section aria-labelledby="aprj-decisions">
          <h2 id="aprj-decisions" className="aprj-sub">Decisions</h2>
          <table className="plain-table aprj-narrow">
            <thead><tr><th scope="col">Decision</th><th scope="col">Values</th></tr></thead>
            <tbody>
              <tr><td>Approved</td><td className="mono">{data.approved}</td></tr>
              <tr><td>Overridden</td><td className="mono">{data.overridden}</td></tr>
              <tr><td>Rejected</td><td className="mono">{data.rejected}</td></tr>
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}
