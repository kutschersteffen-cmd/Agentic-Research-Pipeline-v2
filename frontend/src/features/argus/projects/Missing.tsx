import { projectHref } from "../../../lib/argusProjects";
import { useNarrow } from "../../../lib/useNarrow";
import type { Project } from "../../../types";
import { EmptyCard } from "../../../components/EmptyCard";

/** A phone shows only some pages of a project; Setup and Workbench are not among them. */
export const usePhone = () => useNarrow("(max-width: 599px)");

/** What an empty page waits for, and the one link to it. */
export function Missing({ project, what }: { project: Project; what: string }) {
  const phone = usePhone();
  return <EmptyCard title={what} text={phone ? "Add it in Setup on a computer." : undefined}>{!phone && <a className="button-link" href={projectHref(project.project_id, "setup")}>Open Setup</a>}</EmptyCard>;
}

/** What a project without values lacks first, if anything. */
export const lacking = (project: Project): string | null =>
  !project.schema_ref ? "This project has no schema yet." : project.universe.length === 0 ? "This project has no companies yet." : null;
