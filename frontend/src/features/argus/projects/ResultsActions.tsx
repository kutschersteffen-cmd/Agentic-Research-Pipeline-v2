import { useMutation } from "@tanstack/react-query";
import { projectApi, projectHref } from "../../../lib/argusProjects";
import type { Project } from "../../../types";
import { useCanEdit } from "./useCanEdit";
import { Icon } from "../../../components/Icon";
import { apiMessage } from "../../../lib/apiError";

/** What the head of a results view offers: hand the values over, or take them along as a report or a file. */
export function ResultsActions({ project, addon, sector, hasRows, hasValues }: { project: Project; addon?: string; sector?: string; hasRows: boolean; hasValues: boolean }) {
  const canEdit = useCanEdit();
  const id = project.project_id;
  const exportCsv = useMutation({ mutationFn: () => projectApi.downloadCsv(id, addon, sector) });
  const report = new URLSearchParams({ report: "project-results", project: id, ...(addon && { addon }), ...(sector && { sector }) });
  return (
    <div className="scr-actions">
      {hasValues && canEdit && <a className="button-link" href={projectHref(id, "results/handover")}>Hand over dataset</a>}
      {hasRows && <a className="btn-ghost" href={`#/reports?${report}`}><Icon name="Download" />Export report</a>}
      {hasRows && <button type="button" className="btn-ghost" disabled={exportCsv.isPending} aria-busy={exportCsv.isPending} onClick={() => exportCsv.mutate()}><Icon name="Download" />Export CSV</button>}
      {exportCsv.isError && <p className="error-text" role="alert">The file could not be downloaded: {apiMessage(exportCsv.error)}.</p>}
    </div>
  );
}
