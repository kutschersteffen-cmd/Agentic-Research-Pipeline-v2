import { useQuery } from "@tanstack/react-query";
import { ScreenHead } from "../../../components/argus/ScreenHead";
import { LoadError } from "../../../components/LoadError";
import { projectHref, projectsQuery } from "../../../lib/argusProjects";
import { useListSearch } from "../../../lib/useListSearch";

const number = (n: number) => n.toLocaleString("en-US");

/** `#/argus/projects`: every project, for the ones the left pane has no room for. */
export function ProjectList() {
  const { data: projects, error } = useQuery(projectsQuery);
  const { shown, search } = useListSearch(projects ?? [], (p) => p.name, "Search projects");
  return (
    <section className="scr aprj" aria-label="All projects">
      <ScreenHead title="All projects" />
      {projects ? (
        <>
          {search}
          <div className="scroll-box" role="region" aria-label="Projects" tabIndex={0}>
            <table className="plain-table phone-rows">
              <thead><tr><th scope="col">Project</th><th scope="col" className="r">Companies</th><th scope="col" className="r">Runs</th><th scope="col" className="r">To review</th></tr></thead>
              <tbody>
                {shown.map((p) => (
                  <tr key={p.project_id}>
                    <td data-name><a href={projectHref(p.project_id)}>{p.name}</a></td>
                    <td className="r" data-label="Companies">{number(p.companies)}</td>
                    <td className="r" data-label="Runs">{number(p.runs)}</td>
                    <td className={p.open_review ? "r await-text" : "r"} data-label="To review">{number(p.open_review)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : error ? <LoadError what="The projects" error={error} /> : <p className="muted loading" role="status">Loading…</p>}
    </section>
  );
}
